"""Quét sâu: nhờ Greenbone trên VM riêng, nói chuyện bằng GMP qua TLS.

Mỗi lượt tự dựng bộ kiểm tra, danh sách máy, việc quét rồi xoá hết khi xong. Không giữ gì trên
Greenbone nên không ai sửa được bộ kiểm tra giữa hai lượt, dữ liệu mới của hãng có hiệu lực ngay.
"""

import base64
import hmac
import ipaddress
import re
import socket
import ssl
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from hashlib import sha256

FULL_AND_FAST = "daba56c8-73ec-11df-a475-002264764cea"
OPENVAS = "08b69003-5fc2-4037-a479-93b440211c73"
TCP_PORTS = "33d0cd82-57c6-11e1-8ed1-406186ea4fc5"
# Dò mật khẩu, thử tài khoản mặc định, làm hỏng dịch vụ, chiếm quyền: không bao giờ chạy.
BANNED = {
    "Brute force attacks",
    "Default Accounts",
    "Denial of Service",
    "Gain a shell remotely",
    "Nmap NSE",
    "Nmap NSE net",
}
# Kiểm tra gói phần mềm bên trong máy, phải đăng nhập mới chạy. EveSystem không giao mật khẩu.
NEEDS_LOGIN = " Local Security Checks"
# Hãng xếp mỗi phép vào một loại. Chỉ giữ loại chuẩn bị (0, 1, 2), thu thập thông tin (3), tổng
# hợp (10). Bỏ 4 tới 9: thử tấn công, phá dữ liệu, làm treo dịch vụ, treo máy, gửi ồ ạt.
SAFE = {"0", "1", "2", "3", "10"}
# Phép kiểm tra bị bỏ cũng không được kéo vào lại vì phép khác phụ thuộc nó.
SETTINGS = {"safe_checks": "1", "auto_enable_dependencies": "0"}
AT_ONCE = {"max_hosts": "2", "max_checks": "3"}
OURS = "EveSystem quet sau"
MOST_BYTES = 50_000_000
MOST_RESULTS = 2000
MOST_TEXT = 2000
# Mức chắc chắn từ 70% trở lên, đúng ngưỡng mặc định của Greenbone.
SURE = 70
RUNNING = {"Requested", "Queued", "Running", "Processing", "Stop Requested"}


class GmpError(Exception):
    """Nội dung là câu giải thích cho người dùng."""


def _element(name, *children, **attributes):
    node = ET.Element(name, attributes)
    for child in children:
        if isinstance(child, tuple):
            ET.SubElement(node, child[0]).text = child[1]
        else:
            node.append(child)
    return node


