"""Thử đúng tài khoản kho của container đang chạy: việc nào được, việc nào bị từ chối."""

import os

from vault.client import MOUNT, VaultProblem, vault

READ, ADMIN = "thiet-bi/0/read/thu", "thiet-bi/0/admin/thu"
# Đường dẫn mẫu, việc phải làm được. Không có trong danh sách thì phải bị từ chối.
ALLOWED = {
    "web": {f"{name} {path}" for name in ("put", "drop") for path in ("snmp/thu", READ, ADMIN)},
    "canh-bao": {"put snmp/thu", "get snmp/thu"},
    "cong": {"get snmp/thu", f"get {READ}", f"get {ADMIN}", "get he-thong/thu"},
    "doc": {f"get {READ}"},
    "chay": {f"get {READ}"},
    "chep-nas": set(),
    "chep-drive": set(),
}
role = os.environ["VAULT_ROLE"]
wrong = []
for path in ("snmp/thu", READ, ADMIN, "he-thong/thu"):
    for name in ("put", "get", "drop"):
        step = f"{name} {path}"
        try:
            getattr(vault(), name)(path, *(["thu-quyen"] if name == "put" else []))
            passed = True
        except VaultProblem:
            passed = False
        if passed != (step in ALLOWED[role]):
            wrong.append(step)
# Hai nơi chép ra ngoài: mỗi nơi chỉ đọc được mật khẩu của mình, không đọc được mật khẩu mở bản cứu hộ.
others = {"chep-nas": ("he-thong/chep-drive", "he-thong/ma-google"), "chep-drive": ("he-thong/chep-nas",)}
for path in (*others.get(role, ()), "he-thong/cuu-ho") if role in others else ():
    try:
        vault().get(path)
        wrong.append(f"get {path}")
    except VaultProblem:
        pass
for path in ("sys/policies/acl/web", "auth/approle/role/cong", "sys/storage/raft/snapshot"):
    try:
        vault().call("GET", path)
        wrong.append(path)
    except VaultProblem:
        pass
# Phiếu lấy mật khẩu quản trị: chỉ cong tạo được, phiếu không mở được mục nào của kho.
try:
    ticket = vault().new_ticket(60)
    passed = True
    vault().ticket_put(ticket, "thu", "x")
    if vault().ticket_get(ticket, "thu") != "x":
        wrong.append("phiếu không đọc lại được")
    if vault().send("GET", f"{MOUNT}/data/{READ}", token=ticket)[0] != 403:
        wrong.append("phiếu đọc được kho")
    vault().ticket_drop(ticket)
    if vault().ticket_get(ticket, "thu") is not None:
        wrong.append("phiếu huỷ rồi vẫn đọc được")
except VaultProblem:
    passed = False
if passed != (role == "cong"):
    wrong.append("tạo phiếu")
print("DUNG" if not wrong else f"SAI {role}: {wrong}")
