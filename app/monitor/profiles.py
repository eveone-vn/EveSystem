"""Mỗi loại thiết bị đọc những module nào của snmp_exporter (docker/snmp_exporter/snmp.yml)."""

from django.db import models


class Profile(models.TextChoices):
    MIKROTIK = "mikrotik", "MikroTik"
    FORTIGATE = "fortigate", "FortiGate"
    WINDOWS = "windows", "Windows Server"
    ESXI = "esxi", "VMware ESXi"
    SYNOLOGY = "synology", "Synology"
    OTHER = "other", "Loại khác"


# Cài được agent. Các loại còn lại chỉ có SNMP.
WITH_AGENT = (Profile.WINDOWS,)

COMMON = ("system", "ports")
# Hỏi mỗi 60 giây.
FAST = {
    Profile.MIKROTIK: ("host", "storage", "mikrotik"),
    Profile.FORTIGATE: ("fortigate",),
    Profile.WINDOWS: ("host",),
    Profile.ESXI: ("host", "esxi"),
    Profile.SYNOLOGY: ("host", "synology"),
}
# Hỏi mỗi 5 phút.
SLOW = {
    Profile.WINDOWS: ("storage",),
    Profile.ESXI: ("storage",),
    Profile.SYNOLOGY: ("synology_disks",),
}
# Nút Thử kết nối: module, số liệu chỉ loại này mới có. Không thấy là chọn nhầm loại.
SIGN = {
    Profile.MIKROTIK: ("mikrotik", "mtxrLicVersion"),
    Profile.FORTIGATE: ("fortigate", "fgSysVersion"),
    Profile.WINDOWS: ("host", "hrProcessorLoad"),
    Profile.ESXI: ("esxi", "vmwProdVersion"),
    Profile.SYNOLOGY: ("synology", "dsmVersion"),
}
WORDS = {
    Profile.MIKROTIK: ("mikrotik", "routeros", "routerboard"),
    Profile.FORTIGATE: ("fortigate", "fortinet", "fortiwifi", "fortios"),
    Profile.ESXI: ("esxi", "vmware"),
    Profile.WINDOWS: ("windows",),
    Profile.SYNOLOGY: ("synology", "diskstation", "rackstation"),
}


def fast(profile):
    return COMMON + FAST.get(profile, ())


def slow(profile):
    return SLOW.get(profile, ())


def guess(device):
    """Gợi ý theo hãng, model, firmware đã ghi. Người dùng đổi lại được."""
    text = f"{device.vendor} {device.model} {device.firmware}".lower()
    for profile, words in WORDS.items():
        if any(word in text for word in words):
            return profile
    return Profile.OTHER
