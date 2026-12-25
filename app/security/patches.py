"""So danh mục thiết bị với hai danh sách đã tải, ngay trong EveSystem."""

from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from inventory.models import Device

from . import findings, products
from .feeds import KEV
from .findings import Seen
from .models import Feed, Level, Source

SOON = timedelta(days=90)
# Lỗ hổng thêm vào KEV đã lâu thì bản vá cũng đã có lâu, không nhắc lại.
KEV_SPAN = timedelta(days=365)
SHOWN_CVES = 15


def _date(day):
    return f"{day:%d/%m/%Y}"


def _end_of_support(device, product, cycle, today):
    end = date.fromisoformat(cycle["end"]) if cycle["end"] else None
    is_over = end <= today if end else cycle["is_over"]
    if not is_over and (end is None or end > today + SOON):
        return None
    name = f"{product.name} {cycle['name']}"
    when = f" từ {_date(end)}" if end else ""
    return Seen(
        key=f"patch:eol:{device.pk}",
        # RouterOS mỗi nhánh chỉ sống vài tháng, lên nhánh mới là chuyện thường.
        level=Level.MEDIUM if not is_over or product.key == "routeros" else Level.HIGH,
        title=f"{name} hết hỗ trợ{when}"
        if is_over
        else f"{name} sắp hết hỗ trợ, ngày {_date(end)}",
        device_id=device.pk,
        why="Hết hỗ trợ thì hãng không ra bản vá nữa. Lỗ hổng mới tìm thấy sẽ mở mãi.",
        evidence=f"Firmware trong danh mục: {device.firmware or device.model}",
        fix="1. Backup cấu hình thiết bị.\n"
        "2. Xem đường nâng cấp trên trang của hãng, chọn nhánh còn hỗ trợ.\n"
        "3. Nâng cấp trong giờ bảo trì, kiểm tra lại VPN, Internet.\n"
        "4. Sửa ô Firmware của thiết bị trong EveSystem. Lần kiểm tra sau mục này chuyển sang "
        "Chờ xác nhận.\n"
        "Quay về: cài lại bản cũ, khôi phục cấu hình vừa backup.",
        link=_cycle_link(product),
        mark=f"{cycle['name']} {cycle['end']}",
    )


def _cycle_link(product):
    return f"https://endoflife.date/{product.cycle_list}"


def _newer(device, product, cycle):
    latest = products.newer_patch(product, device, cycle)
    if not latest:
        return None
    return Seen(
        key=f"patch:newer:{device.pk}",
        level=Level.LOW,
        title=f"Có bản vá {product.name} {latest}",
        device_id=device.pk,
        why="Bản vá mới trong cùng nhánh thường sửa lỗi, vá lỗ hổng của bản đang chạy.",
        evidence=f"Firmware trong danh mục: {device.firmware}\nBản mới nhất của nhánh: {latest}",
        fix="1. Đọc ghi chú phát hành của hãng.\n2. Backup cấu hình.\n"
        "3. Cập nhật trong giờ bảo trì.\n4. Sửa ô Firmware của thiết bị trong EveSystem.",
        link=_cycle_link(product),
        mark=f"{device.firmware} {latest}",
    )


def _exploited(device, product, rows):
    rows = [row for row in rows if product.key in row["products"]]
    if not rows:
        return None
    rows.sort(key=lambda row: (row["added"], row["cve"]), reverse=True)
    lines = [
        f"{row['cve']}, thêm ngày {_date(date.fromisoformat(row['added']))}"
        + (", đã dùng để tống tiền" if row["ransomware"] else "")
        + f"\n{row['about']}"
        for row in rows[:SHOWN_CVES]
    ]
    if len(rows) > SHOWN_CVES:
        lines.append(f"Còn {len(rows) - SHOWN_CVES} lỗ hổng cũ hơn")
    firmware = device.firmware or "chưa ghi"
    newest = " ".join(row["cve"] for row in rows if row["added"] == rows[0]["added"])
    return Seen(
        key=f"patch:kev:{device.pk}",
        level=Level.HIGH,
        title=f"{product.name}: {len(rows)} lỗ hổng đang bị khai thác, cần đối chiếu phiên bản",
        device_id=device.pk,
        why="CISA xác nhận những lỗ hổng này đã bị dùng để tấn công thật trong 12 tháng qua. "
        "Danh sách không ghi phiên bản, nên EveSystem chưa biết thiết bị này có dính hay không.",
        evidence=f"Firmware trong danh mục: {firmware}\n\n" + "\n\n".join(lines),
        fix="1. Mở trang thông báo bảo mật của hãng, tìm từng mã CVE ở trên.\n"
        "2. So phiên bản đang chạy với cột phiên bản bị ảnh hưởng.\n"
        "3. Bị ảnh hưởng thì backup cấu hình, nâng cấp, sửa ô Firmware.\n"
        "4. Không bị ảnh hưởng thì chọn Không ảnh hưởng. Có lỗ hổng mới hoặc đổi firmware thì "
        "EveSystem mở lại mục này.",
        link="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
        mark=f"{device.firmware} {newest}",
        is_sure=False,
    )


def compare(now=None):
    """Chạy trong bộ chạy nền. Danh sách nào chưa tải được thì phần đó giữ nguyên như cũ."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    feeds = {feed.name: feed.data for feed in Feed.objects.exclude(fetched_at=None)}
    since = (today - KEV_SPAN).isoformat()
    recent = [row for row in feeds.get(KEV, ()) if row["added"] >= since]
    seen, by_cycle, by_kev = [], [], []
    renamed = Q(pk__in=[])
    for device in Device.objects.all():
        product = products.of_device(device) if device.is_active else None
        cycles = feeds.get(product.cycle_list) if product else None
        cycle = products.cycle_of(product, device, cycles) if cycles else None
        # Đổi hãng, ngừng dùng thì phát hiện cũ cũng hết. Đọc không ra phiên bản thì để nguyên.
        if cycle or product is None or not product.cycle_list:
            by_cycle.append(device.pk)
        else:
            # Nay nhận ra là sản phẩm khác thì phát hiện của sản phẩm cũ hết, dù chưa có danh sách.
            renamed |= Q(device=device.pk) & ~Q(link=_cycle_link(product))
        if KEV in feeds:
            by_kev.append(device.pk)
        if cycle:
            seen += [_end_of_support(device, product, cycle, today), _newer(device, product, cycle)]
        if product and recent:
            seen.append(_exploited(device, product, recent))
    covered = Q(key__startswith="patch:kev:", device__in=by_kev) | (
        ~Q(key__startswith="patch:kev:") & (Q(device__in=by_cycle) | renamed)
    )
    findings.report(Source.PATCH, filter(None, seen), covered, now)


def unknown_devices():
    """Thiết bị chưa xét được, kèm lý do, để người dùng bổ sung danh mục."""
    feeds = {feed.name: feed.data for feed in Feed.objects.exclude(fetched_at=None)}
    rows = []
    for device in Device.objects.filter(is_active=True):
        product = products.of_device(device)
        if product is None:
            rows.append((device, "Chưa nhận ra sản phẩm từ hãng, model"))
        elif not product.cycle_list:
            rows.append((device, f"endoflife.date không theo dõi {product.name}"))
        elif not device.firmware and product.key != "windows":
            rows.append((device, "Chưa ghi firmware"))
        elif product.cycle_list in feeds and not products.cycle_of(
            product, device, feeds[product.cycle_list]
        ):
            rows.append((device, "Không đọc được phiên bản từ ô Firmware"))
    return rows
