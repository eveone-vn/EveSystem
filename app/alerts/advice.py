"""Bảng cảnh báo: đang thấy gì, ảnh hưởng tới đâu, nên làm gì trước.

Các bước viết sẵn theo loại sự cố, loại thiết bị nên lúc mất Internet, tắt trợ lý vẫn dùng được.
Bước nào có thể làm gián đoạn dịch vụ thì nói rõ trong chính bước đó.
"""

from datetime import timedelta

from django.db.models import Q
from django.utils.timezone import localtime

from diagram.models import Link, ServerRole
from inventory.models import Device
from journal.models import Entry
from monitor import infra, status
from monitor.charts import readable
from monitor.models import Monitor
from monitor.prometheus import PrometheusDown, query
from monitor.templatetags.so_lieu import bps, khoang

from .flows import WAYS
from .models import Kind

# Thay đổi cấu hình trong chừng này trước lúc xảy ra sự cố thì đáng nghi.
NEARBY = timedelta(hours=3)
SOME = 4

Type = Device.Kind

LOST = {
    Type.FIREWALL: (
        "Xem đèn nguồn, đèn cổng WAN, LAN. Không có người tại chỗ thì gọi người ở địa điểm đó.",
        "Vào thử bằng cổng quản trị khác hoặc cáp console. Vào được thì xem CPU, RAM, session.",
        "Vẫn không vào được mới khởi động lại. Cả địa điểm mất mạng trong lúc này, báo trước.",
    ),
    Type.ROUTER: (
        "Xem đèn nguồn, đèn cổng nối ra Internet. Nhà mạng có đang báo sự cố không.",
        "Vào thử bằng Winbox theo địa chỉ MAC hoặc cáp console từ máy cùng mạng.",
        "Vẫn không vào được mới khởi động lại. Địa điểm này mất Internet, VPN trong lúc đó.",
    ),
    Type.SWITCH: (
        "Xem cổng uplink trên switch phía trên còn sáng không, thử đổi dây, đổi cổng.",
        "Tới tủ rack xem đèn nguồn, ổ cắm, UPS. Có nguồn mà không có đèn thì hỏng nguồn.",
        "Có nguồn, có link mà vẫn không vào được thì cắm console xem log trước khi khởi động lại.",
    ),
    Type.WIFI: (
        "Xem cổng PoE của switch đang cấp nguồn cho Access Point này.",
        "Tắt rồi bật lại PoE đúng cổng đó. Chỉ người dùng Wi-Fi quanh đây bị ngắt khoảng 2 phút.",
        "Vẫn mất thì đổi dây, đổi cổng rồi mới thay Access Point.",
    ),
    Type.SERVER: (
        "Mở iDRAC, iLO hoặc màn hình tại chỗ xem máy có đang bật, có báo lỗi phần cứng không.",
        "Máy vẫn chạy thì kiểm tra card mạng, cổng switch, VLAN của cổng đó.",
        "Máy treo hẳn mới khởi động lại. Máy ảo, dịch vụ trên máy này đều dừng, nên báo trước.",
    ),
    Type.VM: (
        "Mở console máy ảo trong vSphere Client, xem Windows có đang treo hoặc đang cập nhật.",
        "Kiểm tra card mạng ảo: ô Connected còn được chọn, đúng port group.",
        "Vẫn không trả lời thì Restart Guest OS. Reset chỉ dùng khi treo hẳn, "
        "vì có thể mất dữ liệu chưa lưu.",
    ),
    Type.STORAGE: (
        "Xem đèn trạng thái trên NAS, thử mở DSM từ máy cùng mạng.",
        "Kiểm tra cổng switch, dây mạng, IP có bị trùng không.",
        "Không tự rút nguồn khi đèn ổ cứng còn nháy, có thể hỏng volume. "
        "Giữ nút nguồn để tắt đúng cách.",
    ),
    Type.UPS: (
        "Xem đèn, màn hình của UPS: đang chạy bằng điện lưới hay bằng pin.",
        "Kiểm tra dây mạng của card quản trị.",
        "UPS chạy bằng pin thì chuẩn bị tắt máy chủ theo quy trình trước khi hết pin.",
    ),
}
LOST_OTHER = (
    "Kiểm tra nguồn, dây mạng của thiết bị.",
    "Xem cổng switch nối tới thiết bị còn sáng không, đúng VLAN không.",
    "Khởi động lại thiết bị rồi chờ 2 phút.",
)
SITE = (
    "Gọi người tại địa điểm: có điện không, đèn trên router, tường lửa thế nào.",
    "Hỏi nhà mạng về đường truyền. Có đường dự phòng thì chuyển sang.",
    "Có điện, có Internet mà vẫn mất thì xem đường VPN trên tường lửa ở trụ sở.",
)
STEPS = {
    Kind.ALL: (
        "Kiểm tra máy đang chạy EveSystem: card mạng, cổng switch, tường lửa của máy chủ này.",
        "Từ một máy khác trong mạng, ping thử vài thiết bị. Máy đó vào được thì lỗi ở EveSystem.",
        "Máy khác cũng không vào được thì mất mạng trụ sở, xem core switch, tường lửa trước.",
    ),
    Kind.SITE: SITE,
    Kind.RAM: (
        "Xem tiến trình nào chiếm RAM nhiều nhất, có tăng dần theo ngày không.",
        "Tăng dần thì ứng dụng bị rò bộ nhớ, hẹn giờ khởi động lại dịch vụ đó ngoài giờ làm việc.",
        "Luôn cao thì cần thêm RAM hoặc chuyển bớt việc sang máy khác.",
    ),
    Kind.STORAGE: (
        "Kiểm tra bản backup gần nhất có đạt không trước khi đụng vào ổ cứng.",
        "Xác định đúng số khe của ổ hỏng trên giao diện quản trị, đối chiếu serial.",
        "Thay ổ cùng loại, dung lượng bằng hoặc lớn hơn, chờ RAID dựng lại xong mới thay ổ khác.",
    ),
    Kind.PART: (
        "Mở giao diện quản trị của máy (iDRAC, iLO, DSM), xem bộ phận nào báo lỗi, từ lúc nào.",
        "Còn bảo hành thì chụp màn hình, gửi hãng kèm serial.",
        "Bộ phận dự phòng còn chạy thì hẹn giờ bảo trì để thay, không cần tắt máy ngay.",
    ),
    Kind.VPN: (
        "Xem Internet ở cả hai đầu còn chạy không. Một đầu mất Internet thì VPN tự nối lại sau.",
        "Trên FortiGate mở IPsec Monitor, chọn đúng đường hầm rồi bấm Bring Up.",
        "Vẫn không lên thì so khoá, Phase 1, Phase 2 hai đầu, xem lần đổi cấu hình gần nhất.",
    ),
    Kind.FLOW: (
        "Mở sự cố này xem các cổng cùng tăng, máy nào dùng nhiều nhất trong 10 phút đó.",
        "Hỏi người dùng máy đó: đang chép dữ liệu, cập nhật, backup hay xem phim. "
        "Đúng là việc bình thường thì bấm Bình thường.",
        "Không ai biết vì sao thì có thể máy bị nhiễm mã độc: tắt cổng switch của máy đó, "
        "quét virus trước khi cho nối lại.",
    ),
    Kind.REBOOT: (
        "Hỏi người cùng quản trị có ai vừa khởi động lại không.",
        "Xem nhật ký thiết bị quanh lúc đó: mất điện, cập nhật tự động hay lỗi phần cứng.",
        "Kiểm tra dịch vụ, máy ảo đã tự chạy lại đủ chưa.",
    ),
    Kind.UNREAD: (
        "Mở trang thiết bị, bấm Sửa khai báo rồi bấm Thử kết nối để biết chỗ cần sửa.",
        "Kiểm tra SNMP hoặc agent trên thiết bị còn bật, IP của EveSystem còn được phép.",
        "Vừa đổi mật khẩu SNMP thì nhập lại ở phần Giám sát.",
    ),
    Kind.NO_DATA: (
        "Trên máy chủ EveSystem, chạy docker compose ps, xem prometheus, snmp_exporter, "
        "blackbox_exporter phần nào đang dừng.",
        "Chạy docker compose up -d để bật lại phần bị dừng. Lệnh này không xoá dữ liệu.",
        "Chờ 2 phút. Trong lúc này số liệu trên trang là số cũ, chưa chắc còn đúng.",
    ),
    Kind.BACKUP: (
        "Mở Active Backup for Business trên NAS, xem nguyên nhân ở mục Activities.",
        "Hay gặp: volume NAS đầy, máy nguồn đang tắt, mật khẩu tài khoản backup đã đổi.",
        "Sửa xong thì chạy lại job ngay, không chờ tới lịch đêm.",
    ),
}
UPS = {
    "power": (
        "Hỏi người ở đó: mất điện cả khu hay chỉ nhảy aptomat của tủ này.",
        "Xem thời gian pin còn lại ở trên. Còn dưới 15 phút mà chưa có điện thì tắt máy ảo, "
        "máy chủ, sau cùng là NAS, theo đúng thứ tự đó.",
        "Có điện lại thì bật ngược lại: mạng, NAS, máy chủ, máy ảo. Chờ pin sạc đầy mới bảo trì.",
    ),
    "load": (
        "Xem thiết bị nào vừa cắm thêm vào UPS này.",
        "Chuyển bớt thiết bị không quan trọng (màn hình, máy in) sang ổ điện thường.",
        "Vẫn cao thì cần UPS lớn hơn. Quá 100% thì UPS có thể ngắt điện cả tủ khi mất điện lưới.",
    ),
}
UPS_BATTERY = (
    "Mở trang quản trị của UPS xem ngày thay pin gần nhất, tuổi pin. Pin thường dùng 3 tới 5 năm.",
    "Đặt pin đúng model của hãng, hẹn giờ bảo trì để thay.",
    "Trong lúc chờ thay, coi như UPS không giữ được điện: kiểm tra máy chủ đã tự tắt an toàn chưa.",
)
AD = {
    "locked": (
        "Xem tên các tài khoản bị khoá ở trang Active Directory, có tài khoản quản trị không.",
        "Nhiều tài khoản bị khoá cùng lúc thường do dò mật khẩu: tìm Event 4740 trên DC để biết "
        "máy nào gây ra, ngắt mạng máy đó nếu lạ.",
        "Chỉ một hai người thì hay do mật khẩu cũ còn lưu trên điện thoại, ổ mạng. "
        "Xoá mật khẩu cũ rồi mới mở khoá.",
    ),
    "sync": (
        "Trên DC, mở PowerShell chạy repadmin /replsummary để xem lỗi ở chiều nào, mã lỗi gì.",
        "Hay gặp: DC kia đang tắt, DNS trỏ sai, giờ hai máy lệch quá 5 phút, tường lửa chặn.",
        "Sửa xong chạy repadmin /syncall /AdeP. Lỗi quá 60 ngày thì không đồng bộ lại được, "
        "phải gỡ DC đó.",
    ),
    "check": (
        "Trên DC, mở Task Scheduler xem tác vụ EveSystem AD còn bật, lần chạy cuối có lỗi không.",
        "Bấm Run để chạy lại, chờ 5 phút.",
        "Vẫn lỗi thì tải lại bộ cài agent ở trang Giám sát, chạy lại trên DC.",
    ),
}
PORT = {
    "full": (
        "Mở trang cổng này xem lưu lượng tăng từ lúc nào, theo chiều vào hay ra.",
        "Hay gặp: backup, chép file lớn, cập nhật trong giờ làm việc. Dời sang ban đêm.",
        "Ngày nào cũng đầy thì gộp hai đường (LACP) hoặc chuyển sang cổng 10 Gbps.",
    ),
    "errors": (
        "Cắm lại dây hai đầu, thay thử dây mạng khác. Cổng quang thì lau đầu nối, thay module.",
        "So tốc độ, duplex hai đầu: phải cùng để tự động hoặc cùng đặt cố định giống nhau.",
        "Vẫn lỗi thì chuyển sang cổng khác. Hết lỗi là hỏng cổng cũ, ghi chú để không dùng nữa.",
    ),
}
ACCESS = {
    "login": (
        "Mở nhật ký thiết bị lúc đó xem tài khoản, địa chỉ máy đã vào. Hỏi người cùng quản trị.",
        "Không ai nhận thì đổi ngay mật khẩu quản trị của thiết bị, ngắt phiên đang mở.",
        "So cấu hình với bản backup trước lúc đó, đưa về bản cũ nếu bị sửa. "
        "Sau đó chỉ cho phép vào quản trị từ dải IP của bộ phận IT.",
    ),
    "guess": (
        "Mở nhật ký thiết bị xem địa chỉ máy đang thử. Có thể là phần mềm giữ mật khẩu cũ.",
        "Máy lạ thì chặn địa chỉ đó trên tường lửa hoặc tắt cổng switch của máy đó.",
        "Đã có lần đăng nhập được thì đổi mật khẩu ngay, xem cấu hình có bị sửa không. "
        "Tắt quản trị từ phía Internet nếu đang mở.",
    ),
}
LOGS = {
    "source": (
        "Mở trang Nguồn gửi nhật ký, xem địa chỉ chưa biết của thiết bị nào.",
        "Đúng là thiết bị của công ty thì thêm vào danh sách thiết bị hoặc ghi ở IP, VLAN.",
        "Không phải thì tìm máy đó theo địa chỉ MAC ở trang IP, VLAN, tắt cổng switch của nó.",
    ),
    "burst": (
        "Mở Nhật ký thiết bị, chọn 1 giờ gần nhất, xem dòng nào lặp lại nhiều nhất.",
        "Hay gặp: vòng lặp mạng, cổng chập chờn, vừa bật ghi mọi kết nối trên tường lửa.",
        "Nhật ký đầy ổ thì phần cũ nhất bị xoá trước, nên giảm mức ghi trên thiết bị sớm.",
    ),
}
DHCP = (
    "Xem dải nào gần hết, thiết bị nào đang giữ địa chỉ: có nhiều máy lạ, điện thoại khách không.",
    "Rút ngắn thời gian cấp (lease) cho Wi-Fi khách, xoá các địa chỉ giữ chỗ không còn dùng.",
    "Vẫn thiếu thì mở rộng dải địa chỉ hoặc tách thêm VLAN. Hết địa chỉ thì máy mới không vào "
    "được mạng, máy đang dùng không bị ảnh hưởng.",
)
CPU_NETWORK = (
    "Xem tiến trình nào chiếm CPU cao nhất, ví dụ show processes cpu sorted trên Cisco.",
    "Kiểm tra vòng lặp mạng: số lần đổi topology trong show spanning-tree detail, "
    "đèn cổng nháy cùng nhịp.",
    "So cấu hình với bản backup trước lúc xảy ra, đưa về bản cũ nếu đúng do lần sửa đó.",
)
CPU_SERVER = (
    "Mở Task Manager hoặc esxtop, xem tiến trình, máy ảo nào đang chiếm CPU.",
    "Hay gặp: Windows Update, quét virus, backup chạy trong giờ làm việc.",
    "Tiến trình lạ, không rõ nguồn gốc thì ngắt mạng máy đó, kiểm tra mã độc trước khi tắt.",
)
DISK_HOST = (
    "Trong vSphere Client, xem Snapshots cũ của từng máy ảo, đây là nguyên nhân hay gặp.",
    "Xoá snapshot không còn cần, sau khi chắc chắn đã có backup.",
    "Vẫn thiếu thì chuyển bớt máy ảo sang datastore khác.",
)
DISK_NAS = (
    "Mở Storage Manager, xem thư mục nào chiếm nhiều nhất, thùng rác đã dọn chưa.",
    "Giảm số bản giữ lại của job backup, bản cũ được xoá ở lần chạy sau.",
    "Vẫn thiếu thì thêm ổ cứng hoặc chuyển dữ liệu cũ sang nơi khác.",
)
DISK_OTHER = (
    "Tìm thư mục chiếm nhiều nhất, ví dụ bằng WinDirStat hoặc TreeSize.",
    "Dọn file tạm, log cũ, bản cập nhật Windows đã cài bằng Disk Cleanup.",
    "Vẫn thiếu thì tăng dung lượng ổ đĩa. Máy ảo tăng được khi đang chạy.",
)


