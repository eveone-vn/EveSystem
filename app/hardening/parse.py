"""Đọc file cấu hình thành dạng tra cứu được. Chỉ đọc chữ, không nối tới thiết bị.

Số dòng đếm từ 1, trùng với số dòng trên trang Cấu hình đã lưu.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

# FortiGate: config ... / edit ... / set ... / next / end.

QUOTE = re.compile(r'\\.|"', re.DOTALL)
WORD = re.compile(r'"((?:\\.|[^"\\])*)"|(\S+)', re.DOTALL)


@dataclass
class Node:
    kind: str = ""
    name: str = ""
    line: int = 0
    sets: dict = field(default_factory=dict)
    kids: list = field(default_factory=list)

    def get(self, name, default=""):
        """Các giá trị cách nhau một dấu cách, không có dòng set thì trả về giá trị mặc định."""
        return " ".join(self.sets[name][0]) if name in self.sets else default

    def words(self, name):
        return self.sets[name][0] if name in self.sets else ()

    def at(self, name):
        """Dòng set, không có thì dòng mở mục."""
        return self.sets[name][1] if name in self.sets else self.line

    def sections(self, name):
        for kid in self.kids:
            if kid.kind == "config" and kid.name == name:
                yield kid
            yield from kid.sections(name)


def _is_open(text):
    return sum(match[0] == '"' for match in QUOTE.finditer(text)) % 2 == 1


def _words(text):
    return tuple(quoted or plain for quoted, plain in WORD.findall(text))


class FortiConfig:
    def __init__(self, text):
        self.root, path = Node(), []
        path.append(self.root)
        lines = iter(enumerate(text.splitlines(), 1))
        for number, line in lines:
            line = line.strip()
            verb, _, rest = line.partition(" ")
            if verb in ("config", "edit"):
                node = Node(verb, " ".join(_words(rest)), number)
                path[-1].kids.append(node)
                path.append(node)
            elif verb == "set":
                # Chứng chỉ, nội dung thông báo nằm trong nháy kép, dài nhiều dòng.
                while _is_open(rest) and (more := next(lines, None)):
                    rest += "\n" + more[1]
                words = _words(rest)
                if words:
                    path[-1].sets[words[0]] = words[1:], number
            elif verb == "next" and path[-1].kind == "edit":
                path.pop()
            elif verb == "end":
                while len(path) > 1 and path.pop().kind != "config":
                    pass

    def sections(self, name):
        """Mọi mục trùng tên, kể cả nằm trong từng VDOM."""
        return list(self.root.sections(name))

    def edits(self, name):
        return [
            kid for section in self.sections(name) for kid in section.kids if kid.kind == "edit"
        ]


# MikroTik: /menu rồi tới các dòng add, set.

PART = re.compile(r'\[[^\]]*\]|[\w.!-]+=(?:"(?:\\.|[^"\\])*"|\S*)|\S+')


@dataclass
class Command:
    menu: str
    verb: str
    target: str
    props: dict
    line: int

    def get(self, name, default=""):
        return self.props.get(name, default)

    @property
    def is_on(self):
        return self.get("disabled") != "yes"


class MikrotikConfig:
    def __init__(self, text):
        self.commands, menu = [], ""
        for number, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("/"):
                # Bản xuất gọn có thể viết cả menu và lệnh trên một dòng.
                head = re.match(r"(/[a-z0-9/ -]*?)(?:\s+(?=(?:add|set)\b)|$)", line)
                if head is None:
                    continue
                menu, line = (
                    " ".join(head[1].strip("/").replace("/", " ").split()),
                    line[head.end() :],
                )
                if not line:
                    continue
            verb, _, rest = line.partition(" ")
            props, target = {}, []
            for part in PART.findall(rest):
                name, equals, value = part.partition("=")
                if equals and not part.startswith("["):
                    props[name] = value.strip('"')
                else:
                    target.append(part)
            self.commands.append(Command(menu, verb, " ".join(target), props, number))

    def find(self, menu, verb=""):
        return [c for c in self.commands if c.menu == menu and verb in ("", c.verb)]

    def setting(self, menu, name, default="", target=None):
        """(giá trị, số dòng) của lệnh set cuối cùng. Bản xuất chỉ ghi giá trị khác mặc định."""
        found = default, None
        for command in self.find(menu, "set"):
            if target in (None, command.target) and name in command.props:
                found = command.props[name], command.line
        return found


# Cisco, Aruba, Ruijie: dòng thụt vào thuộc về dòng phía trên.

BANNER = re.compile(r"banner \S+ (\^C|\S)")


@dataclass
class Line:
    text: str
    number: int
    kids: list = field(default_factory=list)

    def has(self, pattern):
        return next((kid for kid in self.kids if re.match(pattern, kid.text)), None)


class LineConfig:
    def __init__(self, text):
        self.top, close = [], ""
        for number, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            if close:
                # Câu chào có thể chứa chữ bất kỳ, không phải lệnh.
                close = "" if close in line else close
                continue
            if not line or line.startswith(("!", ";", "#")):
                continue
            if (banner := BANNER.match(line)) and banner[1] not in line[banner.end() :]:
                close = banner[1]
            if raw[0].isspace() and self.top:
                self.top[-1].kids.append(Line(line, number))
            else:
                self.top.append(Line(line, number))

    def find(self, pattern):
        """Các dòng ngoài cùng khớp từ đầu dòng."""
        return [line for line in self.top if re.match(pattern, line.text)]

    def has(self, pattern):
        return bool(self.find(pattern))


# Linux: nhiều file ghép lại, mỗi file mở đầu bằng ### đường dẫn.


class FileConfig:
    def __init__(self, text):
        self.files, lines = {}, None
        for number, line in enumerate(text.splitlines(), 1):
            if head := re.fullmatch(r"### (/\S+|EveSystem)", line):
                lines = self.files.setdefault(head[1], [])
            elif lines is not None:
                lines.append((number, line))
        facts = SettingConfig("")
        facts.read(self.files.get("EveSystem", []))
        self.facts = facts


# Windows Server, ESXi, phần tình trạng của Linux: mỗi dòng một mục "tên = giá trị".


class SettingConfig:
    def __init__(self, text):
        self.values = {}
        self.read(enumerate(text.splitlines(), 1))

    def read(self, lines):
        found = defaultdict(list)
        for number, line in lines:
            name, equals, value = f"{line} ".partition(" = ")
            if equals and not line.startswith("#"):
                found[name.strip()].append((value.strip(), number))
        self.values.update(found)

    def get(self, name, default=""):
        return self.values[name][0][0] if name in self.values else default

    def at(self, name):
        return self.values[name][0][1] if name in self.values else None

    def all(self, name):
        return self.values.get(name, [])
