"""Quyền trong lúc trả lời một yêu cầu: request.access."""

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from . import scope
from .catalog import DENY, FREE, FULL, PARTS, RISKS, VIEW
from .models import Ask
from .needs import ALSO, NEEDS, OPEN, OWN
from .rights import NOWHERE, rights_of

SALT = "access.ask"
TICKET_SECONDS = 15 * 60


class NeedsApproval(Exception):  # noqa: N818
    """Việc rủi ro phải được duyệt trước. ticket: nội dung xin, có chữ ký nên không sửa được."""

    def __init__(self, ticket):
        super().__init__()
        self.ticket = ticket


class Can:
    """Dùng trong mẫu: can.bt2 là có mức 2 ở chức năng Backup thiết bị, tại mọi nơi đang xem.
    can.mk là được xem mật khẩu, kể cả phải xin duyệt. can.super là Super Admin.
    """

    def __init__(self, guard):
        self.guard = guard

    def __getitem__(self, name):
        if name == "super":
            return self.guard.rights.is_super
        if name in RISKS:
            return self.guard.rights.risk(name) != DENY
        if name[:2] in PARTS and name[2:].isdigit():
            return self.guard.has(name[:2], int(name[2:]))
        raise KeyError(name)


class Guard:
    def __init__(self, user):
        self.user, self.rights = user, rights_of(user)
        self._open = None
        # Trang chỉ nói về một thứ, ở chi nhánh này.
        self.here = frozenset()
        self.can = Can(self)

    def enter(self, sites):
        self.rights.shown = sites
        self._open = scope.only(sites, self.rights)
        self._open.__enter__()

    def leave(self):
        if self._open:
            self._open.__exit__(None, None, None)
            self._open = None

    def at(self, site_id):
        """Trang chỉ nói về một chi nhánh: từ đây hỏi quyền là hỏi ở đúng chi nhánh đó."""
        if not self.rights.is_super:
            self.rights.shown = self.here = frozenset({site_id or NOWHERE})
        return self

    def has(self, part, level=VIEW):
        return self.rights.has(part, level)

    def require(self, part, level, site_id=None):
        """site_id: đòi ở đúng chi nhánh này."""
        if site_id is not None:
            allowed = self.rights.level(part, site_id) >= level
        else:
            allowed = self.has(part, level)
        if not allowed:
            raise PermissionDenied

    def owns(self, part, site_id, *owners):
        """Việc của mình, hoặc có toàn quyền ở chức năng đó tại chi nhánh này."""
        return self.user in owners or self.rights.level(part, site_id or NOWHERE) >= FULL

    def require_own(self, part, site_id, *owners):
        if not self.owns(part, site_id, *owners):
            raise PermissionDenied

    def has_also(self, name):
        return name not in ALSO or self.rights.level(ALSO[name]) >= VIEW

    # Việc rủi ro

    def _found(self, code, target):
        return Ask.objects.usable().filter(user=self.user, risk=code, path=target).first()

    def risk(self, code, sites=None):
        """Mức chặt nhất ở các chi nhánh này. Không nêu thì tính mọi chi nhánh trang đang thấy."""
        if sites is None:
            return self.rights.risk(code)
        return min((self.rights.risk(code, site or NOWHERE) for site in sites), default=DENY)

    def risky(self, code, target, what, *sites):
        """Gọi trước khi hiện trang của một việc rủi ro. Chưa được duyệt thì đưa sang trang xin.

        target: địa chỉ mở lại đúng việc này. Lúc làm thật phải gọi spend() với cùng code, target.
        sites: chi nhánh của các thiết bị bị ảnh hưởng, None là thứ chưa gán chi nhánh.
        """
        if (level := self.risk(code, sites or None)) == DENY:
            raise PermissionDenied
        if level == FREE or self._found(code, target):
            return
        only = {*sites}
        site = only.pop() if len(only) == 1 else None
        data = {"r": code, "p": target, "w": what[:300], "s": site, "u": self.user.pk}
        raise NeedsApproval(signing.dumps(data, salt=SALT, compress=True))

    def spend(self, code, target, what, *sites):
        """Gọi ngay trước khi làm. Lời duyệt chỉ dùng được một lần."""
        self.risky(code, target, what, *sites)
        if self.risk(code, sites or None) == FREE:
            return
        used = Ask.objects.usable().filter(pk=self._found(code, target).pk)
        if not used.update(used_at=timezone.now()):
            raise PermissionDenied

    def export(self, request, what):
        """Trang tải file. Mở bằng POST thì địa chỉ là trang có nút tải nên xin theo tên file."""
        self.spend("xd", request.get_full_path(), what)


def read_ticket(ticket, user):
    """Nội dung xin. Phiếu của người khác, phiếu quá 15 phút, phiếu bị sửa thì báo BadSignature."""
    data = signing.loads(ticket, salt=SALT, max_age=TICKET_SECONDS)
    if data["u"] != user.pk:
        raise signing.BadSignature
    return data


def can_reach(rights, name, is_change=False, sites=frozenset()):
    """Người này có mở được địa chỉ này ở ít nhất một chi nhánh không, để biết có đưa ra link.

    sites: phải mở được ở đúng các chi nhánh này.
    """
    if name in OPEN or name in OWN:
        return True
    if rights.is_super:
        return True
    if name not in NEEDS:
        return False
    need = NEEDS[name][is_change]
    found = rights.sites(need.part, need.level)
    if found is not None and (need.is_whole or not found or not found >= sites):
        return False
    return name not in ALSO or rights.level(ALSO[name]) >= VIEW
