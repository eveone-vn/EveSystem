"""Gọi rclone. Khai báo nơi chép đi qua biến môi trường nên không có file nào chứa mật khẩu."""

import json
import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("eve.rescue")
# Docker xem file này để biết container còn làm việc, một lần chép có thể mất vài giờ.
HEARTBEAT = "/tmp/chep_ra_ngoai"  # noqa: S108 (thư mục riêng của container)
PROGRAM = "/usr/local/bin/rclone"
SHORT = 120
LONG = 6 * 3600
# Tên nơi chép trong rclone.
AT = "NOI"
# Mẫu trong lỗi của rclone, câu giải thích cho người dùng.
KNOWN = (
    ("invalid_grant", "Google đã huỷ kết nối, bấm Kết nối lại"),
    ("invalid_client", "Google không nhận Client ID, Client secret này"),
    ("storageQuotaExceeded", "Google Drive hết dung lượng"),
    ("accessNotConfigured", "Chưa bật Google Drive API trong Google Cloud"),
    ("knownhosts", "Khoá máy chủ SSH đã đổi"),
    ("unable to authenticate", "Synology không nhận tài khoản, mật khẩu này"),
    ("no space left", "Nơi chép hết dung lượng"),
    ("quota", "Nơi chép hết dung lượng"),
    ("permission denied", "Tài khoản không có quyền ghi vào thư mục này"),
    ("directory not found", "Không thấy thư mục đã khai"),
    ("connection refused", "Nơi chép từ chối kết nối, kiểm tra SFTP đã bật chưa"),
    ("i/o timeout", "Nơi chép không trả lời"),
    ("no such host", "Không tìm thấy địa chỉ này"),
)


class CopyProblem(Exception):
    """Nội dung hiện thẳng cho người dùng, không có mật khẩu."""


@dataclass
class Result:
    files: int = 0
    size: int = 0
    out: str = ""


def pulse():
    Path(HEARTBEAT).touch()


def explain(text):
    low = text.lower()
    return next((words for sign, words in KNOWN if sign.lower() in low), "")


def _run(arguments, settings, seconds, text=None):
    environ = {
        "HOME": "/tmp",  # noqa: S108 (thư mục riêng của container)
        "PATH": "/usr/bin:/bin",
        "RCLONE_CONFIG": "",
        **{key: value for key, value in os.environ.items() if key in ("RCLONE_CA_CERT", "TZ")},
        **{f"RCLONE_CONFIG_{AT}_{key}": value for key, value in settings.items()},
    }
    try:
        process = subprocess.Popen(  # noqa: S603 (chương trình cố định, không qua shell)
            [PROGRAM, *arguments],
            env=environ,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        raise CopyProblem("Không chạy được rclone trong container") from None
    until = time.monotonic() + seconds
    while True:
        try:
            out, said = process.communicate(text, timeout=20)
            return process.returncode, out, said
        except subprocess.TimeoutExpired:
            pulse()
            if time.monotonic() > until:
                process.kill()
                process.communicate()
                raise CopyProblem(
                    "Chép quá lâu nên đã dừng, lần sau chép tiếp phần còn lại"
                ) from None


def obscure(password):
    """Kiểu viết mật khẩu mà rclone đòi, không phải mã hoá."""
    code, out, _ = _run(["obscure", "-"], {}, 10, password)
    if code:
        raise CopyProblem("Mật khẩu này có ký tự rclone không nhận")
    return out.strip()


def call(arguments, settings, seconds=LONG):
    """Chạy xong trả về số file, dung lượng đã chép, chữ in ra. Lỗi thì ném CopyProblem."""
    options = ["--use-json-log", "--stats", "24h", "--stats-log-level", "NOTICE"]
    options += ["--retries", "3", "--low-level-retries", "5", "--contimeout", "20s"]
    code, out, said_all = _run([*arguments, *options], settings, seconds)
    result, said = Result(out=out), []
    for line in said_all.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            said.append(line)
            continue
        if stats := row.get("stats"):
            result = Result(stats.get("transfers", 0), stats.get("bytes", 0), out)
        elif row.get("level") in ("error", "critical", "fatal"):
            said.append(re.sub(r"\s+", " ", str(row.get("msg", ""))))
    if code:
        text = " ".join(said)
        log.error("rclone %s lỗi %s: %s", arguments[0], code, text[:1000])
        raise CopyProblem(explain(text) or f"Chép không được, rclone báo lỗi {code}")
    return result


def there(path):
    return f"{AT}:{path}"
