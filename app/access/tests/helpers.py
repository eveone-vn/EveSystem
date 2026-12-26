"""Dựng nhân viên để thử quyền."""

from django.contrib.auth import get_user_model
from django.utils import timezone

from access.catalog import PARTS, RISKS
from access.models import Member, Own, Role
from accounts.tests.helpers import PASSWORD


def role_of(level, risk=2, **changes):
    """Vai trò có cùng một mức ở mọi chức năng. role_of(1, bt=2): riêng Backup thiết bị mức 2."""
    code = f"rieng-{Role.objects.count() + 100}"
    levels = {name: min(changes.get(name, level), part.top) for name, part in PARTS.items()}
    risks = {name: changes.get(f"risk_{name}", risk) for name in RISKS}
    return Role.objects.create(code=code, name=code, levels=levels, risks=risks)


def hire(username, role, *sites, own=(), told=True, **fields):
    """Nhân viên đã kích hoạt. role: mã vai trò có sẵn, hoặc Role. own: (mã, mức, chi nhánh)."""
    now = timezone.now()
    user = get_user_model().objects.create_user(
        username, password=PASSWORD, email=f"{username}@congty.example"
    )
    if isinstance(role, str):
        role = Role.objects.get(code=role)
    fields.setdefault("is_everywhere", not sites)
    member = Member.objects.create(
        user=user, role=role, activated_at=now, told_at=now if told else None, **fields
    )
    member.sites.set(sites)
    for code, level, site in own:
        Own.objects.create(member=member, code=code, level=level, site=site)
    return user
