"""Greenbone giả, nói đúng khuôn GMP 22.7 chép từ gvmd 26.34 thật. Không gửi gói tin tới máy nào.

Dùng trong bài thử, cũng chạy riêng được cho scripts/chay-thu.sh:
python fake_greenbone.py <chứng chỉ> <khoá> <mật khẩu>
"""

import base64
import socketserver
import ssl
import sys
import threading
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

# Mỗi nhóm: mã phép kiểm tra, loại của nó.
FAMILIES = {
    "Brute force attacks": {"1.1": 3}, "Default Accounts": {"2.1": 4, "2.2": 3},
    "Denial of Service": {"3.1": 3}, "Gain a shell remotely": {"4.1": 3},
    "Nmap NSE": {"5.1": 3}, "Nmap NSE net": {"6.1": 0}, "Debian Local Security Checks": {"7.1": 3},
    "General": {f"8.{kind}": kind for kind in range(11)}, "Malware": {"9.4": 4},
    "SSL and TLS": {"10.3": 3, "10.7": 7},
}  # fmt: skip
RESULT = """<result id="r1"><name>Lỗi mẫu của Greenbone</name><host>{host}<asset/></host>
<port>443/tcp</port><nvt oid="1.3.6.1.4.1.25623.1.0.1"><type>nvt</type><family>General</family>
<tags>cvss_base_vector=x|summary=Bản nginx
  này có lỗi.|insight=Chi tiết|affected=</tags><solution type="VendorFix">Cập nhật.</solution>
<refs><ref type="cve" id="CVE-2021-23017"/><ref type="url" id="https://nginx.org/"/></refs></nvt>
<severity>7.7</severity><qod><value>80</value></qod>
<description>Installed version: 1.18.0</description></result>
<result id="r2"><name>Services</name><host>{host}<asset/></host><port>443/tcp</port>
<nvt oid="1.3.6.1.4.1.25623.1.0.10330"><tags/></nvt><severity>0.0</severity></result>"""


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.request.do_handshake()
            self._serve()
        except OSError:
            pass

    def _serve(self):
        is_in = False
        while (question := self._read()) is not None:
            store = self.server.store
            store.asked.append(question.tag)
            if question.tag == "authenticate":
                is_in = question.findtext("credentials/password") == store.password
                answer = store.say(question, "" if is_in else None)
            else:
                answer = store.answer(question) if is_in else store.say(question, None)
            self.request.sendall(answer.encode())

    def _read(self):
        parser, depth, root = ET.XMLPullParser(["start", "end"]), 0, None
        while root is None or depth:
            piece = self.request.recv(65536)
            if not piece:
                return None
            parser.feed(piece)
            for event, node in parser.read_events():
                root = node if root is None else root
                depth += 1 if event == "start" else -1
        return root


