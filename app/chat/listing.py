"""Danh sách trò chuyện của một người: chia nhóm, tìm trong nội dung, xuất file."""

import re
import unicodedata
from collections import defaultdict

from django.utils import timezone

from brain import words

from .models import Chat, Folder, Turn

SHOWN = 200
MOST_FOUND = 50
# Cách bố trí nhóm theo EveBrain (web/src/chat/groups.ts, MIT).
AGES = ((0, "Hôm nay"), (1, "Hôm qua"), (7, "7 ngày qua"), (30, "30 ngày qua"))
MARKS = dict.fromkeys(range(0x300, 0x370))
# Cột nặng, danh sách không cần.
HEAVY = ("labels", "refused")


def _mine(user, archived=False):
    return Chat.objects.filter(user=user, archived_at__isnull=not archived)


def _inside(rows, place):
    """place: rỗng là tất cả, "khong" là chưa xếp, còn lại là mã thư mục."""
    if place == "khong":
        return rows.filter(folder=None)
    return rows.filter(folder=place) if place else rows


def _age(day, today):
    past = (today - day).days
    return next((name for most, name in AGES if past <= most), "Cũ hơn")


def grouped(rows, by_time_only=False):
    """[(tên nhóm, các cuộc)]. Đã ghim, chưa đọc đứng trên, còn lại theo ngày dùng gần nhất."""
    today, groups = timezone.localdate(), defaultdict(list)
    for chat in rows:
        name = _age(timezone.localtime(chat.updated_at).date(), today)
        if not by_time_only:
            name = "Đã ghim" if chat.is_pinned else "Chưa đọc" if chat.is_unread else name
        groups[name].append(chat)
    order = ["Đã ghim", "Chưa đọc", *(name for _, name in AGES), "Cũ hơn"]
    return [(name, groups[name]) for name in order if name in groups]


def places(user):
    """Thư mục kèm số cuộc, xếp theo tên."""
    count = defaultdict(int)
    for folder in _mine(user).values_list("folder", flat=True):
        count[folder] += 1
    folders = list(Folder.objects.filter(user=user))
    for folder in folders:
        folder.count = count[folder.pk]
    folders.sort(key=lambda folder: words.fold(folder.name))
    return {"all": sum(count.values()), "none": count[None], "folders": folders}


def _plain(text):
    """Bỏ dấu nhanh để dò. Không giữ độ dài như words.fold nên chỉ dùng để biết có hay không."""
    return unicodedata.normalize("NFD", text).translate(MARKS).lower().replace("đ", "d")


def find(user, text, rows=None, most=MOST_FOUND):
    """Cuộc của người này khớp mọi từ. Nội dung đã mã hoá nên phải mở ra trong bộ nhớ để dò.

    Không ghi chữ thường vào chỉ mục Second Brain, nếu không thì mã hoá thành vô nghĩa.
    """
    terms = words.split(text)
    if not terms:
        return [], terms
    rows = Chat.objects.filter(user=user) if rows is None else rows
    chats = {chat.pk: chat for chat in rows.defer("refused")}
    said = defaultdict(list)
    turns = Turn.objects.filter(chat__in=chats).only("pk", "chat_id", "text", "answer")
    for turn in turns.iterator(chunk_size=500):
        chat = chats[turn.chat_id]
        said[turn.chat_id].append((turn.pk, f"{turn.text}\n{chat.reveal(turn.answer)}"))
    found = []
    for chat in sorted(chats.values(), key=lambda chat: chat.updated_at, reverse=True):
        title, hit = _plain(chat.title), None
        for pk, body in said[chat.pk]:
            plain = _plain(body)
            if all(term in plain or term in title for term in terms):
                hit = (pk, body)
                break
        if hit is None and not all(term in title for term in terms):
            continue
        pk, body = hit or next(iter(said[chat.pk]), (None, ""))
        chat.snippet = words.snippet(words.tidy(body[:20_000]), terms)
        chat.url = chat.get_absolute_url() + (f"?het=1#cau-{pk}" if hit else "")
        found.append(chat)
        if len(found) == most:
            break
    return found, terms


def panel(user, text="", place="", archived=False):
    """Mọi thứ cột bên trái cần."""
    folders = places(user)
    if place not in ("", "khong") and not any(str(f.pk) == place for f in folders["folders"]):
        place = ""
    rows = _mine(user, archived) if archived else _inside(_mine(user), place)
    if text:
        found, _ = find(user, text)
        groups = [("Kết quả tìm kiếm", found)] if found else []
    else:
        groups = grouped(rows.defer(*HEAVY).order_by("-updated_at")[:SHOWN], archived)
    return {
        "groups": groups,
        "folders": folders,
        "place": place,
        "place_name": next((f.name for f in folders["folders"] if str(f.pk) == place), ""),
        "archived": archived,
        "archived_count": _mine(user, archived=True).count(),
        "text": text,
    }


# Xuất file


def _stamp(at):
    return f"{timezone.localtime(at):%H:%M %d/%m/%Y}"


def as_markdown(chat):
    lines = [f"# {chat.title}", "", f"> Xuất từ EveSystem lúc {_stamp(timezone.now())}"]
    for turn in chat.turns.defer("image").prefetch_related("files"):
        lines += ["", f"## Câu hỏi, {_stamp(turn.sent_at)}", "", turn.text]
        lines += [f"\n(File gửi kèm: {file.name})" for file in turn.files.all()]
        if turn.answer:
            model = f", {turn.model}" if turn.model else ""
            lines += ["", f"## Trợ lý{model}", "", chat.reveal(turn.answer)]
    return "\n".join(lines) + "\n"


def file_name(chat):
    slug = re.sub(r"[^a-z0-9]+", "-", _plain(chat.title)).strip("-")[:60].strip("-")
    return f"tro-chuyen-{slug or chat.pk}-{timezone.localdate():%Y-%m-%d}.md"
