"""Nhập, xuất kho, ký biên bản. Mọi thay đổi tồn kho đều đi qua đây.

PostgreSQL có trigger kiểm tra lại số tồn, chặn sửa, xoá phiếu (migration 0002).
"""

from django.db import transaction
from django.utils import timezone

from .models import Handover, Item, Slip


class NotEnough(Exception):
    def __init__(self, item, left):
        super().__init__(f"{item} chỉ còn {left} {item.unit.lower()}, không xuất được số này")


def stock_of(item):
    return Item.objects.filter(pk=item.pk).with_stock().get().stock


@transaction.atomic
def write_slip(slip):
    """Khoá vật tư rồi mới đếm, hai người xuất cùng lúc thì người sau thấy số tồn mới."""
    Item.objects.select_for_update().get(pk=slip.item_id)
    if slip.kind == Slip.Kind.OUT:
        left = stock_of(slip.item)
        if slip.quantity > left:
            raise NotEnough(slip.item, left)
    slip.save()
    return slip


@transaction.atomic
def count_stock(item, counted, by):
    """Kiểm kê: lập phiếu cho phần chênh lệch. Trả về phiếu, rỗng nếu đã khớp."""
    Item.objects.select_for_update().get(pk=item.pk)
    left = stock_of(item)
    if counted == left:
        return None
    kind = Slip.Kind.IN if counted > left else Slip.Kind.OUT
    reason = f"Kiểm kê: sổ ghi {left}, đếm được {counted}"
    return write_slip(
        Slip(item=item, kind=kind, quantity=abs(counted - left), reason=reason, by=by)
    )


class CannotSign(Exception):
    pass


@transaction.atomic
def sign(pk, by):
    """Đánh dấu đã ký: đổi người giữ thiết bị, trừ hoặc cộng kho vật tư."""
    handover = Handover.objects.select_for_update().get(pk=pk)
    if handover.is_locked:
        raise CannotSign("Biên bản này đã khoá")
    # Khoá vật tư theo một thứ tự cố định để hai biên bản ký cùng lúc không chờ nhau mãi.
    lines = list(handover.lines.select_related("device", "item").order_by("item_id", "id"))
    if not lines:
        raise CannotSign("Thêm ít nhất một thiết bị hoặc vật tư trước")
    give = handover.kind == Handover.Kind.GIVE
    for line in lines:
        if line.device:
            line.device.holder = handover.person if give else ""
            line.device.save()
        else:
            slip = Slip(
                item=line.item,
                kind=Slip.Kind.OUT if give else Slip.Kind.IN,
                quantity=line.quantity,
                day=handover.day,
                reason=f"{handover.get_kind_display()} {handover.person}",
                handover=handover,
                by=by,
            )
            write_slip(slip)
    handover.signed_at = timezone.now()
    handover.save()
    return handover