OWN_STEPS = {Kind.PORT: PORT, Kind.ACCESS: ACCESS, Kind.LOGS: LOGS}


def steps(incident):
    """Ba việc nên làm, theo đúng thứ tự."""
    kind = incident.device.kind if incident.device else ""
    if incident.kind == Kind.LOST:
        return LOST.get(kind, LOST_OTHER)
    if incident.kind == Kind.CPU:
        return CPU_NETWORK if kind in Device.NETWORK else CPU_SERVER
    if incident.kind == Kind.DISK:
        return {Type.SERVER: DISK_HOST, Type.STORAGE: DISK_NAS}.get(kind, DISK_OTHER)
    if incident.kind == Kind.UPS:
        return UPS.get(incident.item, UPS["power"])
    if incident.kind == Kind.AD:
        return AD.get(incident.item.partition(":")[0], AD["check"])
    if incident.kind == Kind.DHCP:
        return DHCP
    if incident.kind in OWN_STEPS:
        own = OWN_STEPS[incident.kind]
        return own.get(incident.item) or next(iter(own.values()))
    if incident.kind == Kind.PART and incident.item.startswith("ups-battery"):
        return UPS_BATTERY
    return STEPS[incident.kind]


def _names(rows):
    rows = list(rows)
    text = ", ".join(rows[:SOME])
    return f"{text}, còn {len(rows) - SOME} thiết bị nữa" if len(rows) > SOME else text


