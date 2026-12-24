"""Thử kết nối, kiểm tra AD. Chạy trong tiến trình riêng, xong thì tiến trình kết thúc.

Chỉ đọc. Thứ duy nhất gửi có tên một lệnh thay đổi là lần thử mở khoá krbtgt, để chắc chắn DC từ
chối: tài khoản đó luôn bị vô hiệu hoá nên dù DC có nhận thì cũng không đổi gì.
"""

import re
from datetime import UTC, datetime, timedelta

from django.utils import timezone

from connect.ssh import SshProblem
from runs.models import Brake

from . import jea
from .models import Check, Controller

# lastLogonTimestamp chỉ đồng bộ giữa các DC sau 9 tới 14 ngày, nên ngưỡng ngắn hơn là vô nghĩa.
IDLE_DAYS = [(30, "30 ngày"), (60, "60 ngày"), (90, "90 ngày"), (180, "180 ngày"), (365, "1 năm")]
SYNC_LATE = timedelta(hours=24)
# Máy, tài khoản dịch vụ được quản lý thì Get-ADUser không trả về.
ABOUT = "LastLogonDate,whenCreated,adminCount,PasswordNeverExpires".split(",")


def login(settings, passwords, part):
    return jea.Login(
        address=settings["address"],
        port=settings["port"],
        mark=settings["mark"],
        username=settings[f"{part}_user"],
        password=passwords[part],
        point=settings[f"{part}_point"],
    )


def _refuses(link, name, **parameters):
    """DC có từ chối lệnh này không."""
    try:
        link.call(name, **parameters)
    except jea.AdProblem:
        return True
    return False


# Thử kết nối.


def prove(settings, passwords):
    """Trả về (tên DC, những điều đã kiểm tra). Có điều gì không an toàn thì raise SshProblem."""
    notes = []
    link = jea.Jea(login(settings, passwords, "read"))
    try:
        computer = link.session()["may"]
        notes.append(
            f"Vào được {settings['read_point']} trên {computer}, phiên không có quyền quản trị"
        )
        name = settings["read_user"].rsplit("\\", 1)[-1]
        link.call("Get-ADUser", Identity=name, Server=computer)
        notes.append("Đọc được tài khoản")
        try:
            link.call("Get-ADReplicationPartnerMetadata", Target=computer)
            notes.append("Đọc được trạng thái đồng bộ")
        except jea.AdProblem:
            notes.append(
                "Chưa đọc được trạng thái đồng bộ. Cấp thêm quyền Monitor Active Directory "
                "Replication như trong hướng dẫn"
            )
        if not _refuses(link, "Get-Process"):
            raise SshProblem(f"{settings['read_point']} cho chạy cả lệnh ngoài danh sách")
        notes.append("Lệnh ngoài danh sách bị từ chối")
    finally:
        link.close()
    _no_other_way(login(settings, passwords, "read"))
    if settings["unlock_user"]:
        notes += _prove_unlock(settings, passwords, computer)
        _no_other_way(login(settings, passwords, "unlock"))
    notes.append("Không vào được PowerShell thường trên DC")
    return computer, notes


def _no_other_way(account):
    """Tài khoản chỉ được vào đúng điểm kết nối giới hạn quyền."""
    try:
        jea.Windows(account).close()
    except SshProblem:
        return
    raise SshProblem(
        f"Tài khoản {account.username} vào được cả PowerShell thường trên DC. Gỡ khỏi nhóm "
        "Remote Management Users, nhóm quản trị"
    )


def _prove_unlock(settings, passwords, computer):
    link = jea.Jea(login(settings, passwords, "unlock"))
    try:
        if link.session()["may"] != computer:
            raise SshProblem("Hai điểm kết nối nằm trên hai máy khác nhau")
        if not _refuses(link, "Unlock-EveADUser", Identity="krbtgt"):
            raise SshProblem(f"{settings['unlock_point']} mở khoá được cả tài khoản quản trị")
    finally:
        link.close()
    return [
        f"Vào được {settings['unlock_point']}, phiên không có quyền quản trị",
        "Không mở khoá được tài khoản quản trị",
    ]


# Kiểm tra AD.


def _time(value):
    """DC ghi giờ kèm múi giờ. Không kèm thì coi là giờ của EveSystem."""
    try:
        found = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    # Chưa có giá trị thì Windows trả về năm 1 hoặc 1601.
    if found.year < 1970:
        return None
    return found.astimezone(UTC) if found.tzinfo else timezone.make_aware(found)


def _text(value):
    return value.isoformat() if value else ""


def idle_users(rows, days, now):
    """Tài khoản đang bật mà lâu không đăng nhập, hoặc tạo đã lâu mà chưa đăng nhập lần nào."""
    limit, found = now - timedelta(days=days), []
    for row in rows:
        last, made = _time(row.get("LastLogonDate")), _time(row.get("whenCreated"))
        if (last or made or now) >= limit:
            continue
        found.append(
            {
                "name": row.get("Name") or "",
                "login": row.get("SamAccountName") or "",
                "last": _text(last),
                "made": _text(made),
                "is_admin": row.get("adminCount") == 1,
                "keeps_password": bool(row.get("PasswordNeverExpires")),
            }
        )
    return sorted(found, key=lambda row: (not row["is_admin"], row["last"], row["login"]))


