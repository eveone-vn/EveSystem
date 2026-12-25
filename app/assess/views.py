import re

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from diagram.views import pick_site, show_page
from inventory.models import Site

from . import design, export, make, study
from .criteria import BY_KEY, num
from .facts import guess_need
from .forms import LifeEndForm, NeedForm, RulesForm, StatementForm
from .items import ADD, DO, REPLACE, switch
from .models import Choice, LifeEnd, Need, Rulebook, Statement
from .study import Study

PAGES = [
    ("danh-gia", "Kết quả chấm"),
    ("danh-gia-so-do", "Sơ đồ đề xuất"),
    ("danh-gia-thiet-bi", "Thiết bị, việc cần làm"),
    ("danh-gia-lo-trinh", "Lộ trình"),
]
MAX_PRICE = 10**12
HISTORY = 24


def _url(name, site):
    return f"{reverse(name)}?dia-diem={site.pk}"


def _page(request, name, template, more=None):
    """Khung chung của bốn trang: phần điểm ở trên, thanh chuyển trang, nội dung riêng."""
    site, sites = pick_site(request)
    context = {}
    if site:
        found = Study(site)
        context = {
            "study": found,
            "page_name": name,
            "pages": [
                {"url": _url(key, site), "label": label, "current": key == name}
                for key, label in PAGES
            ],
            "last": site.scores.order_by("-day").first(),
            "has_need": found.facts.need.pk is not None,
        }
        context |= more(found) if more else {}
        # Hỏi sau cùng, lúc mọi số liệu đã đọc xong.
        context["is_down"] = found.facts.is_down
    return show_page(request, template, "danh-gia", site, sites, **context)


@never_cache
@require_safe
def results(request):
    def more(found):
        by_solve = {}
        for item in found.items:
            for key in item.solves:
                by_solve.setdefault(key, item)
        return {
            "groups": [
                (group, [(row, by_solve.get(row.key)) for row in group.results])
                for group in found.now.groups
            ]
        }

    return _page(request, "danh-gia", "assess/results.html", more)


@never_cache
@require_safe
def picture(request):
    is_later = request.GET.get("xem") != "nay"

    def more(found):
        graph, panels = design.build(found, is_later)
        wanted = request.GET.get("thiet-bi", "")
        if any(row["id"] == wanted for row in graph.nodes):
            graph.start = wanted
        elif not graph.start and graph.nodes:
            graph.start = graph.nodes[0]["id"]
        return {
            "graph": graph,
            "panels": panels,
            "is_later": is_later,
            "zones": design.zones(found),
        }

    return _page(request, "danh-gia-so-do", "assess/picture.html", more)


@never_cache
@require_safe
def item_list(request):
    def more(found):
        def rows(*acts):
            return [
                {
                    "item": item,
                    "is_chosen": item.key in found.keys,
                    "price_text": num(price) if (price := found.price(item)) else "",
                    "solves": [BY_KEY[key].title for key in item.solves],
                }
                for item in found.items
                if item.act in acts
            ]

        return {
            "bought": rows(REPLACE) + rows(ADD),
            "config": rows(DO),
            "total": study.total_text(found),
        }

    return _page(request, "danh-gia-thiet-bi", "assess/items.html", more)


@never_cache
@require_safe
def roadmap(request):
    def more(found):
        made = make.made_for(found.site)
        scores = list(found.site.scores.order_by("-day")[:HISTORY])[::-1]
        return {
            "stages": [
                (stage, [(item, made.get(item.key)) for item in stage.items])
                for stage in found.stages
            ],
            "waiting": sum(item.key not in made for item in found.chosen),
            "scores": scores,
            "line": study.score_line(scores),
            "grid": study.GRID,
        }

    return _page(request, "danh-gia-lo-trinh", "assess/roadmap.html", more)


# ---- Chọn phương án, hạng mục, giá


def _back(request, site):
    """Về đúng trang vừa bấm."""
    name = request.POST.get("ve", "")
    return redirect(_url(name if name in dict(PAGES) else "danh-gia", site))


def _price(text):
    """1.500.000, 1500000.00, 1.500.000 đ đều là 1500000. Không đọc chắc được thì trả về None."""
    text = re.sub(r"\s|đồng|vnđ|vnd|đ|₫", "", text.lower())
    text = re.sub(r"(?<=\d)[.,]\d{1,2}$", "", text)
    if not re.fullmatch(r"[0-9]{0,15}|[0-9]{1,3}([.,][0-9]{3}){1,4}", text):
        return None
    return min(int(re.sub(r"\D", "", text) or 0), MAX_PRICE)


def _switch(request, found, key):
    before = {item.key: item for item in found.chosen}
    pulled = switch(found.choice, found.items, key)
    found.__dict__.pop("keys", None)
    lost = [item for item in before.values() if item.key not in found.keys and item.key != key]
    if pulled:
        messages.info(request, f"Chọn thêm: {pulled.title}, vì hạng mục này phải có trước.")
    if lost:
        names = ", ".join(item.title for item in lost)
        messages.info(request, f"Bỏ luôn: {names}, vì cần hạng mục vừa bỏ.")


