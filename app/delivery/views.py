from datetime import timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from monitor.pages import data_page

from .forms import ChatForm, HoursForm, MailForm, PingForm
from .models import Channel, ChannelRequest, ChannelState, Delivery, DeliverySettings
from .outbox import queue, received

FORMS = {"chat": ChatForm, "mail": MailForm, "ping": PingForm, "hours": HoursForm}
ZALO_QUOTA = 3000
# Quá lâu không có kết quả nghĩa là container gui-tin không chạy.
GIVE_UP = timedelta(seconds=60)
TEST_SUBJECT = "Tin thử của EveSystem"


def _used_this_month():
    start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sent = Delivery.objects.filter(sent_by="Zalo Bot", is_counted=True, done_at__gte=start)
    return sent.count()


@never_cache
@sensitive_post_parameters("zalo_key", "telegram_key", "mail_key", "ping_key", "pause_key")
@require_http_methods(["GET", "POST"])
def channels(request):
    part = request.POST.get("phan") if request.method == "POST" else None
    forms = {}
    for name, form in FORMS.items():
        data = request.POST if name == part else None
        # Mỗi biểu mẫu một bản riêng, ô nhập sai ở phần này không hiện sang phần khác.
        forms[name] = form(data, instance=DeliverySettings.load())
    if part in FORMS and forms[part].is_valid():
        forms[part].save()
        # Khoá mới thì thử lại ngay, không chờ hết giờ nghỉ của lần lỗi trước.
        ChannelState.objects.filter(name=part).delete()
        more = "" if part in ("ping", "hours") else " Bấm Gửi thử để kiểm tra."
        messages.success(request, f"Đã lưu.{more}")
        return redirect("kenh-gui")
    setup = DeliverySettings.load()
    context = {
        "forms": forms,
        "setup": setup,
        "states": {state.name: state for state in ChannelState.objects.all()},
        "chat_ready": setup.is_ready(Channel.CHAT),
        "chat_has_key": bool(setup.secret(setup.chat_kind)) if setup.chat_kind != "none" else False,
        "mail_ready": setup.is_ready(Channel.MAIL),
        "ping_ready": bool(setup.secret("ping")),
        "can_pause": bool(setup.secret("pause")),
        "used": _used_this_month(),
        "quota": ZALO_QUOTA,
    }
    return render(request, "delivery/channels.html", context)


@never_cache
@require_POST
def channel_test(request):
    channel = request.POST.get("kenh")
    setup = DeliverySettings.load()
    if channel not in Channel.values or not setup.is_ready(channel):
        return render(request, "delivery/result.html", {"error": "Lưu đủ khai báo trước khi thử"})
    now = timezone.localtime()
    text = f"{TEST_SUBJECT}\nGửi lúc {now:%H:%M:%S, %d/%m/%Y}. Nhận được tin này là kênh đã chạy."
    row = queue(TEST_SUBJECT, text, is_test=True, channels=[channel])[0]
    return _test_result(request, row)


@data_page
def channel_test_result(request, pk):
    return _test_result(request, get_object_or_404(Delivery, pk=pk, is_test=True))


def _test_result(request, row):
    context = {"url_name": "kenh-gui-thu-xem", "row": row, "error": row.done_at and row.error}
    if row.is_sent:
        context["done"] = f"{received(row.sent_by)} lúc {timezone.localtime(row.done_at):%H:%M:%S}"
    return _result(request, row, context)


def _result(request, row, context):
    if not row.done_at and row.created_at < timezone.now() - GIVE_UP:
        context["error"] = "Container gui-tin không trả lời. Xem: docker compose ps gui-tin"
    context["waiting"] = not (context.get("done") or context.get("error"))
    return render(request, "delivery/result.html", context)


@never_cache
@require_POST
def channel_find(request):
    row = ChannelRequest.objects.create(kind=ChannelRequest.Kind.FIND)
    return _find_result(request, row)


@data_page
def channel_find_result(request, pk):
    return _find_result(request, get_object_or_404(ChannelRequest, pk=pk, kind="find"))


def _find_result(request, row):
    context = {"url_name": "kenh-gui-tim-xem", "row": row, "error": row.error}
    if row.done_at and not row.error:
        context |= {"done": "Chọn nơi nhận cảnh báo"} if row.result else {}
        context["chats"] = row.result
        if not row.result:
            context["error"] = "Chưa thấy ai nhắn cho bot. Nhắn một tin cho bot rồi tìm lại"
    return _result(request, row, context)


@require_POST
def channel_pick(request, pk, number):
    row = get_object_or_404(ChannelRequest, pk=pk, kind="find")
    setup = DeliverySettings.load()
    if number >= len(row.result) or setup.chat_kind == DeliverySettings.Chat.NONE:
        messages.warning(request, "Danh sách đã cũ, tìm lại lần nữa")
        return redirect("kenh-gui")
    chat = row.result[number]
    setattr(setup, f"{setup.chat_kind}_chat", chat["id"])
    setup.save()
    ChannelState.objects.filter(name=Channel.CHAT).delete()
    messages.success(request, f"Đã chọn {chat['name']}. Bấm Gửi thử để kiểm tra.")
    return redirect("kenh-gui")


@require_POST
def ping_toggle(request):
    """Tạm dừng trước khi tắt VM có kế hoạch, để Healthchecks.io không gửi email nhầm."""
    setup = DeliverySettings.load()
    if request.POST.get("dung") == "1":
        request.access.spend("tg", request.path, "Tạm dừng tín hiệu tới Healthchecks.io")
    setup.is_ping_paused = request.POST.get("dung") == "1" and bool(setup.secret("pause"))
    setup.save()
    if setup.is_ping_paused:
        ChannelRequest.objects.create(kind=ChannelRequest.Kind.PAUSE)
        messages.success(request, "Đã tạm dừng. Nhớ bật lại sau khi xong việc.")
    else:
        ChannelState.objects.filter(name=ChannelState.PING).delete()
        messages.success(request, "Đã bật lại, tín hiệu đầu tiên gửi trong vài giây.")
    return redirect("kenh-gui")
