"""Mỗi loại thiết bị đọc những module nào của snmp_exporter (docker/snmp_exporter/snmp.yml)."""

from dataclasses import dataclass

from django.db import models


class Profile(models.TextChoices):
    MIKROTIK = "mikrotik", "MikroTik"
    FORTIGATE = "fortigate", "FortiGate"
    WINDOWS = "windows", "Windows Server"
    ESXI = "esxi", "VMware ESXi"
    SYNOLOGY = "synology", "Synology"
    LINUX = "linux", "Linux"
    CISCO = "cisco", "Cisco"
    RUIJIE = "ruijie", "Ruijie"
    UNIFI = "unifi", "UniFi"
    ARUBA = "aruba", "Aruba"
    IDRAC = "idrac", "Dell iDRAC"
    UPS = "ups", "Bộ lưu điện (UPS)"
    OTHER = "other", "Loại khác"


# Cài được agent. Các loại còn lại chỉ có SNMP.
WITH_AGENT = (Profile.WINDOWS, Profile.LINUX)

COMMON = ("system", "ports")
# Hỏi mỗi 60 giây.
FAST = {
    Profile.MIKROTIK: ("host", "storage", "mikrotik"),
    Profile.FORTIGATE: ("fortigate",),
    Profile.WINDOWS: ("host",),
    Profile.ESXI: ("host", "esxi"),
    Profile.SYNOLOGY: ("host", "memory", "synology", "synology_ups"),
    Profile.LINUX: ("host", "memory"),
    Profile.CISCO: ("cisco",),
    Profile.RUIJIE: ("ruijie",),
    Profile.UNIFI: ("host", "memory", "unifi"),
    Profile.ARUBA: ("aruba",),
    Profile.IDRAC: ("idrac",),
    Profile.UPS: ("ups", "apc"),
}
# Hỏi mỗi 5 phút.
SLOW = {
    Profile.WINDOWS: ("storage",),
    Profile.ESXI: ("storage",),
    Profile.SYNOLOGY: ("synology_disks",),
    Profile.LINUX: ("storage",),
    Profile.IDRAC: ("idrac_disks",),
}


@dataclass(frozen=True)
class Sign:
    """Số liệu chỉ loại này mới có. Bấm Thử kết nối không thấy thì là chọn nhầm loại."""

    # Cần nhiều module thì cách nhau dấu phẩy.
    module: str
    # Một hãng có nhiều dòng máy, mỗi dòng một tên. Có một trong số này là đúng.
    metrics: tuple
    text: str = "Đọc được CPU"


# UniFi không có tên vì switch UniFi chỉ trả số liệu cổng mạng.
SIGN = {
    Profile.MIKROTIK: Sign("mikrotik", ("mtxrLicVersion",), "Phiên bản {}"),
    Profile.FORTIGATE: Sign("fortigate", ("fgSysVersion",), "Phiên bản {}"),
    Profile.WINDOWS: Sign("host", ("hrProcessorLoad",)),
    Profile.ESXI: Sign("esxi", ("vmwProdVersion",), "Phiên bản {}"),
    Profile.SYNOLOGY: Sign("synology", ("dsmVersion",), "Phiên bản {}"),
    Profile.LINUX: Sign("memory", ("memTotalReal",), "Đọc được RAM"),
    Profile.CISCO: Sign("cisco", ("cpmCPUTotal1minRev", "rlCpuUtilDuringLastMinute")),
    Profile.RUIJIE: Sign("ruijie", ("ruijieCPUUtilization1Min",)),
    Profile.ARUBA: Sign(
        "aruba", ("aiAPCPUUtilization", "hpSwitchCpuStat", "arubaWiredSystemInfoCpu")
    ),
    Profile.IDRAC: Sign("idrac", ("systemModelName", "racFirmwareVersion"), "Máy chủ {}"),
    Profile.UPS: Sign("ups,apc", ("upsBasicIdentModel", "upsIdentModel"), "Model {}"),
}
WORDS = {
    Profile.MIKROTIK: ("mikrotik", "routeros", "routerboard"),
    Profile.FORTIGATE: ("fortigate", "fortinet", "fortiwifi", "fortios"),
    Profile.ESXI: ("esxi", "vmware"),
    Profile.WINDOWS: ("windows",),
    Profile.SYNOLOGY: ("synology", "diskstation", "rackstation"),
    Profile.LINUX: ("linux", "ubuntu", "debian", "centos", "red hat", "rocky", "proxmox"),
    Profile.CISCO: ("cisco", "catalyst"),
    Profile.RUIJIE: ("ruijie", "reyee"),
    Profile.UNIFI: ("unifi", "ubiquiti"),
    Profile.ARUBA: ("aruba", "procurve"),
    Profile.IDRAC: ("idrac",),
    Profile.UPS: ("smart-ups", "smart ups", "easy ups", "symmetra", "santak", "cyberpower"),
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
    if device.kind == device.Kind.UPS:
        return Profile.UPS
    return Profile.OTHER
