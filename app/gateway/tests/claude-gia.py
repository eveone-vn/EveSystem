#!/usr/bin/env python3
"""Đóng vai chương trình claude: nói đúng khuôn mà bản 2.1.358 in ra."""

import json
import os
import sys
from pathlib import Path

LINK = "https://claude.com/cai/oauth/authorize?code=true&state=abc"


def say(**row):
    print(json.dumps(row), flush=True)


def event(kind, **more):
    say(type="stream_event", event={"type": kind} | more)


if sys.argv[1:] == ["setup-token"]:
    print(f"\x1b[2J\x1b]8;;{LINK}\x07Bấm vào đây\x1b]8;;\x07", flush=True)
    code = input()
    if code == "ma-dung-123":
        print("\x1b[32msk-ant-oat01-" + "t" * 40 + "\x1b[0m\nStore this token", flush=True)
    else:
        print("OAuth error: Invalid code", flush=True)
        input()
    sys.exit()

asked = json.loads(sys.stdin.readline())["message"]["content"][-1]["text"]
seen = {"argv": sys.argv[1:], "env": dict(os.environ), "asked": asked}
Path(os.environ["LANG"]).write_text(json.dumps(seen))
if "HẾT LƯỢT" in asked:
    say(type="rate_limit_event", rate_limit_info={"status": "rejected", "resetsAt": 1900000000})
elif "SAI MÃ" in asked:
    say(type="assistant", message={"content": []}, error="authentication_failed")
elif "IM LẶNG" in asked:
    sys.exit(1)
else:
    event("message_start", message={"usage": {"input_tokens": 4, "cache_read_input_tokens": 7}})
    event("content_block_delta", index=0, delta={"type": "text_delta", "text": "Để em xem"})
    stop = "end_turn"
    if "TÌM" in asked:
        stop = "tool_use"
        for at, name in ((1, "mcp__eve__tim"), (2, "Bash")):
            block = {"type": "tool_use", "id": f"t{at}", "name": name}
            event("content_block_start", index=at, content_block=block)
            piece = {"type": "input_json_delta", "partial_json": '{"cau": "VPN"}'}
            event("content_block_delta", index=at, delta=piece)
    event("message_delta", delta={"stop_reason": stop}, usage={"output_tokens": 9})
    event("message_stop")