def _one(expression):
    rows = query(expression)
    return rows[0].value if rows else None


def _infra(incident, found):
    key = incident.device_id
    if ups := found.ups.get(key) if incident.kind == Kind.UPS else None:
        parts = ["Đang chạy bằng pin" if ups.on_battery else "Đang dùng điện lưới"]
        if ups.battery is not None:
            parts.append(f"pin {ups.battery:.0f}%")
        if ups.minutes is not None:
            parts.append(f"còn khoảng {khoang(ups.minutes * 60)}")
        if ups.load is not None:
            parts.append(f"tải {ups.load:.0f}%")
        return ", ".join(parts)
    if incident.kind == Kind.DHCP:
        for scope in found.scopes.get(key, []):
            if scope.key == incident.item:
                text = f"{scope.name} đã cấp {scope.shown}%"
                if scope.size:
                    text += f", {scope.used:.0f} trên {scope.size:.0f} địa chỉ"
                return text + (", dải tính theo cấu hình đã backup" if scope.is_guess else "")
    if directory := found.ad.get(key) if incident.kind == Kind.AD else None:
        if incident.item == "check":
            when = directory.checked
            return f"Lần kiểm tra cuối lúc {localtime(when):%H:%M, %d/%m}" if when else ""
        if incident.item.startswith("locked"):
            return f"{directory.locked} tài khoản đang bị khoá"
        for partner in directory.partners:
            if incident.item == f"sync:{partner.name}":
                text = f"Lỗi {partner.failures} lần liền"
                if partner.last:
                    text += f", lần cuối đạt lúc {localtime(partner.last):%H:%M, %d/%m}"
                return text
    return ""


