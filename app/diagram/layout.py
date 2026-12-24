"""Xếp chỗ ban đầu cho các ô, khi người dùng chưa tự kéo. Cùng dữ liệu thì luôn ra cùng một hình."""

from collections import deque

from .models import Spot

GAP_X = 32
GAP_Y = 84


def tree(nodes, edges, roots):
    """Vẽ như cây: thiết bị cửa ngõ ở trên, thứ gì cắm vào nó thì nằm dưới.

    Ô không nối với ai xếp thành hàng ở cuối. nodes: danh sách dict có id, w, h.
    """
    size = {node["id"]: (node["w"], node["h"]) for node in nodes}
    near = {key: [] for key in size}
    for edge in edges:
        if edge["a"] in near and edge["b"] in near:
            near[edge["a"]].append(edge["b"])
            near[edge["b"]].append(edge["a"])
    children, seen, tops = {}, set(), []
    # Sau các gốc đã biết, mỗi cụm rời lấy ô có nhiều đường nối nhất làm gốc.
    busy = sorted((key for key in near if near[key]), key=lambda key: -len(near[key]))
    order = []
    for root in [*(key for key in roots if key in size), *busy]:
        if root in seen:
            continue
        tops.append(root)
        seen.add(root)
        queue = deque([root])
        while queue:
            key = queue.popleft()
            order.append(key)
            children[key] = [k for k in dict.fromkeys(near[key]) if k not in seen]
            seen.update(children[key])
            queue.extend(children[key])
    spots = {}
    width = _widths(order, children, size)
    left = 0
    bottom = 0
    for top in tops:
        bottom = max(bottom, _place(top, left, children, size, width, spots))
        left += width[top] + 2 * GAP_X
    loose = [key for key in size if key not in seen]
    if loose:
        _block(loose, 0, bottom + GAP_Y if spots else 0, max(left, 6 * 232), size, spots)
    return spots


def _columns(count):
    """Nhiều ô lá thì xếp nhiều hàng cho sơ đồ khỏi quá rộng."""
    if count <= 6:
        return count
    return max(6, round((2.4 * count) ** 0.5))


def _leaves(key, children):
    leaves = [child for child in children[key] if not children[child]]
    return leaves, [child for child in children[key] if children[child]]


def _block_width(leaves, size):
    if not leaves:
        return 0
    widest = max(size[key][0] for key in leaves)
    return _columns(len(leaves)) * (widest + GAP_X) - GAP_X


def _widths(order, children, size):
    width = {}
    # Đi từ dưới lên, không gọi đệ quy nên chuỗi thiết bị dài cũng không sao.
    for key in reversed(order):
        leaves, branches = _leaves(key, children)
        parts = [width[child] for child in branches]
        if leaves:
            parts.append(_block_width(leaves, size))
        width[key] = max(size[key][0], sum(parts) + GAP_X * max(len(parts) - 1, 0))
    return width


def _block(keys, left, top, room, size, spots):
    wide = max(size[key][0] for key in keys) + GAP_X
    high = max(size[key][1] for key in keys)
    columns = max(1, int((room + GAP_X) // wide))
    for index, key in enumerate(keys):
        row, column = divmod(index, columns)
        spots[key] = (
            round(left + column * wide + size[key][0] / 2),
            round(top + row * (high + GAP_X) + high / 2),
        )
    rows = -(-len(keys) // columns)
    return top + rows * (high + GAP_X) - GAP_X


def _place(top, left, children, size, width, spots):
    bottom = 0
    todo = [(top, left, 0)]
    while todo:
        key, left, y = todo.pop()
        w, h = size[key]
        spots[key] = (round(left + width[key] / 2), round(y + h / 2))
        bottom = max(bottom, y + h)
        leaves, branches = _leaves(key, children)
        used = [width[child] for child in branches]
        if leaves:
            used.append(_block_width(leaves, size))
        if not used:
            continue
        # Con ít hơn bề rộng của ô cha thì dồn vào giữa.
        left += (width[key] - sum(used) - GAP_X * (len(used) - 1)) / 2
        below = y + h + GAP_Y
        for child in branches:
            todo.append((child, left, below))
            left += width[child] + GAP_X
        if leaves:
            bottom = max(bottom, _block(leaves, left, below, used[-1], size, spots))
    return bottom


def apply(diagram, nodes, edges, roots=()):
    """Chỗ người dùng đã kéo được ưu tiên, ô mới thêm thì lấy chỗ tự xếp."""
    kept = {spot.node: (spot.x, spot.y) for spot in Spot.objects.filter(diagram=diagram)}
    spots = {} if all(node["id"] in kept for node in nodes) else tree(nodes, edges, roots)
    for node in nodes:
        node["x"], node["y"] = kept.get(node["id"]) or spots[node["id"]]
    taken = [node for node in nodes if node["id"] in kept]
    if taken and len(taken) < len(nodes):
        # Ô mới xếp thành hàng dưới cùng để không đè lên bố cục đã sửa.
        bottom = max(node["y"] + node["h"] / 2 for node in taken)
        left = min(node["x"] - node["w"] / 2 for node in taken)
        size = {node["id"]: (node["w"], node["h"]) for node in nodes}
        fresh = {}
        new = [node["id"] for node in nodes if node["id"] not in kept]
        _block(new, left, bottom + GAP_Y, 1200, size, fresh)
        for node in nodes:
            if node["id"] in fresh:
                node["x"], node["y"] = fresh[node["id"]]
    return bool(taken)
