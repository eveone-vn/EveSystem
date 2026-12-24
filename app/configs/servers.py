"""Đọc cài đặt bảo mật của Windows Server, ESXi thành các dòng "tên = giá trị".

Chỉ đọc. Windows đi qua WinRM có HTTPS, ESXi qua vSphere API. Cả hai thường dùng chứng chỉ tự ký nên
kiểm tra bằng vân tay người dùng đã so tay, sai vân tay thì không gửi tên, mật khẩu.
"""

import hashlib
import hmac
import logging
import socket
import ssl

import requests
from pypsrp.exceptions import WinRMError
from pypsrp.powershell import (
    DEFAULT_CONFIGURATION_NAME,
    PowerShell,
    PSInvocationState,
    RunspacePool,
)
from pypsrp.wsman import WSMan
from pyVim.connect import Disconnect, SmartConnect
from pyVmomi import vim, vmodl
from requests.adapters import HTTPAdapter
from spnego.exceptions import SpnegoError

from connect.ssh import CONNECT, SshProblem

# Hai thư viện này ghi cả nội dung gói tin ở mức DEBUG.
for _name in ("pypsrp", "spnego", "pyVmomi"):
    logging.getLogger(_name).setLevel(logging.CRITICAL + 1)

log = logging.getLogger("eve.configs")
READ_SECONDS = 60
REFUSED = "Máy chủ không nhận tên đăng nhập hoặc mật khẩu"


def spaced(mark):
    return ":".join(mark[i : i + 2] for i in range(0, len(mark), 2)).upper()


def certificate(address, port, mark):
    """Chứng chỉ máy chủ đang dùng, dạng PEM. Khác vân tay đã khai báo thì dừng."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection((address, port), CONNECT) as line:
            with context.wrap_socket(line, server_hostname=address) as secure:
                data = secure.getpeercert(True)
    except OSError as error:
        raise SshProblem(
            f"Không mở được kết nối mã hoá tới cổng {port} ({type(error).__name__})"
        ) from None
    seen = hashlib.sha256(data).hexdigest()
    if not mark:
        raise SshProblem(
            f"Chưa ghi vân tay chứng chỉ. Máy chủ đang đưa ra {spaced(seen)}. So với vân tay xem "
            "trực tiếp trên máy chủ, đúng thì dán vào ô Vân tay chứng chỉ"
        )
    if not hmac.compare_digest(seen, mark):
        raise SshProblem(
            f"Chứng chỉ khác vân tay đã khai báo nên chưa gửi mật khẩu. Đang thấy {spaced(seen)}"
        )
    return ssl.DER_cert_to_PEM_cert(data)


# Windows Server.


class _Pinned(HTTPAdapter):
    """Mỗi kết nối đều so vân tay trước khi gửi gì."""

    def __init__(self, mark):
        self.mark = mark
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, assert_fingerprint=self.mark, **kwargs)


# Chỉ có lệnh đọc registry. Không đọc giá trị DefaultPassword, chỉ xem có hay không.
WINDOWS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
function Look($path, $name) {
  try {
    if (-not (Test-Path -LiteralPath $path)) { return 'khong-dat' }
    $found = (Get-Item -LiteralPath $path).GetValue($name, $null)
    if ($null -eq $found) { return 'khong-dat' }
    return "$found"
  } catch { return 'khong-doc-duoc' }
}
function Say($key, $path, $name) { "$key = $(Look $path $name)" }
$system = 'HKLM:\SYSTEM\CurrentControlSet'
$policy = 'HKLM:\SOFTWARE\Policies\Microsoft'
$nt = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
Say 'ban-windows' $nt 'ProductName'
Say 'so-build' $nt 'CurrentBuildNumber'
Say 'vai-tro' "$system\Control\ProductOptions" 'ProductType'
Say 'smb1' "$system\Services\LanmanServer\Parameters" 'SMB1'
Say 'smb-bat-buoc-ky' "$system\Services\LanmanServer\Parameters" 'RequireSecuritySignature'
Say 'rdp-tat' "$system\Control\Terminal Server" 'fDenyTSConnections'
Say 'rdp-nla' "$system\Control\Terminal Server\WinStations\RDP-Tcp" 'UserAuthentication'
Say 'rdp-nla-gpo' "$policy\Windows NT\Terminal Services" 'UserAuthentication'
Say 'llmnr' "$policy\Windows NT\DNSClient" 'EnableMulticast'
Say 'wdigest' "$system\Control\SecurityProviders\WDigest" 'UseLogonCredential'
Say 'ntlm-muc' "$system\Control\Lsa" 'LmCompatibilityLevel'
$rules = "$system\Services\SharedAccess\Parameters\FirewallPolicy"
foreach ($zone in 'domain', 'standard', 'public') {
  Say "tuong-lua-$zone" "$rules\${zone}Profile" 'EnableFirewall'
  Say "tuong-lua-$zone-gpo" "$policy\WindowsFirewall\${zone}Profile" 'EnableFirewall'
}
Say 'tu-dang-nhap' "$nt\Winlogon" 'AutoAdminLogon'
$saved = Look "$nt\Winlogon" 'DefaultPassword'
if ($saved -notin 'khong-dat', 'khong-doc-duoc') { $saved = 'co' }
"tu-dang-nhap-co-mat-khau = $saved"
Say 'spooler' "$system\Services\Spooler" 'Start'
foreach ($version in '1.0', '1.1') {
  $server = "$system\Control\SecurityProviders\SCHANNEL\Protocols\TLS $version\Server"
  Say "tls-$version" $server 'Enabled'
  Say "tls-$version-tat-san" $server 'DisabledByDefault'
}
"""