def _seen(incident):
    """Số đo hiện tại, so với ngày thường."""
    kind, key = incident.kind, incident.device_id
    if kind in (Kind.LOST, Kind.SITE):
        return "Không trả lời ping, cũng không đọc được số liệu"
    if kind in (Kind.CPU, Kind.RAM) and key:
        chosen = f'eve:{kind}:percent{{device="{key}"}}'
        now, usual = _one(chosen), _one(f"avg_over_time({chosen}[7d])")
        if now is None:
            return ""
        text = f"{kind.upper()} {now:.0f}%"
        return f"{text}, trung bình 7 ngày qua {usual:.0f}%" if usual is not None else text
    if kind == Kind.DISK and key:
        for disk in status.fullest_disks(None, [key]):
            if disk.name == incident.item:
                text = f"{readable(disk.name)} đã dùng {disk.shown}%"
                return f"{text}. {disk.forecast.text}" if disk.forecast else text
    if kind in (Kind.UPS, Kind.DHCP, Kind.AD) and key:
        return _infra(incident, infra.read(f'device="{key}"'))
    if incident.flows:
        row = incident.flows[0]
        text = f"Cổng {row['port']} đang {WAYS[row['way']]} {bps(row['bps'])}"
        return f"{text}, thường {bps(row['usual'])}"
    if incident.parts:
        return ", ".join(incident.parts)
    return ""