def _admins(link, domain, computer):
    """Thành viên từng nhóm quản trị, kể cả qua nhóm lồng nhau."""
    groups = [(f"{domain}-{rid}", jea.STRONG[rid]) for rid in ("512", "519", "518")]
    groups += [(sid, name) for sid, name in jea.STRONG_LOCAL.items() if name not in ("Replicator",)]
    found = []
    for sid, name in groups:
        entry = {"group": name, "members": [], "error": ""}
        try:
            rows = link.call("Get-ADGroupMember", Identity=sid, Recursive=True, Server=computer)
        except jea.AdProblem as problem:
            entry["error"] = str(problem)
            if name in ("Schema Admins", "Enterprise Admins"):
                entry["error"] = "Nhóm này chỉ có ở domain gốc của forest"
        else:
            entry["members"] = sorted(
                (
                    {
                        "name": row.get("name") or "",
                        "login": row.get("SamAccountName") or "",
                        "kind": row.get("objectClass") or "",
                    }
                    for row in rows
                ),
                key=lambda row: row["login"].lower(),
            )
        found.append(entry)
    return found


def _partner(text):
    """CN=NTDS Settings,CN=DC02,CN=Servers,... thành DC02."""
    names = re.findall(r"CN=([^,]+)", str(text))
    return names[1] if len(names) > 1 and names[0] == "NTDS Settings" else str(text)


def _sync(link, computer, now):
    try:
        rows = link.call("Get-ADReplicationPartnerMetadata", Target=computer, Partition="*")
    except jea.AdProblem as problem:
        return {"rows": [], "error": str(problem)}
    found = []
    for row in rows:
        good = _time(row.get("LastReplicationSuccess"))
        failures = row.get("ConsecutiveReplicationFailures") or 0
        found.append(
            {
                "partner": _partner(row.get("Partner")),
                "area": row.get("Partition") or "",
                "good_at": _text(good),
                "failures": failures,
                "code": row.get("LastReplicationResult") or 0,
                "is_bad": bool(failures) or good is None or now - good > SYNC_LATE,
            }
        )
    return {"rows": sorted(found, key=lambda row: not row["is_bad"]), "error": ""}


def read(settings, passwords, now=None):
    now = now or timezone.now()
    link = jea.Jea(login(settings, passwords, "read"))
    try:
        facts = link.session()
        computer = facts["may"]
        users = link.call(
            "Get-ADUser", Filter='Enabled -eq "True"', Properties=ABOUT, Server=computer
        )
        controllers = link.call("Get-ADDomainController", Filter="*", Server=computer)
        return {
            "computer": computer,
            "days": settings["idle_days"],
            "users": len(users),
            "idle": idle_users(users, settings["idle_days"], now),
            "admins": _admins(link, facts["mien"], computer),
            "controllers": [
                {
                    "name": row.get("Name") or "",
                    "site": row.get("Site") or "",
                    "system": row.get("OperatingSystem") or "",
                }
                for row in controllers
            ],
            "sync": _sync(link, computer, now),
        }
    finally:
        link.close()


def counts(result):
    return {
        "idle": len(result["idle"]),
        "idle_admins": sum(row["is_admin"] for row in result["idle"]),
        "admins": len({row["login"] for group in result["admins"] for row in group["members"]}),
        # Không đọc được thì để trống, khác với không có lỗi nào.
        "sync": None
        if result["sync"]["error"]
        else sum(row["is_bad"] for row in result["sync"]["rows"]),
    }


# Một việc trong hàng đợi.


def refusal(check):
    pulled = Brake.load().pulled_at
    if check.is_late:
        return "Để quá lâu chưa chạy, nhập lại mật khẩu"
    if pulled and check.asked_at <= pulled:
        return "Đã bấm dừng khẩn cấp"
    if not check.is_signed:
        return "Yêu cầu này không có chữ ký hợp lệ"
    return ""


def work(check, passwords):
    settings, now = check.settings, timezone.now()
    if check.kind == Check.Kind.PROVE:
        computer, notes = prove(settings, passwords)
        kept = ("port", "mark", "read_point", "read_user", "unlock_point", "unlock_user")
        fields = {name: settings[name] for name in kept}
        Controller.objects.update_or_create(
            device=check.device, defaults=fields | {"computer": computer, "proven_at": now}
        )
        return {"result": {"notes": notes}, "counts": {}}
    result = read(settings, passwords, now)
    # Danh sách cũ có tên người, chỉ giữ lại số đếm.
    old = Check.objects.filter(device=check.device, kind=Check.Kind.READ).exclude(pk=check.pk)
    old.exclude(result={}).update(result={})
    return {"result": result, "counts": counts(result)}
