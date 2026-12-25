"""Kiểm tra sơ đồ theo quy tắc cố định. Mỗi quy tắc trả về các điểm cần xem, không tự sửa gì."""

from collections import defaultdict, deque
from dataclasses import dataclass

from django.urls import reverse

from inventory.models import Device

from .models import port_key

NAMED = 6
# Một thiết bị hỏng kéo theo từ ngần này thiết bị trở lên mới đáng báo.
MANY = 3


@dataclass(frozen=True)
class Finding:
    title: str
    detail: str
    url: str = ""
    action: str = ""


def names(devices, shown=NAMED):
    rows = [device.name for device in devices]
    text = ", ".join(rows[:shown])
    return text if len(rows) <= shown else f"{text}, thêm {len(rows) - shown} thiết bị"


def network(net):
    found = []
    for rule in (_to_confirm, _same_port, _single_point, _unlinked, _internet, _gateway):
        found += rule(net)
    return found


def _to_confirm(net):
    return [
        Finding(
            "Đường nối cần xác nhận lại",
            f"{link}. Nhận từ gợi ý của AI, nối dây thật xong thì bấm Vẫn đúng."
            if link.source == link.Source.AI
            else f"{link}. Một trong hai thiết bị vừa đổi địa điểm hoặc vừa dùng trở lại.",
            reverse("duong-noi-sua", args=[link.pk]),
            "Xem đường nối",
        )
        for link in net.links
        if link.needs_check
    ]


def _same_port(net):
    used = defaultdict(list)
    for link in net.links:
        # Nhiều đường VPN đi chung một cổng là bình thường.
        if link.kind == link.Kind.VPN:
            continue
        for device, port in ((link.a, link.a_port), (link.b, link.b_port)):
            if port:
                used[device, port_key(port)].append((port, link))
    for line in net.lines:
        if line.port:
            used[line.device, port_key(line.port)].append((line.port, line))
    return [
        Finding(
            f"{device} cổng {min((port for port, _ in rows), key=len)} khai {len(rows)} lần",
            f"Một cổng chỉ cắm được một dây: {'; '.join(str(row) for _, row in rows)}.",
            device.get_absolute_url(),
            "Mở thiết bị",
        )
        for (device, _), rows in used.items()
        if len(rows) > 1
    ]


def _near(net):
    here = {device.pk for device in net.devices}
    near = {pk: set() for pk in here}
    for link in net.links:
        # Dây mới có trong gợi ý thì chưa cứu được mạng khi thiết bị hỏng.
        if link.source != link.Source.AI and link.a_id in here and link.b_id in here:
            near[link.a_id].add(link.b_id)
            near[link.b_id].add(link.a_id)
    return near


def _reach(near, start, without=None):
    seen, queue = {start}, deque([start])
    while queue:
        for pk in near[queue.popleft()] - seen:
            if pk != without:
                seen.add(pk)
                queue.append(pk)
    return seen


def _cuts(near, start):
    """{thiết bị: số thiết bị mất đường ra khi nó hỏng}, tìm trong một lượt đi."""
    depth, low, size, lost = {start: 0}, {start: 0}, {start: 1}, defaultdict(int)
    stack = [(start, None, iter(near[start]))]
    while stack:
        pk, parent, todo = stack[-1]
        for other in todo:
            if other == parent:
                continue
            if other in depth:
                low[pk] = min(low[pk], depth[other])
                continue
            depth[other] = low[other] = depth[pk] + 1
            size[other] = 1
            stack.append((other, pk, iter(near[other])))
            break
        else:
            stack.pop()
            if parent is not None:
                low[parent] = min(low[parent], low[pk])
                size[parent] += size[pk]
                if low[pk] >= depth[parent]:
                    lost[parent] += size[pk]
    return lost


def weak_points(net):
    """[(thiết bị, các thiết bị mất kết nối khi nó hỏng, có phải mọi thiết bị không)]."""
    if net.gateway is None:
        return []
    near = _near(net)
    joined = _reach(near, net.gateway.pk)
    by_pk = {device.pk: device for device in net.devices}
    rows = []
    for pk, count in _cuts(near, net.gateway.pk).items():
        # Cửa ngõ thì hỏng là mất Internet, ai cũng biết. Báo khi quá nửa mạng dựa vào một thiết bị.
        if pk == net.gateway.pk or count < MANY or 2 * count < len(joined) - 2:
            continue
        rest = joined - _reach(near, net.gateway.pk, without=pk) - {pk}
        lost = sorted((by_pk[key] for key in rest), key=lambda device: device.name)
        rows.append((by_pk[pk], lost, len(joined) - 2 == count))
    return rows


def _single_point(net):
    return [
        Finding(
            f"{'Mọi thiết bị' if everyone else f'{len(lost)} thiết bị'} đi qua một mình {device}",
            f"{device} hỏng thì mất kết nối: {names(lost)}.",
            device.get_absolute_url(),
            "Mở thiết bị",
        )
        for device, lost, everyone in weak_points(net)
    ]


