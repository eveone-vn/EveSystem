"""Soạn lệnh đưa cấu hình từ bản sau về bản trước, theo cách viết của từng hãng.

Chỉ dựa vào hai file cấu hình. Chỗ nào file không cho biết giá trị cũ thì ghi chú, không đoán.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from configs.devices import Platform, comparable

IOS_LIKE = (Platform.CISCO_IOS, Platform.CISCO_SB, Platform.RUIJIE)
INDENTED = (*IOS_LIKE, Platform.ARUBA_SWITCH, Platform.ARUBA_CX)
# Ghi cấu hình đang chạy thành cấu hình khởi động.
SAVE = {
    Platform.CISCO_IOS: "write memory",
    Platform.CISCO_SB: "write memory",
    Platform.RUIJIE: "write memory",
    Platform.ARUBA_SWITCH: "write memory",
    Platform.ARUBA_CX: "write memory",
}
CAN = (Platform.MIKROTIK, Platform.FORTIGATE, *INDENTED)


@dataclass
class Plan:
    """commands: từng khối lệnh theo thứ tự chạy. notes: chỗ phải tự xem lại."""

    commands: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    @property
    def text(self):
        return "\n".join(self.commands)


def build(platform, before, after):
    """Lệnh đưa thiết bị từ after về before. Hãng không viết được thì trả về None."""
    if platform not in CAN:
        return None
    if platform == Platform.MIKROTIK:
        return _mikrotik(comparable(platform, before), comparable(platform, after))
    if platform == Platform.FORTIGATE:
        return _fortigate(before, after)
    return _indented(platform, comparable(platform, before), comparable(platform, after))


# ----- MikroTik: mỗi mục một đường dẫn, mỗi dòng một lệnh add hoặc set -----

# Trong các mục này thứ tự dòng quyết định kết quả.
ORDERED = re.compile(r"/(?:ip|ipv6) firewall |/interface bridge filter|/queue simple|/routing ")
# Thuộc tính đủ để chỉ đúng một dòng, dùng để biết dòng nào chỉ bị sửa.
NAMES = ("name", "default-name", "list,address", "address,interface", "dst-address", "numbers")
# Thuộc tính biết chắc giá trị mặc định, file cấu hình không ghi ra khi để mặc định.
DEFAULTS = {"comment": '""', "disabled": "no"}


def _sections(text):
    found, path = {}, ""
    for line in text.splitlines():
        if line.startswith("/"):
            path = line
            found.setdefault(path, [])
        elif line and not line.startswith("#"):
            found.setdefault(path, []).append(line)
    return found


def _words(line):
    """Tách theo dấu cách, giữ nguyên phần trong ngoặc kép, ngoặc vuông."""
    return re.findall(r'(?:"(?:\\.|[^"\\])*"|\[[^\]]*\]|[^\s"\[\]])+', line)


def _pairs(line):
    return dict(word.split("=", 1) for word in _words(line) if "=" in word and word[0] != "[")


def _name_of(line):
    """Phần chỉ đúng một dòng. None khi dòng này không có gì riêng."""
    words, pairs = _words(line), _pairs(line)
    if len(words) > 1 and words[0] == "set" and "=" not in words[1].partition("[")[0]:
        return ("set", words[1])
    if words[0] == "set":
        return ("set", "")
    for names in NAMES:
        keys = names.split(",")
        if all(key in pairs for key in keys):
            return ("add", *((key, pairs[key]) for key in keys))
    return None


def _find(pairs):
    return "[find " + " ".join(f"{key}={value}" for key, value in pairs.items()) + "]"


def _changed_back(old, new, notes, path):
    """Lệnh set đưa một dòng bị sửa về giá trị cũ."""
    was, now = _pairs(old or ""), _pairs(new)
    back = {key: value for key, value in was.items() if now.get(key) != value}
    for key in now:
        if key in was:
            continue
        if key in DEFAULTS:
            back[key] = DEFAULTS[key]
        else:
            notes.append(f"{path}: {key} trước đó để mặc định, file cấu hình không ghi giá trị")
    return " ".join(f"{key}={value}" for key, value in back.items())


def _mikrotik(before, after):
    plan, removes, adds = Plan(), [], []
    old, new = _sections(before), _sections(after)
    for path in dict.fromkeys([*old, *new]):
        was, now = old.get(path, []), new.get(path, [])
        gone, extra = list((Counter(was) - Counter(now)).elements()), []
        extra = list((Counter(now) - Counter(was)).elements())
        if not gone and not extra:
            if was != now and ORDERED.match(path):
                plan.notes.append(f"{path}: chỉ đổi thứ tự dòng, kéo lại thứ tự trong Winbox")
            continue
        by_name = {_name_of(line): line for line in gone if _name_of(line)}
        for line in extra:
            name = _name_of(line)
            match = by_name.pop(name, None) if name else None
            if line.startswith("set") or match:
                if match:
                    gone.remove(match)
                values = _changed_back(match, line, plan.notes, path)
                where = name[1] if name[0] == "set" else _find(dict(name[1:]))
                if values:
                    adds.append(" ".join(filter(None, (path, "set", where, values))))
            elif line.startswith("add"):
                removes.append(f"{path} remove {_find(_pairs(line))}")
        for line in reversed(gone):
            command = f"{path} {line}"
            if line.startswith("add") and ORDERED.match(path):
                rest = [row for row in was[was.index(line) + 1 :] if row.startswith("add")]
                if rest:
                    command += f" place-before={_find(_pairs(rest[0]))}"
            adds.append(command)
    plan.commands = [*reversed(removes), *adds]
    return plan


# ----- Switch: dòng thụt vào thuộc về dòng cha phía trên -----


def _tree(text):
    """{dòng: {dòng con: ...}}, bỏ dòng ghi chú, dòng đóng khối."""
    top, stack = {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "!;#" or line in ("end", "exit", "exit-address-family"):
            continue
        depth = len(raw) - len(raw.lstrip())
        while stack and stack[-1][0] >= depth:
            stack.pop()
        node = (stack[-1][1] if stack else top).setdefault(line, {})
        stack.append((depth, node))
    return top


def _negate(line):
    return line.removeprefix("no ") if line.startswith("no ") else f"no {line}"


def _walk(old, new, depth, out):
    pad = " " * depth
    for line in reversed([line for line in new if line not in old]):
        opposite = _negate(line)
        # Bản cũ có sẵn dòng ngược lại, phần dưới sẽ thêm lại dòng đó.
        if opposite not in old:
            out.append(pad + opposite)
    for line, children in old.items():
        if line not in new:
            out.append(pad + line)
            _write(children, depth + 1, out)
        elif children != new[line]:
            out.append(pad + line)
            _walk(children, new[line], depth + 1, out)


def _write(children, depth, out):
    for line, below in children.items():
        out.append(" " * depth + line)
        _write(below, depth + 1, out)


def _indented(platform, before, after):
    plan, lines = Plan(), []
    _walk(_tree(before), _tree(after), 0, lines)
    if not lines:
        return plan
    # Hết khối con thì phải thoát ra trước khi gõ lệnh ở cấp trên.
    out, last = [], 0
    for line in lines:
        depth = len(line) - len(line.lstrip())
        out += [" " * (level - 1) + "exit" for level in range(last, depth, -1)]
        out.append(line)
        last = depth
    if any("access-list" in line for line in lines):
        plan.notes.append("Có danh sách truy cập (ACL), thứ tự dòng có thể khác cũ, xem lại")
    plan.commands = ["\n".join(["configure terminal", *out, "end"]), SAVE[platform]]
    return plan


# ----- FortiGate: config, edit, set, next, end -----


def _forti_tree(text):
    top = {}
    stack = [top]
    for raw in text.splitlines():
        line = raw.strip()
        word, _, rest = line.partition(" ")
        if word in ("config", "edit"):
            stack.append(stack[-1].setdefault((word, rest), {}))
        elif word in ("end", "next") and len(stack) > 1:
            stack.pop()
        elif word == "set":
            key, _, value = rest.partition(" ")
            stack[-1][("set", key)] = value
    return top


def _forti_write(node, depth, out):
    pad = "    " * depth
    for (kind, name), value in node.items():
        if kind == "set":
            out.append(f"{pad}set {name} {value}")
            continue
        out.append(f"{pad}{kind} {name}")
        _forti_write(value, depth + 1, out)
        out.append(pad + ("end" if kind == "config" else "next"))


ENC = re.compile(r"\bENC \S+")


def _is_same(old, new):
    if isinstance(old, dict) and isinstance(new, dict):
        return old.keys() == new.keys() and all(_is_same(old[key], new[key]) for key in old)
    # FortiGate mã hoá lại mỗi lần hiện, không so được hai chuỗi ENC.
    return ENC.sub("ENC", str(old)) == ENC.sub("ENC", str(new))


def _forti_walk(old, new, depth, out):
    pad = "    " * depth
    for kind, name in new:
        if (kind, name) in old:
            continue
        if kind == "edit":
            out.append(f"{pad}delete {name}")
        elif kind == "set":
            out.append(f"{pad}unset {name}")
        elif rows := [key for key in new[kind, name] if key[0] == "edit"]:
            out.append(f"{pad}config {name}")
            out += [f"{pad}    delete {row[1]}" for row in rows]
            out.append(f"{pad}end")
        else:
            out.append(f"{pad}config {name}")
            out += [f"{pad}    unset {key[1]}" for key in new[kind, name] if key[0] == "set"]
            out.append(f"{pad}end")
    for key, value in old.items():
        if key in new and _is_same(value, new[key]):
            continue
        if key[0] == "set":
            out.append(f"{pad}set {key[1]} {value}")
            continue
        out.append(f"{pad}{key[0]} {key[1]}")
        if key in new:
            _forti_walk(value, new[key], depth + 1, out)
        else:
            _forti_write(value, depth + 1, out)
        out.append(pad + ("end" if key[0] == "config" else "next"))


def _forti_order(node):
    return [name for kind, name in node if kind == "edit"]


def _fortigate(before, after):
    plan, old, new = Plan(), _forti_tree(before), _forti_tree(after)
    for key in dict.fromkeys([*new, *old]):
        lines = []
        _forti_walk(
            {key: old[key]} if key in old else {}, {key: new[key]} if key in new else {}, 0, lines
        )
        if lines:
            plan.commands.append("\n".join(lines))
        if key == ("config", "firewall policy") and key in old and key in new:
            was, now = _forti_order(old[key]), _forti_order(new[key])
            left = [name for name in now if name in was]
            if [name for name in was if name in now] != left or set(was) - set(now):
                plan.notes.append(
                    "Policy thêm lại nằm cuối danh sách, dùng move để đưa về đúng thứ tự cũ"
                )
    # Mục tạo sau thường dùng mục tạo trước, bỏ theo thứ tự ngược lại.
    plan.commands.reverse()
    return plan