@require_POST
def choose(request, pk):
    site = get_object_or_404(Site, pk=pk)
    with transaction.atomic():
        Choice.objects.get_or_create(site=site)
        choice = Choice.objects.select_for_update().get(site=site)
        tier, key = request.POST.get("phuong-an", ""), request.POST.get("hang-muc", "")
        if tier in {str(value) for value in Choice.Tier.values}:
            choice.tier, choice.dropped, choice.added = int(tier), [], []
        elif key:
            found = Study(site)
            found.choice = choice
            item = next((row for row in found.items if row.key == key), None)
            if item is None:
                messages.info(request, "Hạng mục này không còn trong đề xuất.")
            elif "gia" in request.POST:
                price = _price(request.POST["gia"])
                if price is None:
                    messages.error(request, "Đơn giá chưa lưu. Chỉ ghi số tiền, ví dụ 1.500.000.")
                elif price:
                    choice.prices[key] = price
                else:
                    choice.prices.pop(key, None)
            else:
                _switch(request, found, key)
        choice.save()
    return _back(request, site)


@require_POST
def rescore(request, pk):
    site = get_object_or_404(Site, pk=pk)
    row = study.keep(Study(site))
    said = f"{row.points} điểm, {row.grade.lower()}" if row.points is not None else "chưa có điểm"
    messages.success(request, f"Đã chấm lại {site}: {said}")
    return _back(request, site)


@require_POST
def make_work(request, pk):
    site = get_object_or_404(Site, pk=pk)
    tasks, changes, plans = make.make(Study(site), request.user)
    parts = [(tasks, "việc trong Sổ việc"), (changes, "phiếu thay đổi nháp")]
    parts += [(plans, "kế hoạch lặp lại mỗi quý")]
    said = ", ".join(f"{count} {name}" for count, name in parts if count)
    if said:
        messages.success(request, f"Đã tạo {said}")
    else:
        messages.info(request, "Mọi hạng mục đang chọn đã có việc.")
    return redirect(_url("danh-gia-lo-trinh", site))


# ---- Phiếu nhu cầu, khai tay


def _saved(request, site, text):
    """Dữ liệu vừa đổi thì chấm lại luôn."""
    study.keep(Study(site))
    messages.success(request, text)
    return redirect(_url("danh-gia", site))


@never_cache
@require_http_methods(["GET", "POST"])
def need_edit(request, pk):
    site = get_object_or_404(Site, pk=pk)
    row = Need.objects.filter(site=site).first() or guess_need(site)
    form = NeedForm(request.POST or None, instance=row)
    if request.method == "POST" and form.is_valid():
        form.save()
        return _saved(request, site, f"Đã lưu nhu cầu của {site}, chấm lại xong")
    context = {"form": form, "site": site, "is_new": row.pk is None, "back": _url("danh-gia", site)}
    return render(request, "assess/need.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def say(request, pk, key):
    site = get_object_or_404(Site, pk=pk)
    criterion = BY_KEY.get(key)
    if criterion is None or criterion.valid is None:
        raise Http404
    row = Statement.objects.filter(site=site, criterion=key).first()
    if request.method == "POST" and "bo" in request.POST:
        if row:
            row.delete()
        return _saved(request, site, f"Đã bỏ lời khai: {criterion.title}")
    # Người khai lại chịu trách nhiệm cho lời khai mới.
    row = row or Statement(site=site, criterion=key)
    form = StatementForm(request.POST or None, instance=row)
    if request.method == "POST" and form.is_valid():
        form.instance.user = request.user
        form.save()
        return _saved(request, site, f"Đã ghi: {criterion.title}")
    context = {
        "form": form,
        "site": site,
        "criterion": criterion,
        "row": row,
        "back": _url("danh-gia", site),
    }
    return render(request, "assess/say.html", context)


# ---- Bộ tiêu chí, bảng vòng đời


@never_cache
@require_http_methods(["GET", "POST"])
def rules(request):
    book = Rulebook.load()
    if request.method == "POST" and "mac-dinh" in request.POST:
        book.weights, book.factors, book.off = {}, {}, []
        book.save()
        messages.success(request, "Bộ tiêu chí đã về mặc định")
        return redirect("danh-gia-tieu-chi")
    form = RulesForm(request.POST or None, book=book)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã lưu bộ tiêu chí")
        return redirect("danh-gia-tieu-chi")
    is_changed = bool(book.weights or book.factors or book.off)
    return render(request, "assess/rules.html", {"form": form, "is_changed": is_changed})


@never_cache
@require_safe
def life_list(request):
    today = timezone.localdate()
    rows = [(row, row.ends_on <= today) for row in LifeEnd.objects.all()]
    return render(request, "assess/life.html", {"rows": rows})


@never_cache
@require_http_methods(["GET", "POST"])
def life_edit(request, pk=None):
    row = get_object_or_404(LifeEnd, pk=pk) if pk else LifeEnd()
    form = LifeEndForm(request.POST or None, instance=row)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error("model", "Hãng, model này đã có trong bảng")
        else:
            messages.success(request, f"Đã lưu {row}")
            return redirect("danh-gia-vong-doi")
    return render(request, "assess/life_form.html", {"form": form, "row": row})


@require_POST
def life_delete(request, pk):
    row = get_object_or_404(LifeEnd, pk=pk)
    name = str(row)
    row.delete()
    messages.success(request, f"Đã xoá {name}")
    return redirect("danh-gia-vong-doi")


# ---- Đề xuất mua sắm


@never_cache
@require_safe
def download(request, pk, kind):
    site = get_object_or_404(Site, pk=pk)
    if kind not in export.KINDS:
        raise Http404
    file = export.KINDS[kind](Study(site), request.user)
    record(AuditEvent.Action.EXPORT, f"Đề xuất nâng cấp hệ thống {site}, file {kind}"[:255])
    name = f"de-xuat-he-thong-{site.pk}-{timezone.localdate():%Y-%m-%d}.{kind}"
    return FileResponse(file, as_attachment=True, filename=name)
