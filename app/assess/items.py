"""Hạng mục đề xuất, sinh ra từ tiêu chí chưa đạt.

Không ghi model, không ghi giá. Mọi con số đều kèm cách tính để người đọc kiểm tra lại.
"""

import math
from dataclasses import dataclass, field

from diagram.checks import names

from .criteria import BAD, FIVE, UNKNOWN, bare_racks, day, missing_zones, num
from .facts import Kind, up
from .models import Choice

REPLACE, ADD, DO = "thay", "them", "lam"
ACTS = {REPLACE: ("Thay thế", "warning"), ADD: ("Bổ sung", "ok"), DO: ("Cấu hình", "primary")}
STAGES = {
    1: ("30 ngày đầu", "Thiết bị hết hỗ trợ, backup, điện, cấu hình không tốn tiền mua.", 30),
    2: ("Trong 3 tháng", "Dự phòng cho mạng, dung lượng, bản sao ở nơi khác.", 90),
    3: ("Trong 12 tháng", "Dự phòng cho máy chủ, các mục nâng cao.", 365),
}
# Chưa rõ nhưng việc phải làm đã rõ: làm xong thì có luôn bằng chứng.
CLEAR = ("chieu", "thu", "khoa")
SAVING, BALANCED, FULL = Choice.Tier.values
NO_NUMBER = "Phiếu nhu cầu chưa có số này, điền thêm để tính."


@dataclass
class Item:
    key: str
    act: str
    icon: str
    title: str
    tier: int
    stage: int
    solves: list
    why: str
    specs: list
    math: str
    risk: str
    count: int = 1
    # Hạng mục phải có trước.
    needs: str = ""
    # Thiết bị đang có bị đụng tới. Có thì việc phải đi qua phiếu thay đổi.
    devices: list = field(default_factory=list)
    # Thứ này hiện thành một ô mới trên sơ đồ, nối vào các thiết bị ở joins.
    joins: list = field(default_factory=list)
    joins_items: tuple = ()
    unit: str = "máy"

    def __post_init__(self):
        self.specs = [spec for spec in self.specs if spec]

    @property
    def act_name(self):
        return ACTS[self.act][0]

    @property
    def level(self):
        return ACTS[self.act][1]

    @property
    def is_bought(self):
        return self.act != DO

    @property
    def stage_name(self):
        return STAGES[self.stage][0]


def speed(mbps):
    return f"{num(mbps / 1000)} Gbps" if mbps >= 1000 else f"{num(mbps)} Mbps"


def _next_name(device, facts):
    """SW-CORE thành SW-CORE-02. Đã có tên đó thì số tiếp theo."""
    taken = {row.name.lower() for row in facts.devices}
    for number in range(2, 100):
        name = f"{device}-{number:02d}"
        if name.lower() not in taken:
            return name
    return f"{device}-mới"


