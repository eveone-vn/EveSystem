"""Tính quyền: riêng chi nhánh đè lên riêng người, riêng người đè lên vai trò.

Rights chỉ trả lời câu hỏi. Chặn trang ở access/middleware.py, giấu dữ liệu của chi nhánh khác ở
access/scope.py.
"""

from functools import cached_property

from inventory.models import Site

from .catalog import DENY, FREE, FULL, HIDDEN, PARTS, RISKS, VIEW
from .models import Member

# Thứ chưa gán chi nhánh nào.
NOWHERE = 0


class Rights:
    def __init__(self, user):
        self.user = user
        self.is_super = bool(user.is_active and user.is_superuser)
        # Các chi nhánh trang đang mở được thấy, access/guard.py đặt. None là mọi nơi.
        self.shown = None

    @cached_property
    def member(self):
        if self.is_super or not (self.user.is_active and self.user.pk):
            return None
        row = Member.objects.select_related("role").filter(user=self.user).first()
        return None if row is None or row.is_over else row

    @cached_property
    def _own(self):
        """{(mã, chi nhánh hoặc None): mức}"""
        rows = self.member.own.live().values_list("code", "site_id", "level")
        return {(code, site): level for code, site, level in rows}

    @cached_property
    def _given(self):
        """Chi nhánh được giao. NOWHERE chỉ có khi được giao mọi chi nhánh."""
        if self.member.is_everywhere:
            return {NOWHERE, *Site.objects.values_list("pk", flat=True)}
        return set(self.member.sites.values_list("pk", flat=True))

    def _base(self, code, default, table):
        found = self._own.get((code, None))
        return table.get(default, 0) if found is None else found

    def _at(self, code, default, table, site):
        """Mức ở một chi nhánh. Quyền riêng của chi nhánh có hiệu lực cả khi chưa được giao nơi đó,
        để đi thay vài ngày mà không phải giao hẳn chi nhánh.
        """
        found = self._own.get((code, site))
        if found is not None:
            return found
        return self._base(code, default, table) if site in self._given else 0

    def level(self, part, site=None):
        """Mức của một chức năng. Không nêu chi nhánh thì lấy mức cao nhất trong các chi nhánh."""
        if self.is_super:
            return FULL
        if self.member is None:
            return HIDDEN
        table = self.member.role.levels
        if PARTS[part].is_shared:
            found = self._base(part, part, table)
        elif site is not None:
            found = self._at(part, part, table, site)
        else:
            found = max((self._at(part, part, table, at) for at in self._places), default=HIDDEN)
        return min(found, PARTS[part].top)

    def has(self, part, level=VIEW):
        """Đủ mức ở mọi chi nhánh trang này đang thấy. Dùng để hiện phần của chức năng khác."""
        found = self.sites(part, level)
        return found is None or (self.shown is not None and bool(found) and self.shown <= found)

    def risk(self, code, site=None):
        """Việc rủi ro: DENY, ASK, FREE. Không nêu chi nhánh thì lấy mức chặt nhất đang thấy."""
        if self.is_super:
            return FREE
        if self.member is None:
            return DENY
        table, own = self.member.role.risks, f"!{code}"
        if site is not None:
            return self._at(own, code, table, site)
        seen = self._places if self.shown is None else self.shown
        return min((self._at(own, code, table, at) for at in seen), default=DENY)

    @cached_property
    def _places(self):
        return self._given | {site for _, site in self._own if site is not None}

    @property
    def places(self):
        """Mọi chi nhánh có liên quan tới người này. None là mọi nơi."""
        if self.is_super or (self.member and self.member.is_everywhere):
            return None
        return set(self._places) if self.member else set()

    @property
    def all_places(self):
        """Như places nhưng luôn liệt kê đủ. NOWHERE là thứ chưa gán chi nhánh."""
        return set(self._places) if self.member else set()

    @cached_property
    def marks(self):
        """ "mã chức năng:chi nhánh" của mọi thứ được xem, access/scope.py đưa cho PostgreSQL."""
        return sorted(
            f"{part}:{site}"
            for part in PARTS
            for site in self.all_places
            if self.level(part, site) >= VIEW
        )

    def sites(self, part, level):
        """Các chi nhánh có đủ mức. None là mọi nơi, kể cả thứ chưa gán chi nhánh."""
        if self.is_super:
            return None
        if self.member is None:
            return set()
        if PARTS[part].is_shared:
            found = self._places if self.level(part) >= level else set()
            return None if found and self.member.is_everywhere else set(found)
        if self.member.is_everywhere and not any(
            code == part and site is not None for code, site in self._own
        ):
            return None if self.level(part, NOWHERE) >= level else set()
        return {site for site in self._places if self.level(part, site) >= level}

    @cached_property
    def approves(self):
        """Các việc rủi ro người này được duyệt cho người khác."""
        return [code for code in RISKS if self._best_risk(code) == FREE]

    def _best_risk(self, code):
        if self.is_super:
            return FREE
        if self.member is None:
            return DENY
        table = self.member.role.risks
        return max((self._at(f"!{code}", code, table, at) for at in self._places), default=DENY)


def is_ended(user, signed_in_at):
    """Phiên này đã bị quản trị viên kết thúc, hoặc tài khoản đã hết hạn. signed_in_at: giây."""
    if user.is_superuser:
        return False
    row = Member.objects.filter(user=user).first()
    if row is None:
        return False
    return row.is_over or bool(row.signed_out_at and signed_in_at <= row.signed_out_at.timestamp())


def rights_of(user):
    """Quyền của một người, tính một lần cho mỗi lần đọc tài khoản."""
    found = getattr(user, "_rights", None)
    if found is None:
        found = user._rights = Rights(user)
    return found
