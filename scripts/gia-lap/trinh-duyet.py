"""Mở trình duyệt riêng bằng đúng code của cong: tới được nơi đã khai báo, mọi nơi khác bị từ chối."""

import asyncio
import os

from connect import web

HOST, PORT = os.environ["NOI_DEN"].split(":")
place = HOST, int(PORT)
wrong, reached, refused = [], [], []


class Watched(web.Browser):
    async def _tunnel(self, message):
        wanted = message["host"], message["port"]
        (reached if wanted == place else refused).append(wanted)
        await super()._tunnel(message)


async def visit(url, wait):
    browser = Watched(*place)
    await browser.open(url, "", (1024, 768))
    serving = asyncio.create_task(browser.serve())
    reader, writer = await browser.screen()
    if await reader.readexactly(12) != b"RFB 003.008\n":
        wrong.append("màn hình")
    for _ in range(40):
        await asyncio.sleep(0.5)
        if wait():
            break
    writer.close()
    browser.close()
    serving.cancel()


async def main():
    await visit(f"http://{HOST}:{PORT}/", lambda: reached)
    if not reached:
        wrong.append("không tới được thiết bị")
    # Chờ container cũ thoát hẳn rồi mới mở phiên sau, giống người dùng mở lại.
    reached.clear()
    other = f"{HOST}:{int(PORT) + 1}"
    await visit(f"http://{other}/", lambda: (HOST, int(PORT) + 1) in refused)
    if reached or (HOST, int(PORT) + 1) not in refused:
        wrong.append("không chặn nơi khác")


asyncio.run(main())
print("DUNG" if not wrong else f"SAI {wrong}")
