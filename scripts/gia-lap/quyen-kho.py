"""Thử đúng tài khoản kho của container đang chạy: việc nào được, việc nào bị từ chối."""

import os

from vault.client import MOUNT, VaultProblem, vault

READ, ADMIN = "thiet-bi/0/read/thu", "thiet-bi/0/admin/thu"
# Đường dẫn mẫu, việc phải làm được. Không có trong danh sách thì phải bị từ chối.
ALLOWED = {
    "web": {f"{name} {path}" for name in ("put", "drop") for path in ("snmp/thu", READ, ADMIN)},
    "canh-bao": {"put snmp/thu", "get snmp/thu"},
    "cong": {"get snmp/thu", f"get {READ}", f"get {ADMIN}"},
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
# Bí mật của chính EveSystem: mỗi container chỉ đọc được đúng những mục nó cần.
SYSTEM = {
    "cong": {"khoa-file", "khoa-quyen"},
    "doc": {"khoa-file", "cuu-ho"},
    "chay": {"khoa-quyen"},
    "chep-nas": {"chep-nas"},
    "chep-drive": {"chep-drive", "ma-google"},
}
for name in ("khoa-file", "khoa-quyen", "cuu-ho", "chep-nas", "chep-drive", "ma-google"):
    try:
        vault().get(f"he-thong/{name}")
        passed = True
    except VaultProblem:
        passed = False
    if passed != (name in SYSTEM.get(role, ())):
        wrong.append(f"get he-thong/{name}")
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