def _unlinked(net):
    used = {pk for link in net.links for pk in (link.a_id, link.b_id)}
    used |= {line.device_id for line in net.lines}
    alone = [device for device in net.devices if device.pk not in used]
    if not alone:
        return []
    title = f"{alone[0]} chưa có đường nối" if len(alone) == 1 else ""
    return [
        Finding(
            title or f"{len(alone)} thiết bị chưa có đường nối",
            "Khai cổng đang cắm để sơ đồ đúng với thực tế."
            if title
            else f"{names(alone)}. Khai cổng đang cắm để sơ đồ đúng với thực tế.",
            f"{reverse('duong-noi-them')}?thiet-bi={alone[0].pk}",
            "Thêm đường nối",
        )
    ]


def _internet(net):
    if len(net.lines) != 1:
        return []
    return [
        Finding(
            "Chỉ có một đường Internet",
            f"{net.lines[0]} đứt thì cả {net.site} mất Internet. Cân nhắc thêm đường dự phòng.",
        )
    ]


def _gateway(net):
    if net.gateway or not net.devices:
        return []
    return [
        Finding(
            "Chưa biết thiết bị nào ra Internet",
            "Khai đường Internet hoặc chọn thiết bị cửa ngõ ở phần giám sát của thiết bị đó. "
            "Có cửa ngõ thì mới xét được thiết bị nào hỏng làm mất cả mạng.",
            f"{reverse('internet-them')}?dia-diem={net.site.pk}",
            "Thêm đường Internet",
        )
    ]


def sites(rows, pairs):
    """Địa điểm nào chưa nối với nơi khác."""
    joined = {pk for ends in pairs for pk in ends}
    alone = [site for site in rows if site.pk not in joined]
    if len(rows) < 2 or not alone:
        return []
    text = ", ".join(site.name for site in alone)
    return [
        Finding(
            "Địa điểm chưa có đường nối với nơi khác",
            f"{text}. Nếu có VPN hoặc cáp riêng thì thêm đường nối giữa hai thiết bị cửa ngõ.",
            reverse("duong-noi-them"),
            "Thêm đường nối",
        )
    ]


def servers(hosts, stores, machines):
    """Quy tắc 3-2-1: ba bản dữ liệu, hai nơi cất, một bản ở ngoài."""
    found = []
    alone = [guest for host in hosts if host.device is None for guest in host.guests]
    if alone:
        found.append(
            Finding(
                "Máy ảo chưa chọn máy chủ",
                f"{names(alone)}. Chọn máy chủ để biết máy nào hỏng thì mất dịch vụ gì.",
                reverse("may-chu-sua", args=[alone[0].pk]),
                "Chọn máy chủ",
            )
        )
    bare = [
        row
        for row in machines
        if row.job.backup_to_id is None
        # Máy chủ chỉ chạy máy ảo thì thứ cần backup là máy ảo.
        and not any(host.device == row and host.guests for host in hosts)
    ]
    if bare:
        found.append(
            Finding(
                "Chưa khai nơi backup",
                f"{names(bare)}. Chưa backup thì hỏng ổ là mất dữ liệu.",
                reverse("may-chu-sua", args=[bare[0].pk]),
                "Khai nơi backup",
            )
        )
    for store in stores:
        if not store.protects:
            continue
        add = f"{reverse('ban-sao-them')}?nas={store.device.pk}"
        if not store.copies:
            found.append(
                Finding(
                    f"{store.device} thiếu bản sao thứ ba",
                    "Quy tắc 3-2-1 cần ba bản dữ liệu, trong đó một bản ở nơi khác.",
                    add,
                    "Khai bản sao",
                )
            )
        elif not any(copy.is_offsite for copy in store.copies):
            found.append(
                Finding(
                    f"{store.device} chưa có bản sao ở nơi khác",
                    "Cháy, mất trộm hoặc ransomware lan trong mạng thì mọi bản ở đây cùng mất.",
                    add,
                    "Khai bản sao",
                )
            )
    return found


def zones(rows, policies):
    """Policy đang mở trên tường lửa khác với quy định đã khai."""
    rules = {
        (rule.source_id, rule.target_id): rule for zone in rows for rule in zone.zonerules_out.all()
    }
    found = []
    for policy in policies:
        rule = rules.get((policy.source_id, policy.target_id))
        if policy.reason or (rule and rule.is_allowed):
            continue
        way = f"{policy.source} tới {policy.target}"
        why = f"Quy định chặn chiều {way}" if rule else f"Chưa có quy định cho chiều {way}"
        opened = f"đang mở {policy.services}" if policy.services else "đang mở"
        found.append(
            Finding(
                f"Policy “{policy}” chưa khớp quy định",
                f"{why}, policy này {opened}. Sửa trên tường lửa hoặc ghi lý do giữ.",
                reverse("policy-sua", args=[policy.pk]),
                "Ghi lý do",
            )
        )
    return found


def can_have_link(queryset):
    """Thiết bị khai được đường nối: đang dùng, không phải module, máy ảo."""
    return queryset.filter(is_active=True, parent=None).exclude(kind=Device.Kind.VM)
