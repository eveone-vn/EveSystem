"""Thử đúng tài khoản kho của container đang chạy: việc nào được, việc nào bị từ chối."""

import os

from vault.client import VaultProblem, vault

# Đường dẫn mẫu, việc phải làm được. Không có trong danh sách thì phải bị từ chối.
ALLOWED = {
    "web": {"put snmp/thu", "put thiet-bi/thu", "drop snmp/thu", "drop thiet-bi/thu"},
    "canh-bao": {"put snmp/thu", "get snmp/thu"},
    "cong": {"get snmp/thu", "get thiet-bi/thu", "get he-thong/thu"},
}
role = os.environ["VAULT_ROLE"]
wrong = []
for path in ("snmp/thu", "thiet-bi/thu", "he-thong/thu"):
    for name in ("put", "get", "drop"):
        step = f"{name} {path}"
        try:
            getattr(vault(), name)(path, *(["thu-quyen"] if name == "put" else []))
            passed = True
        except VaultProblem:
            passed = False
        if passed != (step in ALLOWED[role]):
            wrong.append(step)
for path in ("sys/policies/acl/web", "auth/approle/role/cong", "sys/storage/raft/snapshot"):
    try:
        vault().call("GET", path)
        wrong.append(path)
    except VaultProblem:
        pass
print("DUNG" if not wrong else f"SAI {role}: {wrong}")