class Store:
    """Trạng thái bên trong, bài thử đổi được để giả từng tình huống."""

    def __init__(self, password):
        self.password = password
        self.lock = threading.Lock()
        self.asked, self.things, self.count = [], {}, 0
        # Mỗi lần hỏi tiến độ lấy ra một mục, hết thì giữ mục cuối.
        self.steps = [("Requested", 0), ("Running", 40), ("Done", 100)]
        self.is_loading = self.keeps_banned = False
        self.scanned = []
        self.tell = lambda hosts: None

    def say(self, question, body, more="", status="200"):
        if body is None:
            status, body = "400", ""
        tag = f"{question.tag}_response"
        return f'<{tag} status="{status}" status_text="x"{more}>{body}</{tag}>'

    def answer(self, question):
        with self.lock:
            verb, _, kind = question.tag.partition("_")
            return getattr(self, f"_{verb}")(question, kind.rstrip("s"))

    def _add(self, question, kind, **value):
        self.count += 1
        key = f"{kind}-{self.count}"
        self.things[key] = {"kind": kind, "name": question.findtext("name"), **value}
        return self.say(question, "", f' id="{key}"', "201")

    def _create(self, question, kind):
        if kind == "config":
            return self._add(question, kind, families=dict(FAMILIES), values={"safe_checks": "0"})
        if kind == "target":
            return self._add(question, kind, hosts=question.findtext("hosts").split(","))
        config = self.things[question.find("config").get("id")]
        target = self.things[question.find("target").get("id")]
        return self._add(question, kind, config=config, hosts=target["hosts"], steps=[("New", 0)])

    def _modify(self, question, _):
        config = self.things[question.get("config_id")]
        if (chosen := question.find("family_selection")) is not None and not self.keeps_banned:
            config["families"] = {node.findtext("name"): {} for node in chosen.iterfind("family")}
        if (chosen := question.find("nvt_selection")) is not None and not self.keeps_banned:
            name = chosen.findtext("family")
            oids = [node.get("oid") for node in chosen.iterfind("nvt")]
            config["families"][name] = {oid: FAMILIES[name][oid] for oid in oids}
        for node in question.iterfind("preference"):
            value = base64.b64decode(node.findtext("value")).decode()
            config["values"][node.findtext("name")] = value
        return self.say(question, "")

    def _start(self, question, _):
        task = self.things[question.get("task_id")]
        task["steps"] = list(self.steps)
        self.scanned.append((task["hosts"], task["config"]))
        self.tell(task["hosts"])
        return self.say(question, "", status="202")

    def _stop(self, question, _):
        self.things[question.get("task_id")]["steps"] = [("Stop Requested", 0), ("Stopped", 0)]
        return self.say(question, "", status="202")

    def _delete(self, question, kind):
        thing = self.things[question.get(f"{kind}_id")]
        if kind == "task" and thing["steps"][0][0] == "Running":
            return self.say(question, None)
        del self.things[question.get(f"{kind}_id")]
        return self.say(question, "")

    def _get(self, question, kind):
        if kind == "version":
            return self.say(question, "<version>22.7</version>")
        if kind == "feed":
            wait = "<sync_not_available><error>x</error></sync_not_available>"
            more = wait if self.is_loading else "<version>202610050609</version>"
            return self.say(question, f"<feed><type>NVT</type>{more}</feed>")
        if kind == "nvt":
            checks = FAMILIES[question.get("family")].items()
            rows = (f'<nvt oid="{k}"><category>{v}</category></nvt>' for k, v in checks)
            return self.say(question, "".join(rows))
        if kind == "result":
            task = next(thing for thing in self.things.values() if thing["kind"] == "task")
            return self.say(question, "".join(RESULT.format(host=ip) for ip in task["hosts"]))
        chosen = question.get(f"{kind}_id")
        if chosen and chosen not in self.things:
            return self.say(question, self._config("mau", {"families": FAMILIES, "values": {}}))
        found = [k for k, thing in self.things.items() if thing["kind"] == kind]
        show = getattr(self, f"_{kind}", self._plain)
        body = "".join(show(k, self.things[k]) for k in found if chosen in (None, k))
        return self.say(question, body)

    def _plain(self, key, thing):
        return f'<{thing["kind"]} id="{key}"><name>{escape(thing["name"])}</name></{thing["kind"]}>'

    def _task(self, key, thing):
        state, percent = thing["steps"].pop(0) if len(thing["steps"]) > 1 else thing["steps"][0]
        return (
            f'<task id="{key}"><name>{escape(thing["name"])}</name><status>{state}</status>'
            f"<progress>{percent}<host_progress/></progress></task>"
        )

    def _config(self, key, thing):
        families = "".join(
            f"<family><name>{name}</name><nvt_count>{len(checks)}</nvt_count></family>"
            for name, checks in thing["families"].items()
        )
        values = "".join(
            f"<preference><nvt/><name>{name}</name><value>{value}</value></preference>"
            for name, value in thing["values"].items()
        )
        return (
            f'<config id="{key}"><name>{escape(thing.get("name", ""))}</name>'
            f"<families>{families}</families><preferences>{values}</preferences></config>"
        )


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True


def make_server(address, cert, key, password):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = Server(address, Handler)
    server.socket = context.wrap_socket(
        server.socket, server_side=True, do_handshake_on_connect=False
    )
    server.store = Store(password)
    return server


if __name__ == "__main__":
    server = make_server(("", 9390), *sys.argv[1:4])
    server.store.tell = lambda hosts: print("quet", *hosts, flush=True)
    server.serve_forever()