class Windows:
    """Một phiên PowerShell qua WinRM. point: điểm kết nối giới hạn quyền, trống là phiên thường."""

    def __init__(self, target, point=DEFAULT_CONFIGURATION_NAME):
        certificate(target.address, target.port, target.mark)
        self.link = WSMan(
            target.address,
            port=target.port,
            username=target.username,
            password=target.password,
            ssl=True,
            auth="ntlm",
            cert_validation=False,
            no_proxy=True,
            connection_timeout=CONNECT,
            read_timeout=READ_SECONDS,
        )
        build = self.link.transport._build_session

        def pinned():
            session = build()
            session.mount("https://", _Pinned(target.mark))
            return session

        # Thư viện tự mở lại phiên khi đứt, nên thay ở đây để lần mở nào cũng so vân tay.
        self.link.transport._build_session = pinned
        self.pool = RunspacePool(self.link, configuration_name=point, no_profile=True)
        try:
            self.pool.open()
        except Exception as error:
            self.link.close()
            raise SshProblem(_windows_problem(error)) from None

    def run(self, script):
        """Các dòng in ra, kèm việc lệnh có chạy hết mà không báo lỗi hay không."""
        shell = PowerShell(self.pool)
        shell.add_script(script)
        rows = self.invoke(shell)
        is_ok = shell.state == PSInvocationState.COMPLETED and not shell.had_errors
        # Lỗi của lệnh nằm ở luồng riêng, không có trong rows.
        return [str(row) for row in [*rows, *shell.streams.error]], is_ok

    @staticmethod
    def invoke(shell):
        try:
            return shell.invoke()
        except Exception as error:
            raise SshProblem(_windows_problem(error)) from None

    def close(self):
        try:
            self.pool.close()
        except Exception:
            # Máy chủ tự dọn phiên bỏ dở, không còn gì để làm.
            log.info("Đóng phiên WinRM không trọn vẹn")
        self.link.close()


def read_windows(target):
    session = Windows(target)
    try:
        rows, is_ok = session.run(WINDOWS_SCRIPT)
    finally:
        session.close()
    if not is_ok or not rows:
        raise SshProblem("Máy chủ không chạy hết phần đọc cài đặt")
    return "# Cài đặt bảo mật của Windows Server\n" + "\n".join(rows) + "\n"


