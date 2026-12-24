"""Cách để thiết bị tự về như cũ khi lỡ tay làm mất đường vào, theo tài liệu của từng hãng."""

from .models import DeviceAccount

Platform = DeviceAccount.Platform
RELOAD = "Chưa lưu (write memory) thì hết 10 phút switch khởi động lại, về cấu hình đã lưu."
# Hãng: (lệnh gõ trước khi sửa, lệnh gõ khi sửa xong, giải thích).
TIPS = {
    Platform.FORTIGATE: (
        "config system global\nset cfg-save revert\nset cfg-revert-timeout 600\nend",
        "execute cfg save",
        "Quá 10 phút chưa lưu thì FortiGate khởi động lại, về cấu hình cũ. Xong việc đặt lại "
        "cfg-save automatic.",
    ),
    Platform.CISCO_IOS: (
        "configure terminal revert timer 10",
        "configure confirm",
        "Quá 10 phút chưa xác nhận thì tự về như cũ. Thiết bị phải khai sẵn mục archive.",
    ),
    Platform.CISCO_SB: ("reload in 10", "reload cancel", RELOAD),
    Platform.RUIJIE: ("reload in 10", "reload cancel", RELOAD),
    Platform.ARUBA_SWITCH: ("reload after 10", "no reload", RELOAD),
    Platform.ARUBA_CX: (
        "checkpoint auto 10",
        "checkpoint auto confirm",
        "Quá 10 phút chưa xác nhận thì switch tự về như cũ.",
    ),
}


def tip_for(platform):
    if platform not in TIPS:
        return None
    first, last, why = TIPS[platform]
    return {"first": first, "last": last, "why": why}
