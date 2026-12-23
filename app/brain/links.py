"""Tìm trang mà [[tên]] trỏ tới, tìm những trang nhắc tới một trang."""

from django.db.models import Q
from django.db.models.functions import Lower
from django.urls import reverse

from inventory.models import Device, Site

from .markdown import names
from .models import Page, PageVersion


def _by_name(rows, field, wanted):
    return rows.annotate(_name=Lower(field)).filter(_name__in=wanted)


def resolve(body):
    """{tên viết thường: địa chỉ} cho mọi [[tên]] trong bài. Trang trước, rồi thiết bị, địa điểm."""
    wanted = {name.lower() for name in names(body)[:200]}
    if not wanted:
        return {}
    found = {}
    # Ghi từ ít ưu tiên tới ưu tiên nhất, cái sau đè cái trước.
    old = _by_name(PageVersion.objects.filter(page__deleted_at=None), "title", wanted)
    for version in old.order_by("created_at"):
        found[version.title.casefold()] = reverse("sb-trang", args=[version.page_id])
    for site in _by_name(Site.objects, "name", wanted):
        found[site.name.casefold()] = reverse("sb-dia-diem", args=[site.pk])
    for device in _by_name(Device.objects, "name", wanted):
        found[device.name.casefold()] = reverse("sb-thiet-bi", args=[device.pk])
    for page in _by_name(Page.objects.alive(), "title", wanted):
        found[page.title.casefold()] = page.get_absolute_url()
    return found


def pages_linking(titles, skip=None):
    """Trang có nhắc [[một trong các tên này]]."""
    match = Q()
    for title in titles:
        match |= Q(body__icontains=f"[[{title}]]")
    return Page.objects.alive().filter(match).exclude(pk=skip) if match else Page.objects.none()


def titles_of(page):
    return {page.title, *page.versions.values_list("title", flat=True)}