def hurt(incident):
    """Thứ gì nằm sau thiết bị này."""
    device = incident.device
    if incident.behind:
        return f"{incident.behind} thiết bị phía sau không kiểm tra được"
    if device and incident.kind == Kind.UPS and device.rack_id:
        near = Device.objects.filter(rack=device.rack_id, is_active=True).exclude(pk=device.pk)
        if names := list(near.order_by("name").values_list("name", flat=True)):
            return f"Thiết bị cùng tủ rack: {_names(names)}"
    if not device or incident.kind not in (Kind.LOST, Kind.SITE):
        return ""
    guests = ServerRole.objects.filter(host=device, device__is_active=True)
    if names := list(guests.values_list("device__name", flat=True)):
        return f"Máy ảo chạy trên máy này: {_names(names)}"
    if device.kind in (Type.SWITCH, Type.FIREWALL, Type.ROUTER):
        links = Link.objects.shown().of_device(device).select_related("a", "b")
        others = dict.fromkeys(link.other(device.pk)[1].name for link in links)
        if others:
            return f"Đang nối với {_names(others)}"
    if role := ServerRole.objects.filter(device=device).exclude(role="").first():
        return role.role
    if saved := list(device.protects.values_list("device__name", flat=True)):
        return f"Nơi giữ backup của {_names(saved)}"
    return ""