class Builder:
    def __init__(self, facts, results):
        self.facts, self.need = facts, facts.need
        self.found = {row.key: row.found for row in results}
        self.open = {row.key for row in results if row.state == BAD}
        self.open |= {row.key for row in results if row.state == UNKNOWN and row.key in CLEAR}
        self.items = []
        self.replaced = {}

    def add(self, *arguments, **more):
        item = Item(*arguments, **more)
        self.items.append(item)
        return item

    def of(self, key):
        return self.found[key].devices if key in self.open else []

    def build(self):
        steps = (
            self.replace_old,
            self.replace_busy,
            self.broken_disks,
            self.firmware,
            self.internet,
            self.spare_edge,
            self.spare_core,
            self.uplinks,
            self.loops,
            self.ports,
            self.wifi,
            self.zones,
            self.policies,
            self.database,
            self.warranty,
            self.host,
            self.storage,
            self.controller,
            self.backup,
            self.far_copy,
            self.locked_copy,
            self.restore,
            self.ups,
            self.heat,
            self.safe_admin,
            self.config_copy,
            self.logs,
            self.port_login,
        )
        for step in steps:
            step()
        self.items.sort(key=lambda item: (item.stage, item.tier, item.act == DO))
        return self.items

    # ---- Vòng đời

    def _specs(self, device):
        """(thông số tối thiểu, cách tính, rủi ro khi làm) của máy thay cho thiết bị này."""
        need, facts = self.need, self.facts
        if device.kind in (Kind.FIREWALL, Kind.ROUTER):
            flow, how = firewall_flow(facts)
            return (
                [
                    f"Threat Protection từ {flow} trở lên"
                    if flow
                    else "Threat Protection: chưa tính được",
                    "Chạy đôi (HA) được, đủ cổng cho số đường Internet đang có",
                    "Hãng còn hỗ trợ ít nhất 5 năm, kèm bản quyền IPS",
                ],
                how,
                "Mất Internet, VPN khoảng 15 tới 30 phút khi chuyển. Giữ máy cũ nguyên cấu hình "
                "để cắm lại nếu lỗi.",
            )
        if device.kind == Kind.SWITCH:
            watts = up(
                need.cameras * facts.factor("poe-camera") + need.aps * facts.factor("poe-ap")
            )
            count = facts.sockets.get(device.pk)
            specs = [
                f"Từ {count} cổng 1 Gbps" if count else "Số cổng bằng máy đang dùng trở lên",
                "2 uplink 10 Gbps, quản trị bằng SNMPv3, SSH",
            ]
            how = "Lấy theo số cổng EveSystem đọc được." if count else "Chưa đọc được số cổng."
            if watts:
                specs.append(f"PoE tới {num(watts)} W nếu cấp hết cho camera, AP")
                how += (
                    f" Camera {need.cameras} × {num(facts.factor('poe-camera'))} W + AP "
                    f"{need.aps} × {num(facts.factor('poe-ap'))} W = {num(watts)} W."
                )
            return (
                specs,
                how,
                "Máy cắm vào switch này mất mạng khoảng 20 phút khi chuyển dây. Backup cấu hình "
                "trước, nạp sẵn cấu hình vào máy mới.",
            )
        if device.kind == Kind.WIFI:
            return (
                ["Wi-Fi 6 trở lên, dùng chung bộ điều khiển đang có", "PoE khớp với switch"],
                "Thay một đổi một.",
                "Khu vực đó mất Wi-Fi khoảng 10 phút.",
            )
        if device.kind == Kind.SERVER:
            specs, how = server_specs(facts)
            return specs, how, "Chuyển máy ảo ngoài giờ, giữ máy cũ 7 ngày rồi mới ngừng."
        specs, how = storage_specs(facts)
        return specs, how, "Chép dữ liệu ngoài giờ. Bản cũ giữ 7 ngày rồi mới xoá."

    def _replace(self, device, solves, tier, stage, why):
        specs, how, risk = self._specs(device)
        self.replaced[device.pk] = self.add(
            f"thay-{device.pk}",
            REPLACE,
            device.icon,
            title=f"Thay {device}",
            tier=tier,
            stage=stage,
            solves=solves,
            why=why,
            specs=specs,
            math=how,
            risk=risk,
            devices=[device],
        )

    def replace_old(self):
        for device in self.of("eos"):
            solves = ["eos", *(key for key in ("fwm", "swcu", "bh") if device in self.of(key))]
            row = self.facts.life.get(device.pk)
            why = "Hết hỗ trợ thì không còn bản vá, lỗ hổng mới sẽ mở mãi."
            if row:
                why = f"Hãng ngừng hỗ trợ ngày {day(row.ends_on)}. {why}"
            self._replace(device, solves, SAVING, 1, why)

    def replace_busy(self):
        for device in self.of("swcu"):
            if device.pk not in self.replaced:
                percent = self.facts.busy.get(device.pk, 0)
                why = f"CPU lên tới {percent:.0f}% kéo dài 30 ngày, thêm máy dùng là nghẽn."
                solves = ["swcu", *(["bh"] if device in self.of("bh") else [])]
                self._replace(device, solves, BALANCED, 2, why)

    def broken_disks(self):
        if "raid" not in self.open:
            return
        devices = self.of("raid")
        self.add(
            "o-cung",
            REPLACE,
            "storage",
            title="Thay ổ cứng đang lỗi",
            tier=SAVING,
            stage=1,
            solves=["raid"],
            why="Hỏng thêm một ổ nữa là có thể mất cả RAID.",
            specs=[
                "Cùng loại, cùng dung lượng trở lên với ổ đang lỗi",
                "Đúng danh sách ổ hãng hỗ trợ",
            ],
            math=self.found["raid"].text,
            risk="Backup xong mới rút ổ. Chờ RAID dựng lại xong rồi mới thay ổ kế tiếp.",
            count=max(1, len(devices)),
            devices=devices,
            unit="ổ",
        )

    def firmware(self):
        if "fwm" not in self.open:
            return
        devices = [device for device in self.of("fwm") if device.pk not in self.replaced]
        if devices or not self.of("fwm"):
            self.add(
                "firmware",
                DO,
                "security",
                title="Nâng firmware lên nhánh còn bản vá",
                tier=SAVING,
                stage=1,
                solves=["fwm"],
                why="Nhánh cũ không còn được vá lỗ hổng.",
                specs=[names(devices) or "Các thiết bị đã nêu ở phần bằng chứng"],
                math="Lấy từ trang Bản vá.",
                risk="Thiết bị khởi động lại vài phút. Backup trước, đọc đường nâng cấp của hãng.",
                devices=devices,
            )

    def warranty(self):
        if "bh" not in self.open:
            return
        devices = [device for device in self.of("bh") if device.pk not in self.replaced]
        if devices:
            self.add(
                "bao-hanh",
                ADD,
                "expiry",
                title="Mua gia hạn bảo hành, hỗ trợ của hãng",
                tier=BALANCED,
                stage=2,
                solves=["bh"],
                why="Hết bảo hành thì hỏng phải tự mua máy khác, chờ hàng nhiều ngày.",
                specs=[names(devices)],
                math="Mỗi thiết bị một gói.",
                risk="Không gián đoạn.",
                count=len(devices),
                unit="gói",
            )

    # ---- Mạng

    def internet(self):
        if "net2" not in self.open:
            return
        now = self.need.internet
        self.add(
            "internet-2",
            ADD,
            "cloud",
            title="Thêm đường Internet thứ hai",
            tier=BALANCED,
            stage=2,
            solves=["net2"],
            why=f"Đường đang dùng đứt thì cả {self.facts.site} mất Internet, mất VPN.",
            specs=[
                "Nhà cung cấp khác với đường đang dùng",
                "Cáp vào toà nhà theo tuyến khác nếu được",
                f"Từ {speed(now)}" if now else "Tốc độ bằng đường đang dùng",
            ],
            math=f"Bằng tổng tốc độ đang dùng ({speed(now)}) để chạy một mình vẫn đủ."
            if now
            else NO_NUMBER,
            risk="Không gián đoạn. Đặt tự chuyển đường trên tường lửa rồi rút thử từng đường.",
            joins=[self.facts.edge] if self.facts.edge else [],
            unit="đường",
        )

    def spare_edge(self):
        if "fwha" not in self.open:
            return
        edge, spare = self.facts.edge, self.facts.spare_edge
        if spare or any(row.labels["part"] == "ha" for row in self.facts.hardware):
            self.add(
                "ha",
                DO,
                "firewall",
                title=f"Nối, bật chạy đôi (HA) cho {edge}",
                tier=SAVING,
                stage=1,
                solves=["fwha"],
                why="Đã có hai máy nhưng máy thứ hai chưa nhận việc thay được.",
                specs=["Hai máy cùng model, cùng firmware", "Đầu dây hai máy giống nhau"],
                math="Không cần mua thêm.",
                risk="Có thể mất mạng vài phút khi hai máy đồng bộ lần đầu.",
                devices=[row for row in (edge, spare) if row],
            )
            return
        is_cold = self.need.is_cold
        name = str(edge) if edge else "tường lửa"
        flow, how = firewall_flow(self.facts)
        item = self.replaced.get(edge.pk) if edge else None
        self.add(
            "tuong-lua-2",
            ADD,
            "firewall",
            title="Thêm tường lửa dự phòng nguội"
            if is_cold
            else "Thêm tường lửa thứ hai, chạy đôi",
            tier=BALANCED,
            stage=1,
            solves=["fwha"],
            why="Chịu ngừng được một ngày thì cất sẵn một máy đã nạp cấu hình là đủ."
            if is_cold
            else "Một máy hỏng thì máy kia nhận việc ngay, VPN không phải cấu hình lại.",
            specs=[
                f"Cùng model, cùng firmware với {f'máy thay {name}' if item else name}",
                f"Threat Protection từ {flow} trở lên" if flow else "",
                "Nạp sẵn cấu hình mới nhất" if is_cold else "Hỏi hãng về bản quyền máy thứ hai",
            ],
            math=f"Thời gian chịu ngừng đã chọn: {self.need.get_pause_display().lower()}. {how}",
            risk=f"Lắp cùng lúc với máy thay {name} để chỉ dừng mạng một lần."
            if item
            else "Mất mạng vài phút khi hai máy đồng bộ lần đầu, làm ngoài giờ."
            if not is_cold
            else "Không gián đoạn.",
            joins=[row for row in (edge, self.facts.core) if row] if not is_cold else [],
        )

    def spare_core(self):
        if "core" not in self.open:
            return
        devices = self.of("core")
        core = self.facts.core if self.facts.core in devices or not devices else devices[0]
        lost = next((rows for device, rows, _ in self.facts.weak if device == core), [])
        near = [self.facts.by_pk[pk] for pk in self.facts.wires.get(core.pk, {})] if core else []
        self.add(
            "core-2",
            ADD,
            "switch",
            title=f"Thêm {_next_name(core, self.facts)}" if core else "Thêm switch core thứ hai",
            tier=BALANCED,
            stage=2,
            solves=["core"],
            why=f"{len(lost)} thiết bị đang đi qua một mình {core}. Hai máy ghép lại thì hỏng một "
            "máy mạng vẫn chạy.",
            specs=[
                f"Cùng model, ghép stack hoặc MLAG được với {core}",
                "Số cổng bằng máy đang dùng trở lên",
            ],
            math=f"Nếu {core} không ghép được thì phải mua cả đôi. Hỏi hãng theo đúng model trước "
            "khi đặt hàng.",
            risk=f"Ghép stack phải khởi động lại {core}. Làm ngoài giờ, backup cấu hình trước.",
            devices=[core] if core else [],
            joins=[core, *near] if core else [],
        )

    def uplinks(self):
        if "day2" not in self.open:
            return
        devices = self.of("day2")
        self.add(
            "uplink",
            DO,
            "topology",
            title="Đấu thêm dây uplink cho switch tầng",
            tier=SAVING,
            stage=1,
            solves=["day2"],
            why="Đứt một dây thì cả tầng mất mạng. Hai dây gộp LACP vừa dự phòng vừa tăng tốc.",
            specs=[names(devices), "2 dây mỗi switch, đi khác đường nếu được"],
            math=f"{len(devices)} switch, mỗi máy thêm một dây.",
            risk="Cấu hình LACP trước, cắm dây sau để không tạo vòng lặp.",
            devices=devices,
        )

    def loops(self):
        if "stp" not in self.open:
            return
        devices = self.of("stp") or self.facts.of(Kind.SWITCH)
        self.add(
            "stp",
            DO,
            "switch",
            title="Bật STP, chống vòng lặp",
            tier=SAVING,
            stage=1,
            solves=["stp"],
            why="Cắm nhầm một sợi dây thành vòng là cả mạng đứng.",
            specs=[names(devices), "RSTP trên mọi switch, BPDU Guard ở cổng người dùng"],
            math="Lấy từ bản cấu hình đã lưu.",
            risk="Mạng có thể ngắt vài chục giây khi bật. Đặt core làm root trước, làm ngoài giờ.",
            devices=devices,
        )

    def ports(self):
        if "cong" not in self.open:
            return
        facts, need = self.facts, self.need
        switches = facts.access or facts.of(Kind.SWITCH)
        have = sum(facts.sockets.get(device.pk, 0) for device in switches)
        count = max(1, math.ceil((facts.ports_needed - have) / 48))
        self.add(
            "switch-them",
            ADD,
            "switch",
            title="Thêm switch tầng",
            tier=BALANCED,
            stage=2,
            solves=["cong"],
            why="Hết cổng thì phải cắm thêm switch nhỏ, rất khó quản lý, dễ tạo vòng lặp.",
            specs=[
                "48 cổng 1 Gbps có PoE, 2 uplink 10 Gbps",
                "Quản trị được bằng SNMPv3, SSH",
            ],
            math=f"({need.wired} máy + {need.cameras} camera + {need.aps} AP) × "
            f"{num(need.times, 2)} = {num(facts.ports_needed)} cổng, đang có {num(have)}. Thiếu "
            f"{num(facts.ports_needed - have)} cổng ÷ 48 = {count} máy.",
            risk="Không gián đoạn.",
            count=count,
            joins=[facts.core] if facts.core else [facts.edge] if facts.edge else [],
            joins_items=("core-2",),
        )

    def wifi(self):
        if "ap" not in self.open:
            return
        facts, need = self.facts, self.need
        self.add(
            "ap-them",
            ADD,
            "wifi",
            title="Thêm AP Wi-Fi",
            tier=BALANCED,
            stage=2,
            solves=["ap"],
            why="Quá nhiều máy trên một AP thì mạng chậm, họp trực tuyến giật.",
            specs=[
                "Wi-Fi 6 trở lên, dùng chung bộ điều khiển đang có",
                "Khảo sát sóng tại chỗ trước khi chốt vị trí",
            ],
            math=f"{need.people} người × {num(facts.factor('moi-nguoi'))} thiết bị × "
            f"{num(need.times, 2)} ÷ {num(facts.factor('moi-ap'))} = {facts.aps_needed} AP, đang "
            f"có {need.aps}.",
            risk="Không gián đoạn.",
            count=max(1, facts.aps_needed - need.aps),
            joins=[facts.access[0] if facts.access else facts.core] if facts.core else [],
            unit="bộ",
        )

    # ---- Phân vùng, quản trị

    def zones(self):
        solves = [key for key in ("vung5", "vlan", "tach", "mgmt") if key in self.open]
        if not solves:
            return
        missing = missing_zones(self.facts) if "vung5" in solves else []
        parts = [f"Thêm vùng: {', '.join(FIVE[trust] for trust in missing)}"] if missing else []
        parts += ["Camera, máy in sang VLAN riêng"] if "tach" in solves else []
        parts += (
            ["IP quản trị sang VLAN riêng, chỉ máy của IT được vào"] if "mgmt" in solves else []
        )
        devices = [row for row in (self.facts.edge, self.facts.core) if row]
        self.add(
            "phan-vung",
            DO,
            "zone",
            title="Chia lại VLAN, vùng mạng",
            tier=SAVING,
            stage=1,
            solves=solves,
            why="Máy in, camera, máy của khách bị chiếm quyền cũng không đi tiếp được vào máy chủ.",
            specs=[*parts, "Làm từng vùng, bắt đầu từ Wi-Fi khách"],
            math="Không tốn tiền mua, dùng switch cùng tường lửa đang có.",
            risk="Đổi VLAN sai cổng uplink thì mất mạng cả tầng. Backup trước, làm ngoài giờ.",
            devices=devices,
        )

    def policies(self):
        if "chieu" not in self.open:
            return
        self.add(
            "policy",
            DO,
            "firewall",
            title="Khai quy định, siết policy giữa các vùng",
            tier=SAVING,
            stage=1,
            solves=["chieu"],
            why="Có quy định thì EveSystem mới chỉ ra được policy nào đang mở thừa.",
            specs=["Mặc định chặn, chỉ mở dịch vụ đã khai", "Ghi lý do cho từng policy giữ lại"],
            math=self.found["chieu"].text,
            risk="Bật ghi nhật ký 7 ngày trước khi chặn để không chặn nhầm ERP.",
            devices=[self.facts.edge] if self.facts.edge else [],
            needs="phan-vung" if len(self.facts.zones) < 2 and "vung5" in self.open else "",
        )

    def database(self):
        if "csdl" not in self.open:
            return
        devices = self.of("csdl")
        self.add(
            "vung-csdl",
            DO,
            "zone",
            title="Tách vùng riêng cho cơ sở dữ liệu",
            tier=FULL,
            stage=3,
            solves=["csdl"],
            why="Cấp độ 3 yêu cầu vùng máy chủ cơ sở dữ liệu riêng.",
            specs=[
                f"VLAN riêng cho {names(devices) or 'máy cơ sở dữ liệu'}, chỉ máy ứng dụng được vào"
            ],
            math="Chỉ có khi chọn mục tiêu cấp độ 3.",
            risk="Phần mềm dùng cơ sở dữ liệu này ngừng khoảng 10 phút khi đổi IP.",
            devices=devices,
        )

    def safe_admin(self):
        if "snmp" not in self.open:
            return
        devices = self.of("snmp")
        self.add(
            "quan-tri",
            DO,
            "settings",
            title="Chuyển SNMPv3, tắt HTTP, Telnet",
            tier=SAVING,
            stage=1,
            solves=["snmp"],
            why="SNMP v2c, HTTP, Telnet gửi mật khẩu dạng chữ rõ.",
            specs=[names(devices) or "Các thiết bị mạng"],
            math=self.found["snmp"].text,
            risk="Thử vào được bằng SSH, HTTPS trước rồi mới tắt đường cũ.",
            devices=devices,
        )

    def config_copy(self):
        if "cfg" not in self.open:
            return
        devices = self.of("cfg")
        self.add(
            "backup-cau-hinh",
            DO,
            "backupnet",
            title="Bật tự sao lưu cấu hình thiết bị",
            tier=SAVING,
            stage=1,
            solves=["cfg"],
            why="Thiết bị hỏng mà không có cấu hình thì phải dựng lại từ đầu.",
            specs=[
                names(devices) or "Các thiết bị mạng",
                "Khai tài khoản Đọc cấu hình trong EveSystem",
            ],
            math=self.found["cfg"].text,
            risk="Không gián đoạn, EveSystem chỉ đọc.",
        )

    def logs(self):
        if "log" not in self.open:
            return
        self.add(
            "nhat-ky",
            DO,
            "syslog",
            title="Gửi nhật ký thiết bị về EveSystem",
            tier=SAVING,
            stage=1,
            solves=["log"],
            why="Nhật ký chỉ nằm trong thiết bị thì khởi động lại là mất dấu vết.",
            specs=[
                names(self.of("log")) or "Các thiết bị mạng",
                "Syslog cổng 514, đồng bộ giờ NTP",
            ],
            math=self.found["log"].text,
            risk="Không gián đoạn.",
        )

    def port_login(self):
        if "dot1x" not in self.open:
            return
        devices = self.of("dot1x") or self.facts.of(Kind.SWITCH)
        self.add(
            "802-1x",
            DO,
            "vault",
            title="Bật xác thực cổng 802.1X",
            tier=FULL,
            stage=3,
            solves=["dot1x"],
            why="Máy lạ cắm dây vào ổ mạng phòng họp thì không vào được.",
            specs=["NPS trên Windows Server hoặc máy chủ RADIUS khác", "Chứng chỉ cho máy công ty"],
            math="Thử ở một phòng trước, máy in dùng xác thực theo MAC.",
            risk="Cấu hình sai thì máy người dùng mất mạng. Bật dần từng tầng.",
            devices=devices,
        )

    # ---- Máy chủ, backup

    def host(self):
        if "n1" not in self.open:
            return
        hosts = [host.device for host in self.facts.hosts]
        specs, how = server_specs(self.facts)
        title = "Thêm máy chủ ảo hoá"
        if len(hosts) == 1:
            title = f"Thêm {_next_name(hosts[0], self.facts)}"
        self.add(
            "may-chu-them",
            ADD,
            "server",
            title=title,
            tier=BALANCED,
            stage=3,
            solves=["n1"],
            why=f"{self.found['n1'].text} Thêm máy thì có chỗ chuyển sang.",
            specs=specs,
            math=how,
            risk="Tự chuyển máy ảo khi hỏng cần vCenter cùng bản quyền phù hợp. Kiểm tra bản quyền "
            "trước khi mua.",
            joins=[row for row in (self.facts.core or self.facts.edge,) if row],
            joins_items=("core-2", "luu-tru"),
        )

    def storage(self):
        if "dl" not in self.open:
            return
        specs, how = storage_specs(self.facts)
        devices = self.of("dl")
        self.add(
            "luu-tru",
            ADD,
            "storage",
            title="Thêm dung lượng lưu trữ",
            tier=BALANCED,
            stage=2,
            solves=["dl"],
            why=f"{self.found['dl'].text} Ổ đầy thì máy ảo, cơ sở dữ liệu dừng.",
            specs=specs,
            math=how,
            risk="Chuyển dữ liệu ngoài giờ. Bản cũ giữ 7 ngày rồi mới xoá.",
            unit="bộ",
            joins=[device for device in devices if device.kind in (Kind.SERVER, Kind.STORAGE)]
            or [host.device for host in self.facts.hosts],
        )

    def controller(self):
        if "dc" not in self.open:
            return
        is_one_host = "n1" in self.open
        self.add(
            "dc-2",
            DO,
            "vm",
            title="Dựng Domain Controller thứ hai",
            tier=FULL,
            stage=3,
            solves=["dc"],
            why="Domain Controller duy nhất hỏng thì không ai đăng nhập được máy trong domain.",
            specs=[
                "Máy ảo Windows Server cùng bản, chạy trên máy chủ khác",
                "Thêm luôn DNS thứ hai",
            ],
            math="Đặt chung một máy chủ thì không có tác dụng dự phòng.",
            risk="Không gián đoạn. Cần bản quyền Windows Server.",
            needs="may-chu-them" if is_one_host else "",
        )

    def backup(self):
        solves = [key for key in ("nap",) if key in self.open]
        if not solves:
            return
        hosts = {host.device.pk for host in self.facts.hosts}
        # Backup về chính máy chủ đang chạy thì coi như chưa có nơi giữ.
        if all(store.device.pk in hosts for store in self.facts.stores):
            specs, how = nas_specs(self.facts)
            self.add(
                "nas-1",
                ADD,
                "backupsrv",
                title="Thêm NAS giữ backup",
                tier=SAVING,
                stage=1,
                solves=solves,
                why="Chưa có nơi backup thì hỏng ổ là mất dữ liệu.",
                specs=specs,
                math=how,
                risk="Lần backup đầu chạy ngoài giờ.",
                unit="bộ",
                joins=[row for row in (self.facts.core or self.facts.edge,) if row],
            )
            return
        self.add(
            "backup-du",
            DO,
            "backup",
            title="Đưa mọi máy vào backup, sửa job đang lỗi",
            tier=SAVING,
            stage=1,
            solves=solves,
            why="Máy chưa backup hoặc job lỗi thì hỏng ổ là mất dữ liệu.",
            specs=[names(self.of("nap")) or "Các job đã nêu ở phần bằng chứng"],
            math=self.found["nap"].text,
            risk="Chạy bản đầu ngoài giờ để không làm chậm máy chủ.",
        )

    def far_copy(self):
        if "b321" not in self.open:
            return
        specs, how = nas_specs(self.facts)
        lock = ["khoa"] if "khoa" in self.open else []
        boxes = [store.device for store in self.facts.stores]
        self.add(
            "nas-ngoai",
            ADD,
            "backupsrv",
            title="Thêm nơi giữ backup ở địa điểm khác",
            tier=SAVING,
            stage=2,
            solves=["b321", *lock],
            why=f"Cháy, mất trộm hoặc ransomware thì bản ở {self.facts.site} mất hết. Bản ở nơi "
            "khác có khoá là bản cứu cuối cùng.",
            specs=[*specs, "NAS ở chi nhánh hoặc kho lưu trữ đám mây đều được"],
            math=how,
            risk="Lần chép đầu nên làm tại chỗ rồi mới chuyển NAS đi, sau đó chép qua VPN ban đêm.",
            joins=boxes,
            joins_items=("nas-1",),
            unit="bộ",
            needs="nas-1" if not boxes and "nap" in self.open else "",
        )

    def locked_copy(self):
        if "khoa" not in self.open or "b321" in self.open:
            return
        self.add(
            "khoa-backup",
            DO,
            "vault",
            title="Bật bản backup không sửa, không xoá được",
            tier=SAVING,
            stage=1,
            solves=["khoa"],
            why="Ransomware chiếm được tài khoản quản trị thì xoá cả backup.",
            specs=["Immutable snapshot, WORM trên NAS hoặc một bản để rời", "Giữ ít nhất 14 ngày"],
            math="Kiểm tra model NAS có hỗ trợ không trước khi làm.",
            risk="Bản đã khoá không xoá sớm được, phải chừa đủ dung lượng.",
            devices=[store.device for store in self.facts.stores],
        )

    def restore(self):
        if "thu" in self.open:
            self.add(
                "thu-khoi-phuc",
                DO,
                "history",
                title="Thử khôi phục mỗi quý",
                tier=SAVING,
                stage=1,
                solves=["thu"],
                why="Backup chưa thử khôi phục thì chưa chắc dùng được.",
                specs=[
                    "Mỗi quý khôi phục thử một máy ảo, một thư mục",
                    "Ghi lại thời gian, kết quả",
                ],
                math="EveSystem tạo việc lặp lại mỗi quý trong mục Kế hoạch.",
                risk="Khôi phục ra máy ảo tách mạng để không trùng với máy đang chạy.",
            )

    # ---- Phòng máy

    def ups(self):
        if "ups" not in self.open:
            return
        racks = bare_racks(self.facts)
        size, how = ups_size(self.facts)
        listed = ", ".join(rack.name for rack in racks)
        if len(racks) > 1 and size:
            how += f" Có {len(racks)} tủ thì chia theo công suất từng tủ."
        self.add(
            "ups",
            ADD,
            "ups",
            title=f"Thêm UPS cho tủ {listed}" if listed else "Thêm UPS",
            tier=SAVING,
            stage=1,
            solves=["ups"],
            why="Mất điện đột ngột dễ hỏng RAID, hỏng cơ sở dữ liệu.",
            specs=[
                f"Tổng công suất từ {size} kVA, loại online" if size else "Loại online",
                "Có card mạng SNMP để EveSystem đọc pin",
            ],
            math=how,
            risk="Tắt lần lượt để chuyển nguồn, làm ngoài giờ.",
            count=max(1, len(racks)),
            joins=[rows[0] for rows in racks.values()][:1],
            unit="bộ",
        )

    def heat(self):
        if "nhiet" not in self.open:
            return
        self.add(
            "lam-mat",
            DO,
            "temp",
            title="Làm mát nơi đặt thiết bị",
            tier=SAVING,
            stage=1,
            solves=["nhiet"],
            why="Nóng lâu ngày thì ổ cứng, nguồn hỏng sớm.",
            specs=["Điều hoà chạy 24/24, có máy thay phiên", "Vệ sinh bụi, kiểm tra quạt"],
            math=self.found["nhiet"].text,
            risk="Vệ sinh thiết bị ngoài giờ.",
        )


