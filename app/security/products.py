"""Nhận ra sản phẩm, phiên bản từ danh mục thiết bị, đối chiếu với tên trong hai danh sách."""

import re
from dataclasses import dataclass

from inventory.models import Device


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    # Nhận ra từ hãng, model, firmware đã ghi trong danh mục.
    hint: str
    # Hãng, tên sản phẩm trong danh sách KEV của CISA.
    maker: str
    named: str
    # Tên trên endoflife.date, trống nếu trang đó không theo dõi.
    cycle_list: str = ""
    # Cách đọc phiên bản, nhóm 1 là tên nhánh như trên endoflife.date.
    version: str = r"(?<![\d.])(\d+\.\d+)(?:\.\d+)*"
    # Hãng ghi bản vá mới nhất của từng nhánh theo cùng kiểu số với firmware.
    has_patches: bool = False
    kind: str = ""


PRODUCTS = [
    Product("fortios", "FortiOS", r"forti(?:os|gate)", r"fortinet", r"\bFortiOS\b", "fortios",
            kind=Device.Kind.FIREWALL),
    Product("routeros", "RouterOS", r"mikrotik|routeros", r"mikrotik", r"\bRouterOS\b", "routeros",
            has_patches=True),
    Product("ios-xe", "Cisco IOS XE", r"ios[ -]?xe", r"cisco", r"\bIOS XE\b", "cisco-ios-xe"),
    Product("ios", "Cisco IOS", r"cisco.*\bios\b(?! ?x)", r"cisco", r"\bIOS\b(?! X)"),
    Product("esxi", "VMware ESXi", r"\besxi\b", r"vmware|broadcom", r"\bESXi?\b", "esxi"),
    Product("windows", "Windows Server", r"windows server", r"microsoft",
            r"\AMicrosoft Windows\b(?! Server Update)", "windows-server",
            version=r"\b(20\d\d(?:[ -]?r2)?)\b"),
    Product("ubuntu", "Ubuntu", r"\bubuntu\b", r"linux", r"\bKernel\b", "ubuntu",
            version=r"\b(\d\d\.\d\d)\b"),
    Product("debian", "Debian", r"\bdebian\b", r"linux", r"\bKernel\b", "debian",
            version=r"\b(\d+)(?:\.\d+)?\b"),
    Product("proxmox-backup", "Proxmox Backup Server", r"\bproxmox backup\b|\bpbs\b", r"proxmox",
            r"Backup Server", "proxmox-backup-server", version=r"\b(\d+)(?:\.\d+)*\b"),
    # Mail Gateway, Datacenter Manager là sản phẩm khác, đánh số phiên bản riêng.
    Product("proxmox", "Proxmox VE",
            r"\A(?!.*\b(?:mail gateway|pmg|datacenter manager|pdm)\b).*\bproxmox\b",
            r"proxmox|linux", r"\bKernel\b|Proxmox",
            "proxmox-ve", version=r"\b(\d+)(?:\.\d+)*\b"),
    Product("dsm", "Synology DSM", r"\bsynology\b|\bdsm\b", r"synology", r"\bDSM\b|DiskStation"),
    Product("qnap", "QNAP", r"\bqnap\b|\bqts\b", r"qnap", r"\bQTS\b|\bNAS\b|QNAP"),
    Product("unifi", "UniFi", r"\bunifi\b|\bubiquiti\b", r"ubiquiti", r"UniFi"),
    Product("aruba", "Aruba", r"\baruba\b", r"hewlett|hpe|aruba", r"Aruba"),
    Product("ruijie", "Ruijie", r"\bruijie\b", r"ruijie", r"."),
]  # fmt: skip
CYCLE_LISTS = [product.cycle_list for product in PRODUCTS if product.cycle_list]


def of_device(device):
    text = f"{device.vendor} {device.model} {device.firmware}"
    for product in PRODUCTS:
        if re.search(product.hint, text, re.IGNORECASE):
            return product
        # Tường lửa ghi hãng Fortinet, model 60F: không có chữ FortiGate nhưng vẫn là FortiOS.
        if product.kind and product.kind == device.kind:
            if re.search(product.maker, device.vendor, re.IGNORECASE):
                return product
    return None


def _numbers(text):
    return tuple(int(part) for part in text.split("."))


def cycle_of(product, device, cycles):
    """Nhánh phiên bản của thiết bị trong danh sách, None nếu firmware chưa ghi hoặc lạ."""
    # Windows Server hay được ghi ở model, các hãng khác ghi phiên bản ở firmware.
    texts = [device.firmware] + ([device.model] if product.key == "windows" else [])
    for text in texts:
        for found in re.finditer(product.version, text, re.IGNORECASE):
            name = re.sub(r"[ -]?r2", "-r2", found[1].lower())
            for cycle in cycles:
                if cycle["name"].lower() == name:
                    return cycle
    return None


def newer_patch(product, device, cycle):
    """Bản vá mới hơn bản đang chạy, rỗng nếu đang mới nhất hoặc không so được."""
    latest = cycle.get("latest") or ""
    # RouterOS bản đầu của nhánh ghi là 7.24, không có số thứ ba.
    running = re.search(
        rf"(?<![\d.]){re.escape(cycle['name'])}(?:\.\d+)*(?![\w.])", device.firmware
    )
    if not product.has_patches or not running or not re.fullmatch(r"\d+(\.\d+)+", latest):
        return ""
    return latest if _numbers(latest) > _numbers(running[0]) else ""
