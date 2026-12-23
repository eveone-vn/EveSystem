"""Ghi danh sách thiết bị cho Prometheus.

Prometheus theo dõi thư mục này, file đổi thì tự nhận. Ghi ra file tạm rồi đổi tên
để Prometheus không bao giờ đọc phải file mới ghi một nửa.
"""

import json

from django.conf import settings

from . import snmp
from .models import Monitor

REACH = "ket-noi.json"
SNMP = "snmp.json"


def _entry(monitor, **labels):
    labels = {"device": str(monitor.device_id)} | labels
    return {"targets": [monitor.device.mgmt_ip], "labels": labels}


def _snmp_entry(monitor):
    return _entry(
        monitor,
        __param_auth=monitor.account.export_name,
        __param_module=",".join(snmp.MODULES),
    )


def build():
    monitors = list(
        Monitor.objects.running().select_related("device", "account").order_by("device_id")
    )
    return {
        REACH: [_entry(monitor) for monitor in monitors],
        SNMP: [_snmp_entry(monitor) for monitor in monitors if monitor.account],
    }


def write():
    """Trả về tên các file vừa đổi. Không đổi thì không ghi, đỡ làm Prometheus nạp lại."""
    changed = []
    for name, entries in build().items():
        path = settings.TARGET_DIR / name
        text = json.dumps(entries, ensure_ascii=False, indent=1)
        if path.exists() and path.read_text() == text:
            continue
        draft = path.with_suffix(".tam")
        draft.write_text(text)
        draft.replace(path)
        changed.append(name)
    return changed
