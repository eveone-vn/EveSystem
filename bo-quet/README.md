# Bộ quét

© 2026 Ngô Thành Trung (Trung NT).

Chương trình nhỏ nhận lệnh qua HTTP, chạy `nmap` hoặc giao việc cho Greenbone, trả lại kết quả dạng JSON. EveSystem dùng nó để quét thiết bị trong dải mạng đã khai báo.

## Giấy phép

Mọi thứ trong thư mục này theo Nmap Public Source License 0.95, xem [LICENSE](LICENSE). Giấy phép của EveSystem ở thư mục gốc không áp dụng cho thư mục này.

Vì sao: Nmap coi phần mềm viết riêng để chạy `nmap` rồi đọc kết quả là sản phẩm phái sinh của Nmap.

Everything in this directory is licensed under the Nmap Public Source License Version 0.95, see [LICENSE](LICENSE). The license in the repository root does not apply here.

## Độc lập với phần còn lại

- Không import code của EveSystem, EveSystem cũng không import code ở đây. Hai bên chỉ gọi nhau qua mạng, cổng 8091.
- Không dùng thư viện Python ngoài. Image có thêm `nmap`, `nftables` lấy từ kho gói của Debian.
- Có bài thử, cấu hình kiểm tra code riêng: `python -m unittest discover -t . -s scanner` trong thư mục này.

## Đường gọi

| Đường | Việc |
| --- | --- |
| `GET /healthz` | Còn sống không |
| `POST /start` | Bắt đầu một lượt: tìm máy, xem cổng, quét sâu |
| `POST /state` | Hỏi tiến độ, lấy kết quả |
| `POST /stop` | Dừng |
| `POST /check` | Thử kết nối Greenbone |
