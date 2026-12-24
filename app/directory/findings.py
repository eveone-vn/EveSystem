"""Đưa kết quả kiểm tra AD vào danh sách phát hiện. Container chay-nen gọi mỗi vòng."""

from django.db.models import Q

from security.findings import Seen, report
from security.models import Level, Source

from .models import Check

LINK = (
    "https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/plan/"
    "security-best-practices/best-practices-for-securing-active-directory"
)


def _tell(check):
    device, number, seen, keys = check.device, check.counts, [], []

    def add(code, count, level, title, why, fix):
        key = f"ad:{device.pk}:{code}"
        keys.append(key)
        if count:
            seen.append(
                Seen(
                    key=key,
                    level=level,
                    title=title,
                    device_id=device.pk,
                    why=why,
                    evidence=f"{count} mục, danh sách ở trang Bảo mật, Active Directory",
                    fix=fix,
                    link=LINK,
                )
            )

    add(
        "bo-khong",
        number["idle"],
        Level.MEDIUM,
        "Có tài khoản AD lâu không dùng vẫn đang bật",
        "Không ai để ý thì kẻ xấu dùng được lâu mà không bị phát hiện.",
        "Hỏi người phụ trách, Disable Account trước, 30 ngày sau không ai cần mới xoá.",
    )
    add(
        "quan-tri-bo-khong",
        number["idle_admins"],
        Level.HIGH,
        "Có tài khoản quản trị AD lâu không dùng vẫn đang bật",
        "Lộ mật khẩu tài khoản này là mất quyền kiểm soát cả domain.",
        "Gỡ khỏi nhóm quản trị rồi Disable Account. Giữ ít nhất hai tài khoản quản trị dùng được.",
    )
    if number["sync"] is not None:
        add(
            "dong-bo",
            number["sync"],
            Level.HIGH,
            "DC không đồng bộ được với DC khác",
            "Đổi mật khẩu, khoá tài khoản ở DC này có thể chưa có tác dụng ở DC kia.",
            "Chạy repadmin /showrepl, dcdiag trên DC. Kiểm tra DNS, giờ, cổng giữa hai DC.",
        )
    report(Source.AD, seen, Q(key__in=keys), check.ended_at)


def tell_new():
    """Chỉ ghi số lượng, tên người nằm ở trang kết quả."""
    rows = Check.objects.filter(kind=Check.Kind.READ, state=Check.State.DONE, is_told=False)
    for check in rows.select_related("device").order_by("ended_at"):
        _tell(check)
        Check.objects.filter(pk=check.pk).update(is_told=True)