# ---- Cách tính cỡ


def firewall_flow(facts):
    """(thông lượng cần, cách tính)."""
    now, times = facts.need.internet, facts.factor("tuong-lua")
    if not now:
        return "", f"Thông lượng = tổng Internet × {num(times)}. {NO_NUMBER}"
    wanted = up(now * times / 100) * 100
    return speed(wanted), (
        f"Tổng Internet {speed(now)} × {num(times)}, làm tròn lên {speed(wanted)}. So bằng dòng "
        "Threat Protection trong tài liệu của hãng, không so bằng Firewall Throughput."
    )


RAM_SIZES = (32, 64, 96, 128, 192, 256, 384, 512, 768, 1024, 1536, 2048)


def server_specs(facts):
    need = facts.need
    tail = ["CPU cùng đời với máy đang có", "2 nguồn, 2 cổng 10 Gbps, có iDRAC hoặc iLO"]
    if not need.ram:
        how = f"RAM = RAM máy ảo đang dùng × tăng trưởng. {NO_NUMBER}"
        return ["RAM: chưa tính được", *tail], how
    wanted = up(need.ram * need.times)
    size = next((size for size in RAM_SIZES if size >= wanted), wanted)
    how = f"Máy ảo đang dùng {num(need.ram)} GB × {num(need.times, 2)} = {num(wanted)} GB, chọn "
    return [f"RAM từ {num(size)} GB", *tail], f"{how}cỡ có bán {num(size)} GB."


