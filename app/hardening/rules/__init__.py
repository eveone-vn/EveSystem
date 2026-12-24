from connect.models import DeviceAccount

from .. import parse
from . import cisco, esxi, fortigate, linux, mikrotik, switches, windows

Platform = DeviceAccount.Platform

# Loại thiết bị: (cách đọc file cấu hình, các quy tắc, điều không xem được từ file này).
BOOK = {
    Platform.FORTIGATE: (
        parse.FortiConfig,
        fortigate.RULES,
        "Không biết phiên bản firmware có lỗ hổng không, xem ở mục Bản vá.",
    ),
    Platform.MIKROTIK: (
        parse.MikrotikConfig,
        mikrotik.RULES,
        "Bản xuất của RouterOS không có danh sách người dùng. Tự xem ở System > Users: còn tài "
        "khoản admin không, ai có quyền full.",
    ),
    Platform.CISCO_IOS: (
        parse.LineConfig,
        cisco.IOS_RULES,
        "Mỗi bản IOS có giá trị mặc định khác nhau. Mục nào không đủ căn cứ thì ghi là Chưa rõ.",
    ),
    Platform.CISCO_SB: (
        parse.LineConfig,
        cisco.SB_RULES,
        "Không biết người dùng nào còn đặt mật khẩu yếu vì mật khẩu đã được mã hoá.",
    ),
    Platform.ARUBA_SWITCH: (
        parse.LineConfig,
        switches.OS_RULES,
        "Không thấy được SNMPv3 user đặt thuật toán gì, chạy show snmpv3 user để xem.",
    ),
    Platform.ARUBA_CX: (
        parse.LineConfig,
        switches.CX_RULES,
        "Không xét danh sách máy được vào SSH vì tuỳ cách đặt VRF quản trị.",
    ),
    Platform.RUIJIE: (
        parse.LineConfig,
        switches.RUIJIE_RULES,
        "Chỉ có tài liệu của vài dòng máy RGOS. Mục nào không đủ căn cứ thì ghi là Chưa rõ.",
    ),
    Platform.LINUX: (
        parse.FileConfig,
        linux.RULES,
        "Tài khoản đọc không có quyền root nên không xem được mật khẩu yếu, luật chi tiết của "
        "tường lửa.",
    ),
    Platform.WINDOWS: (
        parse.SettingConfig,
        windows.RULES,
        "Chỉ xem được cài đặt trong registry. Bản vá, phần mềm diệt virus, quyền thư mục chia sẻ "
        "phải xem ở chỗ khác. Phần này chưa thử trên Windows Server thật.",
    ),
    Platform.ESXI: (
        parse.SettingConfig,
        esxi.RULES,
        "Chỉ đọc từng máy ESXi, không đọc cài đặt của vCenter. Bản vá xem ở mục Bản vá.",
    ),
}


def rules_of(platform):
    return BOOK[platform][1] if platform in BOOK else []