def check_link(link):
    """Địa chỉ, tài khoản Greenbone do bên gọi đưa. Chỉ nhận IP nội bộ."""
    if not isinstance(link, dict) or set(link) != {"host", "port", "mark", "user", "password"}:
        raise ValueError("thiếu thông tin Greenbone")
    if not isinstance(link["port"], int) or not 0 < link["port"] < 65536:
        raise ValueError("cổng")
    if not all(isinstance(link[name], str) for name in ("host", "mark", "user", "password")):
        raise ValueError("kiểu dữ liệu")
    if not re.fullmatch(r"[0-9a-f]{64}", link["mark"]):
        raise ValueError("vân tay chứng chỉ")
    host = ipaddress.IPv4Address(link["host"])
    if not any(
        host in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("không phải IP nội bộ")
    return link


class Gmp:
    known = (None, {})

    def __init__(self, link, timeout=180):
        # Nhóm lớn nhất có gần 10.000 phép kiểm tra, máy thử mất 24 giây mới trả lời xong.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        # Chứng chỉ tự ký nên không hỏi người cấp, mà so vân tay trước khi gửi mật khẩu.
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        self.line = None
        try:
            raw = socket.create_connection((link["host"], link["port"]), min(timeout, 10))
            self.line = context.wrap_socket(raw)
            self.line.settimeout(timeout)
        except OSError:
            raise GmpError("Không nối được tới Greenbone") from None
        mark = sha256(self.line.getpeercert(True)).hexdigest()
        if not hmac.compare_digest(mark, link["mark"]):
            self.close()
            raise GmpError(
                "Vân tay chứng chỉ của Greenbone không khớp, đã ngắt trước khi đăng nhập"
            )
        who = _element("credentials", ("username", link["user"]), ("password", link["password"]))
        try:
            self.ask(_element("authenticate", who))
        except GmpError:
            self.close()
            raise GmpError("Greenbone không nhận tài khoản này") from None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.line:
            self.line.close()

    def ask(self, question):
        """Gửi một lệnh, chờ đủ một câu trả lời."""
        parser, depth, size, root = ET.XMLPullParser(["start", "end"]), 0, 0, None
        try:
            self.line.sendall(ET.tostring(question))
            while root is None or depth:
                piece = self.line.recv(65536)
                size += len(piece)
                if not piece or size > MOST_BYTES:
                    raise GmpError("Greenbone ngắt kết nối giữa chừng")
                parser.feed(piece)
                for event, node in parser.read_events():
                    root = node if root is None else root
                    depth += 1 if event == "start" else -1
        except (OSError, ET.ParseError):
            raise GmpError("Mất kết nối tới Greenbone") from None
        if not root.get("status", "").startswith("2"):
            raise GmpError(f"Greenbone báo lỗi: {root.get('status_text', '')[:150]}")
        return root

    def feed(self):
        """Phiên bản dữ liệu lỗ hổng, rỗng khi bộ quét của Greenbone còn đang nạp."""
        node = self.ask(_element("get_feeds", type="NVT")).find("feed")
        if node is None or node.find("sync_not_available") is not None:
            return ""
        return node.findtext("version", "")

    def _ids(self, kind):
        found = self.ask(_element(f"get_{kind}s", filter=f'name~"{OURS}" rows=-1'))
        return [node.get("id") for node in found.findall(kind) if node.findtext("name") == OURS]

    def clean(self):
        """Dừng, xoá mọi thứ lượt trước để lại, kể cả khi EveSystem mất điện giữa chừng."""
        for task in self._ids("task"):
            if self.status(task)[0] in RUNNING:
                self.ask(_element("stop_task", task_id=task))
                for _ in range(60):
                    if self.status(task)[0] not in RUNNING:
                        break
                    time.sleep(2)
            self.ask(_element("delete_task", task_id=task, ultimate="1"))
        for kind in ("target", "config"):
            for one in self._ids(kind):
                self.ask(_element(f"delete_{kind}", **{f"{kind}_id": one}, ultimate="1"))

    def status(self, task):
        node = self.ask(_element("get_tasks", task_id=task)).find("task")
        progress = node.findtext("progress", "0").strip()
        return node.findtext("status", ""), int(progress) if progress.isdigit() else 0

    def _safe_checks(self):
        """{nhóm: các phép kiểm tra chỉ thu thập thông tin}. Đọc cả kho mất hơn một phút nên giữ
        lại tới khi hãng ra dữ liệu mới."""
        version = self.feed()
        if Gmp.known[0] == version:
            return Gmp.known[1]
        source = _element("get_configs", config_id=FULL_AND_FAST, details="1")
        names = [
            node.findtext("name") for node in self.ask(source).iterfind("config/families/family")
        ]
        chosen = {}
        for name in names:
            if name in BANNED or name.endswith(NEEDS_LOGIN):
                continue
            ask = _element(
                "get_nvts", config_id=FULL_AND_FAST, family=name, details="1", preference_count="0"
            )
            safe = [
                node.get("oid")
                for node in self.ask(ask).iterfind("nvt")
                if node.findtext("category") in SAFE
            ]
            if safe:
                chosen[name] = safe
        Gmp.known = (version, chosen)
        return chosen

    def _config(self):
        """Bộ kiểm tra riêng cho lượt này, chỉ gồm phép an toàn. Đọc lại để chắc đã nhận đúng."""
        chosen = self._safe_checks()
        made = self.ask(_element("create_config", ("copy", FULL_AND_FAST), ("name", OURS)))
        config = made.get("id")
        families = _element("family_selection", ("growing", "0"))
        for name in chosen:
            families.append(_element("family", ("name", name), ("all", "0"), ("growing", "0")))
        self.ask(_element("modify_config", families, config_id=config))
        for name, oids in chosen.items():
            checks = _element("nvt_selection", ("family", name))
            checks.extend(_element("nvt", oid=oid) for oid in oids)
            self.ask(_element("modify_config", checks, config_id=config))
        for name, value in SETTINGS.items():
            value = base64.b64encode(value.encode()).decode()
            preference = _element("preference", ("name", name), ("value", value))
            self.ask(_element("modify_config", preference, config_id=config))
        saved = self.ask(_element("get_configs", config_id=config, details="1")).find("config")
        counts = {
            node.findtext("name"): int(node.findtext("nvt_count", "0"))
            for node in saved.iterfind("families/family")
        }
        values = {
            node.findtext("name"): node.findtext("value")
            for node in saved.iterfind("preferences/preference")
        }
        is_exact = counts == {name: len(oids) for name, oids in chosen.items()}
        if not chosen or not is_exact or any(values.get(k) != v for k, v in SETTINGS.items()):
            raise GmpError("Greenbone không nhận bộ kiểm tra an toàn, đã dừng trước khi quét")
        return config

    def begin(self, addresses):
        config = self._config()
        target = self.ask(
            _element(
                "create_target",
                ("name", OURS),
                ("hosts", ",".join(addresses)),
                _element("port_list", id=TCP_PORTS),
                # nmap vừa thấy các máy này nên không dò lại bằng ping.
                ("alive_tests", "Consider Alive"),
            )
        ).get("id")
        limits = _element("preferences")
        for name, value in AT_ONCE.items():
            limits.append(_element("preference", ("scanner_name", name), ("value", value)))
        task = self.ask(
            _element(
                "create_task",
                ("name", OURS),
                ("usage_type", "scan"),
                _element("config", id=config),
                _element("target", id=target),
                _element("scanner", id=OPENVAS),
                limits,
            )
        ).get("id")
        self.ask(_element("start_task", task_id=task))
        return task

    def results(self, task):
        rule = f"task_id={task} min_qod={SURE} rows={MOST_RESULTS} sort-reverse=severity"
        found = self.ask(_element("get_results", filter=rule, details="1"))
        rows = [_result(node) for node in found.findall("result")]
        # Mức 0 là ghi chép, ví dụ "có cổng 443", không phải lỗi.
        return [row for row in rows if row["severity"] > 0]


def _flat(text):
    return " ".join((text or "").split())[:MOST_TEXT]


def _result(node):
    nvt = node.find("nvt")
    tags = dict(part.split("=", 1) for part in nvt.findtext("tags", "").split("|") if "=" in part)
    refs = defaultdict(list)
    for ref in nvt.iterfind("refs/ref"):
        refs[ref.get("type")].append(ref.get("id", ""))
    return {
        "ip": (node.findtext("host") or "").strip(),
        "oid": nvt.get("oid", ""),
        "name": node.findtext("name", "")[:200],
        "port": node.findtext("port", "")[:40],
        "severity": float(node.findtext("severity") or 0),
        "summary": _flat(tags.get("summary")),
        "insight": _flat(tags.get("insight")),
        "solution": _flat(nvt.findtext("solution") or tags.get("solution")),
        "evidence": node.findtext("description", "").strip()[:MOST_TEXT],
        "cves": refs["cve"][:20],
        "links": refs["url"][:5],
    }


def look(link, addresses, ending, tell, every=10, patience=1800):
    """Một lượt quét sâu, trả về (các lỗi, có trọn vẹn không).

    ending: cờ dừng. tell: nhận phần trăm đã xong.
    """
    with Gmp(link) as line:
        line.clean()
        limit = time.monotonic() + patience
        while not line.feed():
            if time.monotonic() > limit:
                raise GmpError("Greenbone nạp dữ liệu quá lâu, chưa quét được")
            if ending.wait(every):
                return [], False
        try:
            task = line.begin(addresses)
            while not ending.wait(every):
                state, percent = line.status(task)
                tell(percent)
                if state not in RUNNING:
                    if state != "Done":
                        raise GmpError(f"Greenbone dừng giữa chừng ({state})")
                    return line.results(task), True
            return [], False
        finally:
            # Kết nối cũ có thể đã hỏng, dọn bằng kết nối mới.
            with Gmp(link) as fresh:
                fresh.clean()


def check(link):
    with Gmp(link, timeout=3) as line:
        return {
            "version": line.ask(_element("get_version")).findtext("version", ""),
            "feed": line.feed(),
        }