def _room(facts):
    used, most = facts.storage, facts.factor("tai-o")
    if not used:
        return "", f"Dung lượng = đang dùng × tăng trưởng ÷ {num(most, 2)}. {NO_NUMBER}"
    wanted = up(used * facts.need.times / most)
    spare = round(100 * (1 - most))
    return num(wanted), (
        f"{num(used)} TB đang dùng × {num(facts.need.times, 2)} ÷ {num(most, 2)} = {num(wanted)} "
        f"TB, để luôn còn trống {spare}%."
    )


def storage_specs(facts):
    size, how = _room(facts)
    first = f"Dung lượng dùng được từ {size} TB" if size else "Dung lượng: chưa tính được"
    return [first, "RAID 6 hoặc RAID 10, có ổ dự phòng nóng", "2 nguồn"], how


def nas_specs(facts):
    size, how = _room(facts)
    first = f"Dung lượng dùng được từ {size} TB" if size else "Dung lượng: chưa tính được"
    more = " Giữ nhiều bản cũ thì cần nhiều hơn." if size else ""
    return [first, "Có snapshot khoá, không xoá được (immutable)"], how + more


UPS_SIZES = (1, 1.5, 2, 3, 6, 10, 15, 20)


def ups_size(facts):
    watts, factor, load = facts.need.watts, facts.factor("cong-suat"), facts.factor("tai-ups")
    if not watts:
        how = f"kVA = công suất W ÷ {num(factor, 2)} ÷ {num(load, 2)}. {NO_NUMBER}"
        return "", how
    wanted = watts / factor / load / 1000
    size = next((size for size in UPS_SIZES if size >= wanted), up(wanted))
    spare = round(100 * (1 - load))
    return num(size), (
        f"{num(watts)} W ÷ {num(factor, 2)} (hệ số công suất) ÷ {num(load, 2)} (chừa {spare}%) = "
        f"{num(wanted, 2)} kVA, chọn cỡ có bán {num(size)} kVA."
    )


