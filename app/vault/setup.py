"""Đặt quyền cho từng container trong OpenBao. Container kho-cau-hinh chạy mỗi lần cập nhật.

python -m vault.setup          đặt lại quyền, tài khoản của từng phần
python -m vault.setup nap      nạp bản chụp kho từ bàn phím, scripts/khoi-phuc.sh gọi
"""

import os
import sys
import time
from base64 import b64encode

from .client import MOUNT, Client, VaultProblem

KEPT_VERSIONS = 5
POLICIES = {
    # Trang web chỉ ghi, xoá. Trang web bị chiếm quyền cũng không đọc được mật khẩu nào.
    "web": f"""
path "{MOUNT}/data/snmp/*" {{ capabilities = ["create", "update"] }}
path "{MOUNT}/data/thiet-bi/*" {{ capabilities = ["create", "update"] }}
path "{MOUNT}/metadata/snmp/*" {{ capabilities = ["delete"] }}
path "{MOUNT}/metadata/thiet-bi/*" {{ capabilities = ["delete"] }}
""",
    # Đọc mật khẩu SNMP cho snmp_exporter, chuyển mật khẩu SNMP cũ vào kho.
    "canh-bao": f"""
path "{MOUNT}/data/snmp/*" {{ capabilities = ["create", "update", "read"] }}
""",
    # Nơi duy nhất đọc được mọi mật khẩu thiết bị. Không ghi, không xoá được.
    "cong": f"""
path "{MOUNT}/data/*" {{ capabilities = ["read"] }}
""",
    # Đọc cấu hình mỗi đêm. Dấu + là mã thiết bị, chỉ mở nhánh read, không thấy tài khoản quản trị.
    "doc": f"""
path "{MOUNT}/data/thiet-bi/+/read/*" {{ capabilities = ["read"] }}
path "{MOUNT}/data/he-thong/khoa-file" {{ capabilities = ["read"] }}
""",
    # Chỉ lấy bản chụp đã mã hoá, không đọc được mục nào.
    "backup": """
path "sys/storage/raft/snapshot" { capabilities = ["read"] }
""",
}


def wait_until_open(client, seconds=60):
    """Mã 200 là kho đã mở khoá, đang phục vụ."""
    until = time.monotonic() + seconds
    while True:
        try:
            if client.send("GET", "sys/health")[0] == 200:
                return
        except VaultProblem:
            pass
        if time.monotonic() > until:
            raise VaultProblem("Kho mật khẩu chưa mở khoá được, kiểm tra BAO_SEAL_KEY")
        time.sleep(0.5)


def set_secret(client, role, secret):
    """Mật khẩu của role đổi thì huỷ mọi mật khẩu cũ. Đang đúng thì giữ nguyên."""
    base = f"auth/approle/role/{role}"
    status, answer = client.call(
        "POST", f"{base}/secret-id/lookup", {"secret_id": secret}, allow=(400, 404)
    )
    if status == 200 and answer.get("data"):
        return
    status, answer = client.call("LIST", f"{base}/secret-id", allow=(404,))
    for accessor in answer["data"]["keys"] if status == 200 else ():
        client.call("POST", f"{base}/secret-id-accessor/destroy", {"secret_id_accessor": accessor})
    client.call("POST", f"{base}/custom-secret-id", {"secret_id": secret})


def apply(client, secrets):
    status, answer = client.call("GET", "sys/mounts")
    if f"{MOUNT}/" not in answer["data"]:
        client.call("POST", f"sys/mounts/{MOUNT}", {"type": "kv", "options": {"version": "2"}})
    # Kho vừa tạo cần một lát mới nhận cấu hình.
    for _ in range(20):
        status, _ = client.call(
            "POST", f"{MOUNT}/config", {"max_versions": KEPT_VERSIONS}, allow=(400,)
        )
        if status != 400:
            break
        time.sleep(0.5)
    for role, policy in POLICIES.items():
        client.call("POST", f"sys/policies/acl/{role}", {"policy": policy})
        settings = {
            "role_id": role,
            "token_policies": [role],
            "token_no_default_policy": True,
            "token_ttl": "10m",
            "token_max_ttl": "10m",
        }
        client.call("POST", f"auth/approle/role/{role}", settings)
        set_secret(client, role, secrets[role])


def make_file_key(client):
    """Khoá mã hoá bản ghi phiên. Đã có thì giữ nguyên, không đọc ra."""
    key = b64encode(os.urandom(32)).decode()
    client.put("he-thong/khoa-file", key, only_new=True)


def main(arguments):
    client = Client(os.environ["VAULT_URL"], "cau-hinh", os.environ["BAO_SETUP_SECRET"])
    secrets = {
        role: os.environ[f"BAO_{role.replace('-', '_').upper()}_SECRET"] for role in POLICIES
    }
    wait_until_open(client)
    if arguments == ["nap"]:
        client.call("POST", "sys/storage/raft/snapshot-force", sys.stdin.buffer.read())
        client.renew_at = 0
        time.sleep(1)
        wait_until_open(client)
    apply(client, secrets)
    make_file_key(client)
    print("Đã đặt quyền cho kho mật khẩu")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except VaultProblem as problem:
        sys.exit(f"LỖI: {problem}")