def _windows_problem(error):
    """Nội dung lỗi của thư viện có thể kèm gói tin nên chỉ lấy loại lỗi."""
    name = type(error).__name__
    if name == "AuthenticationError" or isinstance(error, SpnegoError):
        return REFUSED
    if isinstance(error, requests.exceptions.SSLError):
        return "Chứng chỉ khác vân tay đã khai báo nên chưa gửi mật khẩu"
    if isinstance(error, requests.exceptions.RequestException | OSError):
        return f"Mất kết nối WinRM giữa chừng ({name})"
    if isinstance(error, WinRMError):
        return f"WinRM từ chối ({name}). Tài khoản cần nằm trong nhóm Remote Management Users"
    return f"Không đọc được qua WinRM ({name})"


# ESXi.

ESXI_OPTIONS = (
    "Security.AccountLockFailures",
    "Security.AccountUnlockTime",
    "UserVars.ESXiShellInteractiveTimeOut",
    "UserVars.ESXiShellTimeOut",
    "UserVars.DcuiTimeOut",
    "Syslog.global.logHost",
)
ESXI_SERVICES = ("TSM", "TSM-SSH", "slpd", "ntpd", "ptpd")


def read_esxi(target):
    proof = certificate(target.address, target.port, target.mark)
    try:
        link = SmartConnect(
            host=target.address,
            port=target.port,
            user=target.username,
            pwd=target.password,
            serverPemCert=proof,
            httpConnectionTimeout=READ_SECONDS,
        )
    except vim.fault.InvalidLogin:
        raise SshProblem(REFUSED) from None
    except vim.fault.NoPermission:
        raise SshProblem(
            "Tài khoản chưa có vai trò Read-only trên máy này, hoặc máy đang bật Lockdown Mode"
        ) from None
    except (vmodl.MethodFault, OSError, ValueError) as error:
        raise SshProblem(f"Không đăng nhập được vSphere API ({type(error).__name__})") from None
    try:
        return _esxi_text(link)
    except (vmodl.MethodFault, OSError, AttributeError) as error:
        raise SshProblem(f"Không đọc được cài đặt ESXi ({type(error).__name__})") from None
    finally:
        Disconnect(link)


def _esxi_text(link):
    content = link.RetrieveContent()
    if content.about.apiType != "HostAgent":
        raise SshProblem("Đây là vCenter. Khai báo tài khoản đọc trên từng máy ESXi")
    view = content.viewManager.CreateContainerView(content.rootFolder, [vim.HostSystem], True)
    host = view.view[0]
    rows = [("ban-esxi", content.about.fullName)]
    rows.append(("quan-ly-boi-vcenter", "co" if host.summary.managementServerIp else "khong"))
    rows.append(("lockdown", host.config.lockdownMode or "khong-doc-duoc"))
    options = {}
    for name in ESXI_OPTIONS:
        try:
            options[name] = host.configManager.advancedOption.QueryOptions(name)[0].value
        except (vmodl.MethodFault, IndexError):
            options[name] = "khong-doc-duoc"
    rows += [(name, "" if value is None else value) for name, value in options.items()]
    services = {service.key: service for service in host.config.service.service}
    for name in ESXI_SERVICES:
        if service := services.get(name):
            rows.append((f"dich-vu-{name}", "chay" if service.running else "dung"))
            rows.append((f"dich-vu-{name}-tu-bat", service.policy))
    clock = host.config.dateTimeInfo and host.config.dateTimeInfo.ntpConfig
    rows += [("may-chu-gio", server) for server in (clock.server if clock else [])]
    lines = [f"{name} = {' '.join(str(value).split())}" for name, value in rows]
    return "# Cài đặt bảo mật của ESXi\n" + "\n".join(lines) + "\n"
