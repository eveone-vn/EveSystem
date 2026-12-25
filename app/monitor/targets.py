"""Ghi danh sách thiết bị cho Prometheus.

Prometheus theo dõi thư mục này, file đổi thì tự nhận. Ghi ra file tạm rồi đổi tên
để Prometheus không bao giờ đọc phải file mới ghi một nửa.
"""

import json

from django.conf import settings

from internet.models import NetSettings

from . import agent, pace, profiles
from .models import Monitor

REACH = "ket-noi.json"
SNMP = "snmp.json"
SNMP_SLOW = "snmp-cham.json"
AGENT = "agent.json"
INTERNET = "internet.json"


def _entry(monitor, **labels):
    labels = {"device": str(monitor.device_id)} | labels
    return {"targets": [monitor.device.mgmt_ip], "labels": labels}


def _snmp_entries(monitors, modules_of, rhythm=lambda monitor: {}):
    found = []
    for monitor in monitors:
        modules = modules_of(monitor.profile)
        if monitor.account and modules:
            labels = {
                "__param_auth": monitor.account.export_name,
                "__param_module": ",".join(pace.modules(monitor, modules)),
            } | rhythm(monitor)
            found.append(_entry(monitor, **labels))
    return found


def _agent_entry(monitor):
    return _entry(monitor, **pace.labels(monitor)) | {
        "targets": [agent.address(monitor.device, monitor.profile)]
    }


def build():
    monitors = list(
        Monitor.objects.running().select_related("device", "account").order_by("device_id")
    )
    every = pace.ping_seconds(monitors)
    return {
        REACH: [
            _entry(monitor, __scrape_interval__=f"{every[monitor.device_id]}s")
            for monitor in monitors
        ],
        SNMP: _snmp_entries(monitors, profiles.fast, pace.labels),
        SNMP_SLOW: _snmp_entries(monitors, profiles.slow),
        INTERNET: [
            {"targets": [address], "labels": {"target": address}}
            for address in NetSettings.load().targets
        ],
        AGENT: [_agent_entry(monitor) for monitor in monitors if monitor.uses_agent],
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
