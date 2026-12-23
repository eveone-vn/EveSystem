"""Docker chạy file này để biết ứng dụng web còn phục vụ được không."""

import http.client
import os
import sys

connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=8)
connection.request(
    "GET", "/healthz", headers={"Host": os.environ["EVE_HOST"], "X-Forwarded-Proto": "https"}
)
sys.exit(0 if connection.getresponse().status == 200 else 1)
