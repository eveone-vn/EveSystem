"""Ghi danh sách thiết bị cho Prometheus.

Prometheus theo dõi thư mục này, file đổi thì tự nhận. Ghi ra file tạm rồi đổi tên
để Prometheus không bao giờ đọc phải file mới ghi một nửa.
"""

import json

from django.conf import settings

from .models import Monitor

REACH = "ket-noi.json"


def _entry(monitor):
    return {"targets": [monitor.device.mgmt_ip], "labels": {"device": str(monitor.device_id)}}


def build():
    monitors = Monitor.objects.running().select_related("device").order_by("device_id")
    return {REACH: [_entry(monitor) for monitor in monitors]}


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