def _around(incident):
    """Lỗi nằm ở một thiết bị hay cả khu."""
    if incident.flows[1:]:
        ports = dict.fromkeys(f"{row['name']} cổng {row['port']}" for row in incident.flows[1:])
        return f"Cùng tăng: {_names(ports)}"
    if incident.kind != Kind.LOST or not incident.device:
        return ""
    online = status.reachable()
    role = ServerRole.objects.filter(device=incident.device).select_related("host").first()
    if role and role.host and online.get(role.host_id) is not None:
        if online[role.host_id]:
            return f"{role.host.name} vẫn chạy, lỗi nằm ở máy ảo này"
        return f"{role.host.name} cũng mất kết nối, xử lý máy đó trước"
    rows = Monitor.objects.running().filter(device__site=incident.site_id)
    others = [key for key in rows.values_list("device_id", flat=True) if key != incident.device_id]
    fine = sum(bool(online.get(key)) for key in others)
    if not others:
        return ""
    if fine == len(others):
        return f"{fine} thiết bị khác cùng địa điểm vẫn kết nối, lỗi nằm ở thiết bị này"
    return f"{fine} trên {len(others)} thiết bị khác cùng địa điểm vẫn kết nối"


def nearby_changes(incident):
    """Cấu hình vừa đổi trước lúc xảy ra, trên thiết bị này hoặc thiết bị nối thẳng với nó."""
    if not incident.device_id:
        return []
    near = {incident.device_id}
    for a, b in Link.objects.of_device(incident.device).values_list("a_id", "b_id"):
        near |= {a, b}
    start, end = incident.started_at - NEARBY, incident.started_at
    rows = Entry.objects.filter(Q(device__in=near), ended_at__range=(start, end))
    return list(rows.select_related("device", "change").defer("rows", "search")[:3])


def facts(incident):
    """[(nhãn, nội dung)] theo thứ tự đọc. Mục không có gì để nói thì bỏ."""
    try:
        rows = [
            ("Đang thấy", _seen(incident)),
            ("Ảnh hưởng", hurt(incident)),
            ("Khoanh vùng", _around(incident)),
        ]
    except PrometheusDown:
        rows = [("Đang thấy", "Chưa đọc được số liệu lúc này"), ("Ảnh hưởng", hurt(incident))]
    return [(label, text) for label, text in rows if text]