# ---- Chọn phương án


def build(facts, results):
    return Builder(facts, results).build()


def pick(items, tier, dropped=(), added=()):
    """Mã các hạng mục được chọn. Thiếu hạng mục phải có trước thì hạng mục sau cũng bỏ."""
    keys = {item.key for item in items if (item.tier <= tier or item.key in added)}
    keys -= set(dropped)
    while True:
        lost = {item.key for item in items if item.key in keys and item.needs}
        lost = {item.key for item in items if item.key in lost and not _is_ready(item, items, keys)}
        if not lost:
            return keys
        keys -= lost


def _is_ready(item, items, keys):
    # Hạng mục đi trước không có trong danh sách nghĩa là không cần nữa.
    return item.needs in keys or all(row.key != item.needs for row in items)


def solved(items, keys):
    """Tiêu chí sẽ đạt: mọi hạng mục giải quyết tiêu chí đó đều được chọn."""
    wanted = {key for item in items for key in item.solves}
    return {key for key in wanted if all(item.key in keys for item in items if key in item.solves)}


def switch(choice, items, key):
    """Bỏ hoặc thêm một hạng mục. Trả về hạng mục phải kéo theo, nếu có."""
    by_key = {item.key: item for item in items}
    item = by_key.get(key)
    if item is None:
        return None
    now = pick(items, choice.tier, choice.dropped, choice.added)
    dropped, added = set(choice.dropped), set(choice.added)

    def put_in(row):
        dropped.discard(row.key)
        if row.tier > choice.tier:
            added.add(row.key)

    pulled = None
    if key in now:
        added.discard(key)
        if item.tier <= choice.tier:
            dropped.add(key)
    else:
        put_in(item)
        before = by_key.get(item.needs)
        if before and before.key not in now:
            put_in(before)
            pulled = before
    # Hạng mục cũ không còn thì bỏ khỏi danh sách để không phình mãi.
    choice.dropped = sorted(dropped & by_key.keys())
    choice.added = sorted(added & by_key.keys())
    return pulled
