"""Đọc kết quả nmap của một máy thành các điểm yếu, kèm vì sao, cách sửa, nguồn tài liệu.

Chỉ kết luận từ điều nhìn thấy. Không chắc thì bỏ qua, không đoán theo số phiên bản: Linux vá lỗi
mà không đổi số phiên bản, nên so phiên bản sẽ báo nhầm hàng loạt.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

from security.models import Level

SOON = timedelta(days=30)
BROKEN_SSH = (
    "diffie-hellman-group1-sha1", "ssh-dss", "arcfour", "arcfour128", "arcfour256", "3des-cbc",
    "blowfish-cbc", "cast128-cbc", "hmac-md5", "hmac-md5-96", "hmac-md5-etm@openssh.com", "none",
)  # fmt: skip
OLD_SSH = ("diffie-hellman-group-exchange-sha1", "aes128-cbc", "aes192-cbc", "aes256-cbc")
SSH_LISTS = (
    "kex_algorithms",
    "server_host_key_algorithms",
    "encryption_algorithms",
    "mac_algorithms",
)
MOST_NAMES = 12


@dataclass(frozen=True)
class Rule:
    level: Level
    title: str
    why: str
    fix: str
    link: str


BACK = "\nQuay về: khôi phục cấu hình vừa backup."
RULES = {
    "telnet": Rule(
        Level.HIGH,
        "Telnet đang mở",
        "Telnet gửi tên đăng nhập, mật khẩu ở dạng chữ thường. Ai nghe được đường mạng là đọc "
        "được, rồi vào quản trị thiết bị.",
        "1. Thử đăng nhập bằng SSH trước, chắc chắn vào được.\n"
        "2. Backup cấu hình.\n"
        "3. Tắt Telnet. MikroTik: IP > Services > telnet > Disable. FortiGate: Network > "
        "Interfaces, bỏ TELNET ở Administrative Access. Cisco: vào line vty, gõ "
        "transport input ssh.\n"
        "4. Đổi mật khẩu quản trị vì mật khẩu cũ có thể đã lộ." + BACK,
        "https://help.mikrotik.com/docs/display/ROS/Securing+your+router",
    ),
    "ftp-anon": Rule(
        Level.HIGH,
        "FTP cho vào không cần mật khẩu",
        "Ai trong mạng cũng xem được file trên máy này, có khi ghi được file lên.",
        "1. Xem trong thư mục FTP đang có gì, ai còn dùng.\n"
        "2. Tắt tài khoản anonymous. Synology: Control Panel > File Services > FTP > Advanced "
        "Settings. IIS: FTP Authentication > Anonymous Authentication > Disable.\n"
        "3. Không ai dùng thì tắt hẳn FTP.",
        "https://www.rfc-editor.org/rfc/rfc2577",
    ),
    "ftp": Rule(
        Level.LOW,
        "FTP không mã hoá đang mở",
        "FTP gửi mật khẩu, nội dung file ở dạng chữ thường.",
        "1. Tìm xem phần mềm, máy quét nào còn gửi file qua FTP.\n"
        "2. Chuyển sang SFTP hoặc FTPS.\n"
        "3. Tắt FTP. MikroTik: IP > Services > ftp > Disable.",
        "https://www.rfc-editor.org/rfc/rfc2577",
    ),
    "smb1": Rule(
        Level.HIGH,
        "SMBv1 còn bật",
        "SMBv1 là đường WannaCry từng dùng để lây khắp mạng. Microsoft đã bỏ giao thức này.",
        "1. Tìm máy còn cần SMBv1: Windows XP, máy photocopy, NAS đời cũ. PowerShell: "
        "Set-SmbServerConfiguration -AuditSmb1Access $true, chờ vài ngày rồi xem nhật ký "
        "SMBServer/Audit.\n"
        "2. Windows: Set-SmbServerConfiguration -EnableSMB1Protocol $false.\n"
        "3. Synology: Control Panel > File Services > SMB > Advanced Settings, Minimum SMB "
        "protocol chọn SMB2.\n"
        "Quay về: bật lại đúng mục vừa tắt.",
        "https://learn.microsoft.com/en-us/windows-server/storage/file-server/troubleshoot/"
        "detect-enable-and-disable-smbv1-v2-v3",
    ),
    "smb-signing": Rule(
        Level.MEDIUM,
        "SMB không bắt buộc ký số",
        "Kẻ đứng giữa đường mạng có thể chuyển tiếp phiên đăng nhập của người khác để vào máy này "
        "mà không cần biết mật khẩu.",
        "1. Thử trên một máy trước, máy đời cũ có thể không vào được thư mục chia sẻ.\n"
        "2. GPO: Computer Configuration > Policies > Windows Settings > Security Settings > "
        "Local Policies > Security Options > Microsoft network server: Digitally sign "
        "communications (always) > Enabled.\n"
        "3. Synology: Control Panel > File Services > SMB > Advanced Settings, Enable server "
        "signing chọn mức bắt buộc.\n"
        "Quay về: đưa mục trên về giá trị cũ.",
        "https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-signing",
    ),
    "ms17-010": Rule(
        Level.CRITICAL,
        "Thiếu bản vá MS17-010 (EternalBlue)",
        "Lỗ hổng WannaCry đã dùng. Ai trong mạng cũng chiếm được máy này mà không cần mật khẩu.",
        "1. Tách máy khỏi mạng nếu chưa vá được ngay.\n"
        "2. Backup, cài bản vá tháng 3/2017 trở đi bằng Windows Update hoặc WSUS.\n"
        "3. Tắt SMBv1.\n"
        "4. Quét virus toàn máy vì có thể đã bị vào từ trước.",
        "https://learn.microsoft.com/en-us/security-updates/securitybulletins/2017/ms17-010",
    ),
    "rdp-nla": Rule(
        Level.MEDIUM,
        "Remote Desktop không bắt buộc NLA",
        "Người lạ mở được màn hình đăng nhập trước khi xác thực, thử được mật khẩu, gặp lỗ hổng "
        "kiểu BlueKeep thì bị chiếm máy.",
        "1. Mở System Properties > Remote, chọn Allow connections only from computers running "
        "Remote Desktop with Network Level Authentication.\n"
        "2. Nhiều máy thì dùng GPO: Remote Desktop Session Host > Security > Require user "
        "authentication for remote connections by using Network Level Authentication.\n"
        "3. Thử Remote Desktop từ một máy khác trước khi đóng phiên đang mở.",
        "https://learn.microsoft.com/en-us/windows-server/remote/remote-desktop-services/clients/"
        "remote-desktop-allow-access",
    ),
    "ssh1": Rule(
        Level.HIGH,
        "SSH phiên bản 1 còn bật",
        "SSHv1 có lỗi thiết kế, phiên quản trị có thể bị đọc hoặc chèn lệnh.",
        "1. Thử đăng nhập bằng SSH 2.\n2. Tắt phiên bản 1. Cisco: ip ssh version 2.\n"
        "3. Thiết bị không có SSH 2 thì nâng firmware hoặc thay." + BACK,
        "https://www.rfc-editor.org/rfc/rfc9142",
    ),
    "ssh-broken": Rule(
        Level.MEDIUM,
        "SSH còn nhận thuật toán đã bị phá",
        "Kẻ nghe được đường mạng có thể ép phiên SSH dùng thuật toán yếu này để đọc nội dung.",
        "1. Giữ một phiên SSH đang mở để còn đường quay lại.\n"
        "2. Linux: thêm file trong /etc/ssh/sshd_config.d, bỏ các thuật toán ở phần Bằng chứng, "
        "chạy sshd -t rồi mới systemctl reload ssh.\n"
        "3. MikroTik: IP > SSH, bật Strong Crypto. Thiết bị khác: nâng firmware.\n"
        "4. Mở phiên SSH mới để thử trước khi đóng phiên cũ." + BACK,
        "https://www.rfc-editor.org/rfc/rfc9142",
    ),
    "ssh-old": Rule(
        Level.LOW,
        "SSH còn nhận thuật toán cũ",
        "Chưa bị phá trong thực tế nhưng tiêu chuẩn mới đã khuyên bỏ.",
        "Bỏ các thuật toán ở phần Bằng chứng khi có dịp bảo trì. Giữ một phiên SSH đang mở, mở "
        "phiên mới để thử trước khi đóng.",
        "https://www.rfc-editor.org/rfc/rfc9142",
    ),
    "ssl": Rule(
        Level.HIGH,
        "Còn nhận SSLv2 hoặc SSLv3",
        "Hai giao thức này đã bị phá. Mật khẩu gửi qua đây đọc được.",
        "1. Backup cấu hình.\n2. Chỉ cho TLS 1.2 trở lên.\n"
        "3. Thiết bị không chỉnh được thì nâng firmware, chưa nâng được thì chỉ cho máy quản trị "
        "vào cổng này." + BACK,
        "https://www.rfc-editor.org/rfc/rfc7568",
    ),
    "tls": Rule(
        Level.LOW,
        "Còn nhận TLS 1.0 hoặc TLS 1.1",
        "Hai phiên bản này đã bị khai tử từ năm 2021, trình duyệt mới không dùng nữa.",
        "1. Kiểm tra phần mềm cũ, máy photocopy có còn cần TLS 1.0 không.\n"
        "2. Chỉ cho TLS 1.2 trở lên. FortiGate dùng CLI: config system global, "
        "set admin-https-ssl-versions tlsv1-2 tlsv1-3.\n"
        "3. Windows Server: tắt trong SCHANNEL của Registry, khởi động lại máy." + BACK,
        "https://www.rfc-editor.org/rfc/rfc8996",
    ),
    "heartbleed": Rule(
        Level.CRITICAL,
        "Dính lỗ hổng Heartbleed (CVE-2014-0160)",
        "Ai trong mạng cũng đọc được bộ nhớ của máy này: mật khẩu, khoá riêng, phiên đăng nhập.",
        "1. Nâng OpenSSL hoặc firmware của hãng.\n"
        "2. Sau khi nâng: tạo khoá mới, xin lại chứng chỉ, đổi mật khẩu quản trị.",
        "https://nvd.nist.gov/vuln/detail/CVE-2014-0160",
    ),
    "cert-over": Rule(
        Level.MEDIUM,
        "Chứng chỉ đã hết hạn",
        "Trình duyệt báo lỗi nên mọi người quen bấm bỏ qua cảnh báo, lúc bị giả mạo sẽ không ai "
        "nhận ra.",
        "1. Gia hạn hoặc tạo chứng chỉ mới.\n"
        "2. Cài lên thiết bị, mở lại trang để kiểm tra ngày hết hạn.\n"
        "3. Thêm ngày hết hạn vào mục Hết hạn của EveSystem để được nhắc trước.",
        "https://csrc.nist.gov/pubs/sp/1800/16/final",
    ),
    "redis": Rule(
        Level.CRITICAL,
        "Redis mở không cần mật khẩu",
        "Ai trong mạng cũng đọc, xoá được dữ liệu, có thể chiếm cả máy chủ.",
        "1. Sửa redis.conf: bind 127.0.0.1, bật requirepass, protected-mode yes.\n"
        "2. Sửa phần mềm đang dùng Redis theo mật khẩu mới.\n"
        "3. Khởi động lại Redis ngoài giờ. Chặn cổng 6379 ở tường lửa.",
        "https://redis.io/docs/latest/operate/oss_and_stack/management/security/",
    ),
    "mongodb": Rule(
        Level.CRITICAL,
        "MongoDB mở không cần mật khẩu",
        "Ai trong mạng cũng đọc, xoá được cả cơ sở dữ liệu.",
        "1. Backup dữ liệu.\n2. Tạo tài khoản quản trị, bật security.authorization.\n"
        "3. Đặt net.bindIp về địa chỉ cần dùng, chặn cổng 27017 ở tường lửa.",
        "https://www.mongodb.com/docs/manual/administration/security-checklist/",
    ),
    "memcached": Rule(
        Level.HIGH,
        "Memcached mở không cần mật khẩu",
        "Ai trong mạng cũng đọc được dữ liệu tạm, có thể gồm phiên đăng nhập.",
        "1. Cho Memcached chỉ nghe 127.0.0.1 (-l 127.0.0.1), tắt UDP (-U 0).\n"
        "2. Chặn cổng 11211 ở tường lửa.",
        "https://nvd.nist.gov/vuln/detail/CVE-2018-1000115",
    ),
    "docker": Rule(
        Level.CRITICAL,
        "Docker API mở không cần đăng nhập",
        "Ai trong mạng cũng tạo được container với toàn quyền trên máy chủ này.",
        "1. Bỏ tuỳ chọn -H tcp:// của Docker, chỉ dùng socket trên máy.\n"
        "2. Cần quản lý từ xa thì đi qua SSH hoặc bật TLS có chứng chỉ máy khách.\n"
        "3. Kiểm tra container, image lạ.",
        "https://docs.docker.com/engine/security/protect-access/",
    ),
    "rsync": Rule(
        Level.MEDIUM,
        "rsync cho xem danh sách thư mục",
        "Ai trong mạng cũng thấy tên thư mục chia sẻ. Thư mục không đặt mật khẩu thì tải về được.",
        "1. Đặt auth users, secrets file, hosts allow cho từng module trong rsyncd.conf.\n"
        "2. Đặt list = no. Không dùng thì tắt rsync.",
        "https://download.samba.org/pub/rsync/rsyncd.conf.5",
    ),
    "vnc": Rule(
        Level.CRITICAL,
        "VNC vào không cần mật khẩu",
        "Ai trong mạng cũng xem, điều khiển được màn hình máy này.",
        "1. Đặt mật khẩu VNC hoặc gỡ VNC.\n"
        "2. Chỉ cho máy quản trị vào cổng VNC, đi qua VPN nếu từ xa.",
        "https://www.rfc-editor.org/rfc/rfc6143",
    ),
    "rsh": Rule(
        Level.HIGH,
        "rsh, rlogin hoặc rexec đang mở",
        "Dịch vụ điều khiển từ xa đời cũ, không mã hoá, tin máy khách theo địa chỉ IP.",
        "1. Kiểm tra máy nào còn dùng.\n2. Tắt trong inetd hoặc xinetd, thay bằng SSH.",
        "https://nvd.nist.gov/vuln/detail/CVE-1999-0651",
    ),
    "smart-install": Rule(
        Level.CRITICAL,
        "Cisco Smart Install đang mở",
        "Ai trong mạng cũng lấy, thay được cấu hình của switch mà không cần mật khẩu.",
        "1. Backup cấu hình switch.\n2. Vào chế độ cấu hình, gõ no vstack, rồi write memory.\n"
        "3. Kiểm tra lại: show vstack config phải báo Disabled.\n"
        "Bản IOS không có lệnh này thì chặn cổng 4786 bằng access-list.",
        "https://www.cisco.com/c/en/us/support/docs/csa/cisco-sa-20180409-smi.html",
    ),
}


def _text(place, name):
    return place["scripts"].get(name, {}).get("text", "")


def _data(place, name):
    value = place["scripts"].get(name, {}).get("data")
    return value if isinstance(value, dict) else {}


def _is_vulnerable(place, name):
    """Script kiểu vulns: mỗi lỗ hổng một mục có state."""
    states = [row.get("state") for row in _data(place, name).values() if isinstance(row, dict)]
    return any(str(state).startswith("VULNERABLE") for state in states)


def _ended(port):
    end = _data(port, "ssl-cert").get("validity") or {}
    try:
        end = datetime.fromisoformat(end["notAfter"])
    except (KeyError, TypeError, ValueError):
        return None
    end = (
        end if timezone.is_aware(end) else timezone.make_aware(end, timezone.get_fixed_timezone(0))
    )
    return timezone.localtime(end)


def _ssh(port):
    offered = _data(port, "ssh2-enum-algos")
    names = {name for group in SSH_LISTS for name in offered.get(group) or []}
    for code, bad in (("ssh-broken", BROKEN_SSH), ("ssh-old", OLD_SSH)):
        if found := [name for name in bad if name in names]:
            yield code, ", ".join(found[:MOST_NAMES])


def _tls(port, now):
    old = []
    if "SSLv2 supported" in _text(port, "sslv2"):
        old.append("SSLv2")
    if _is_vulnerable(port, "ssl-poodle"):
        old.append("SSLv3")
    if old:
        yield "ssl", ", ".join(old)
    if port.get("old_tls"):
        yield "tls", ", ".join(port["old_tls"])
    if _is_vulnerable(port, "ssl-heartbleed"):
        yield "heartbleed", "máy trả về dữ liệu trong bộ nhớ"
    end = _ended(port)
    if end and end < now:
        yield "cert-over", f"hết hạn ngày {end:%d/%m/%Y}"


def _port(port, now):
    number, service = port["port"], port["service"]
    if service == "telnet" or (number == 23 and port["guess"] == "telnet"):
        yield "telnet", ""
    if "Anonymous FTP login allowed" in _text(port, "ftp-anon"):
        yield "ftp-anon", ""
    elif service == "ftp" and not port["is_tls"]:
        yield "ftp", port["product"]
    if service in ("shell", "login", "exec") and number in (512, 513, 514):
        yield "rsh", ""
    if number == 4786 and port["guess"] != "tcpwrapped":
        yield "smart-install", ""
    if "Server supports SSHv1" in _text(port, "sshv1"):
        yield "ssh1", ""
    nla = _text(port, "rdp-enum-encryption")
    if "Native RDP: SUCCESS" in nla or "SSL: SUCCESS" in nla:
        yield "rdp-nla", ""
    if _data(port, "redis-info").get("Version"):
        yield "redis", "đọc được thông tin máy chủ khi chưa đăng nhập"
    # Ai cũng hỏi được phiên bản, chỉ tình trạng máy chủ mới cần đăng nhập.
    if "uptime" in _text(port, "mongodb-info"):
        yield "mongodb", "đọc được tình trạng máy chủ khi chưa đăng nhập"
    if "Process ID" in _text(port, "memcached-info"):
        yield "memcached", "đọc được thông tin máy chủ khi chưa đăng nhập"
    if _data(port, "docker-version"):
        yield "docker", "API trả lời khi chưa đăng nhập"
    listed = _text(port, "rsync-list-modules").strip()
    if listed and "ERROR" not in listed:
        yield "rsync", f"{len(listed.splitlines())} thư mục"
    if "does not require authentication" in _text(port, "vnc-info"):
        yield "vnc", ""
    yield from _ssh(port)
    yield from _tls(port, now)


def _host(host):
    if "SMBv1" in _text(host, "smb-protocols"):
        yield "smb1", ""
    if "not required" in _text(host, "smb2-security-mode"):
        yield "smb-signing", ""
    if _is_vulnerable(host, "smb-vuln-ms17-010"):
        yield "ms17-010", "kiểm tra bằng script smb-vuln-ms17-010, không khai thác"


def read(host, now=None):
    """Các điểm yếu của một máy: {mã: bằng chứng}. Mã nằm trong RULES."""
    now = now or timezone.now()
    found = defaultdict(list)
    for port in host["ports"]:
        for code, note in _port(port, now):
            found[code].append(f"Cổng {port['port']}{f': {note}' if note else ''}")
    for code, note in _host(host):
        found[code].append(f"Cổng 445{f': {note}' if note else ''}")
    return {code: "\n".join(rows) for code, rows in found.items()}
