# Backlog EveSystem

Lập ngày 23/12/2026, sau khi nghiệm thu v0.1.0. Trạng thái từng việc xem ở [Bảng tiến độ](https://claude.ai/artifact/NK4hQdJcV4nsMdLtjVuFUZ).

Thứ tự do BA đề xuất. Phiên bản nào bắt đầu thì chốt lại phạm vi, thứ tự của phiên bản đó cùng anh Trung ở bước chốt yêu cầu.

Mức ưu tiên:

- **P1**: thiếu thì phiên bản không dùng được.
- **P2**: nên có trong phiên bản.
- **P3**: để sau được nếu thiếu thời gian.

## v0.1.1 Giám sát, cảnh báo

Danh sách đầy đủ nằm trong [yêu cầu v0.1.1](https://claude.ai/artifact/GrA9mssbDPsU1ALpo7NKDw), anh Trung chốt ngày 23/12/2026.

| STT | Mức | Việc | Vì sao xếp ở đây |
| --- | --- | --- | --- |
| 1 | P1 | Thu số liệu thiết bị bằng Prometheus, chỉ đọc | Mọi biểu đồ, cảnh báo đều cần số liệu này |
| 2 | P1 | Cảnh báo tự động, gộp tin trùng, phân mức độ | Mục tiêu chính của phiên bản |
| 3 | P1 | Gửi cảnh báo qua Zalo Bot hoặc Telegram, kèm email | Cảnh báo chỉ có ích khi tới được điện thoại |
| 4 | P1 | Báo khi chính EveSystem ngừng chạy | Hệ thống giám sát bị dừng thì mọi cảnh báo khác đều mất |
| 5 | P1 | Dashboard đổi được vị trí, kích thước biểu đồ | Anh Trung yêu cầu từ đầu |
| 6 | P2 | Cửa sổ bảo trì | Tránh tin báo giả khi đang bảo trì có kế hoạch |
| 7 | P2 | Theo dõi kết quả backup | Phát hiện sớm job lỗi của Active Backup for Business |
| 8 | P2 | Cảnh báo khi đăng nhập sai nhiều lần | Dùng lại kênh gửi ở việc số 3 |
| 9 | P2 | Tìm kiếm không dấu | Nhỏ, độc lập, giúp tra cứu nhanh hơn |
| 10 | P3 | Tự gửi báo cáo tháng qua email | Đang tải được báo cáo bằng tay |
| 11 | P3 | Dự báo dung lượng ổ đĩa, datastore | Cần vài tuần số liệu mới dự báo được |

## v0.1.2 Sơ đồ, kết nối nhanh

Danh sách đầy đủ nằm trong [yêu cầu v0.1.2](https://claude.ai/artifact/5NBFi6RZBWmU8qHC8MG5Rs), anh Trung chốt ngày 24/12/2026. Thứ tự dưới đây theo [kế hoạch kỹ thuật v0.1.2](https://claude.ai/artifact/MJeSZxRCLJitSospNzYhvU), anh Trung duyệt ngày 24/12/2026. Đã làm xong, gộp vào `main` ngày 24/12/2026.

| STT | Mức | Việc | Vì sao xếp ở đây |
| --- | --- | --- | --- |
| 1 | P2 | Vị trí lắp đặt, tủ rack, module gắn kèm (F42) | Sơ đồ, tem QR đều lấy thông tin từ hồ sơ thiết bị |
| 2 | P2 | Quản lý IP, VLAN (F34) | Tránh trùng IP, bổ sung thông tin cho sơ đồ |
| 3 | P3 | Kho vật tư, bàn giao thiết bị (F37) | Tiện lợi, không chặn việc khác |
| 4 | P3 | Tem QR in bằng máy in nhãn (F36) | Tiện lợi, không chặn việc khác |
| 5 | P1 | Sơ đồ mạng, liên địa điểm, máy chủ, vùng an ninh, tủ rack (F33) | Mục tiêu chính của phiên bản |
| 6 | P2 | Tên miền nội bộ, xác minh bằng Face ID, vân tay (F43) | Cần xong trước khi mở phiên kết nối |
| 7 | P1 | Kho mật khẩu thiết bị OpenBao (F38) | Phải có trước khi kết nối, sao lưu cấu hình |
| 8 | P1 | Kết nối nhanh SSH, RDP qua trình duyệt (F39) | Mục tiêu chính của phiên bản. SSH làm trước, RDP làm sau cùng |
| 9 | P2 | Sao lưu cấu hình thiết bị, so sánh khác biệt (F40) | Cần kho mật khẩu ở việc số 7 |
| 10 | P3 | So IP đã khai báo với bảng ARP (F44) | Dùng chung lớp đăng nhập thiết bị ở việc số 9 |
| 11 | P2 | Quản lý thay đổi (F41) | Dùng bản sao lưu ở việc số 9 để rollback |
| 12 | P2 | Menu mới, ảnh đại diện, mã phiên bản (F45) | Đã làm ngày 24/12/2026 theo yêu cầu của anh Trung, QA, Security đạt |

## v0.1.3 Tự động hoá, bảo mật

| STT | Mức | Việc | Vì sao xếp ở đây |
| --- | --- | --- | --- |
| 1 | P1 | Chạy lệnh theo đề xuất, theo kịch bản đã phê duyệt, có nút dừng khẩn cấp | Mục tiêu chính, rủi ro cao nhất nên cần nhiều thời gian kiểm thử |
| 2 | P1 | Quét lỗ hổng, kiểm tra cấu hình trong dải mạng đã khai báo | Mục tiêu chính của phiên bản |
| 3 | P1 | Trợ lý AI, che thông tin nhạy cảm | Đề xuất lệnh cho việc số 1 |
| 4 | P2 | Theo dõi bản vá, firmware, ngày hết hỗ trợ | Bổ sung cho kết quả quét |
| 5 | P2 | Kiểm tra sức khoẻ Active Directory | Độc lập với các việc khác |
| 6 | P3 | Nhật ký tập trung với Graylog | Chỉ làm khi máy đủ RAM |
| 7 | P3 | AI gợi ý bố trí lại sơ đồ | Cần sơ đồ của v0.1.2, phần kết nối AI ở việc số 3 |

## v0.1.4 Sửa lỗi, bổ sung chức năng

Anh Trung chia lại ngày 24/12/2026: v0.1.4 sửa lỗi, xử lý phát sinh, thêm chức năng. Nghiệm thu tổng thể chuyển sang v0.1.5. Chi tiết ở [danh sách việc](https://claude.ai/artifact/7mQwUk9mgEdW2iFi8QcsTe), [yêu cầu F501 tới F515](https://claude.ai/artifact/K1Fsrbn7N2GToF1KpGqmCk).

| STT | Mức | Việc | Trạng thái |
| --- | --- | --- | --- |
| 1 | P1 | Sửa lỗi tồn từ các bản trước | Xong |
| 2 | P1 | Backup trước, sau mọi thay đổi, mở khẩn cấp, trang Backup thiết bị (F501, F504, F508) | Xong |
| 3 | P1 | Nghe nhật ký để backup khi sửa thẳng, nhật ký thay đổi, hỏi lý do (F502, F503, F505, F506) | Xong |
| 4 | P1 | File khôi phục, bản cứu hộ, chép ra Synology, Google Drive (F507, F512 tới F514) | Xong |
| 5 | P2 | Hoàn tác, Safe Mode, khôi phục nguyên thiết bị (F509 tới F511) | Xong với MikroTik, hãng khác có hướng dẫn |
| 6 | P2 | Mở trang quản trị trong EveSystem (F515) | Xong |
| 7 | P2 | Chấm câu trả lời của AI thật | Chờ anh Trung đăng nhập ChatGPT |

## v0.1.5, v0.1.6

Đã xong phần của Claude ngày 25/12/2026, xem STATUS.md.

## v0.1.7 Số liệu mới, màn hình lớn

Anh Trung chuyển từ v0.1.6 sang ngày 25/12/2026.

| Việc |
| --- |
| Thu thêm chất lượng Internet, UPS, Active Directory, DHCP |
| Phát hiện lưu lượng lạ, dùng chung ô Cảnh báo, hộp tự hiện của v0.1.6 |
| Trang chỉ xem cho màn hình lớn, chạy 24/24 |

Đã xong ngày 25/12/2026, xem STATUS.md.

## v0.1.8 Sửa đổi bổ sung, nghiệm thu tổng thể

| Việc | Ghi chú |
| --- | --- |
| Bước "không giữ file đã bị thay ở nơi chép" của `scripts/chay-thu.sh` không ổn định (QA-46, Low) | Trượt một lần trên GitHub, chạy lại đạt. Chưa rõ do bài thử hay do phần chép |
| Duyệt kế hoạch chuyển sang hệ thống thật | Anh Trung |
| Nghiệm thu tổng thể | Anh Trung |

## Sau nghiệm thu tổng thể: việc cần máy của anh Trung

| Việc | Anh Trung chuẩn bị |
| --- | --- |
| Cài Greenbone Community Edition chính thức, nối vào EveSystem | Một VM riêng, tối thiểu 2 CPU, 4 GB RAM, 20 GB đĩa (nên 4 CPU, 8 GB RAM, 60 GB đĩa) |
| Khôi phục EveSystem từ backup trên một VM mới | Một VM Ubuntu 24.04 trống, khoá backup, khoá mở kho mật khẩu |
| Cảnh báo khi switch Cisco, Aruba, Ruijie có thay đổi chưa lưu (`write memory`) | Mỗi hãng một thiết bị thật để xem lệnh so sánh của từng dòng máy |

## Sau nghiệm thu tổng thể: thử backup thiết bị của v0.1.4

| Việc | Anh Trung chuẩn bị |
| --- | --- |
| Backup, tin đăng nhập, khôi phục trên FortiGate, Cisco, Aruba, Ruijie thật | Mỗi hãng một thiết bị không dùng cho công việc, tài khoản backup |
| Chép ra Synology thật | Thư mục, tài khoản riêng trên NAS |
| Chép ra Google Drive thật | Project trên Google Cloud, khoảng 10 phút |
| SSH, Remote Desktop, Face ID, tem QR của v0.1.2 | FortiGate, Cisco, Aruba, Ruijie, UniFi, Windows Server, điện thoại, máy in nhãn |

## Sau nghiệm thu tổng thể: thử v0.1.1 trên hệ thống thật

Các phần này mới đạt trên hệ thống giả lập. Anh Trung chọn thử sau khi nghiệm thu tổng thể.

| Việc | Anh Trung chuẩn bị |
| --- | --- |
| Gửi cảnh báo thật | Zalo Bot hoặc Telegram, App Password của Gmail |
| Báo khi EveSystem ngừng chạy | Tài khoản Healthchecks.io |
| Đối chiếu số liệu với trang quản trị của thiết bị | 5 tới 10 thiết bị (hãng, model, firmware), SNMP chỉ đọc, VM chuyển sang mạng Bridged |
| Theo dõi Windows Server | Một máy Windows Server để cài thử agent |
| Kết quả Active Backup for Business | Khoảng 15 phút thử webhook trên NAS |

## Sau nghiệm thu tổng thể: thử v0.1.7 trên hệ thống thật

| Việc | Anh Trung chuẩn bị |
| --- | --- |
| Hai màn hình giám sát ở chế độ Edge kiosk, trình duyệt Smart TV | Máy Windows nối hai màn hình, TV đời 2023 trở lên |
| Số liệu DHCP, Active Directory, bộ cài agent mới | Một Windows Server, cài lại agent |
| Số liệu UPS | UPS có card mạng hoặc cắm USB vào Synology |
| Tìm máy gây lưu lượng lạ | FortiGate đã bật ghi nhật ký forward traffic |
| Speed test so với gói cước | Đường Internet của công ty |
| Claude Code, ChatGPT, API key | Tài khoản thật |
| Mẫu báo cáo Word, Excel | File mẫu của công ty |
| Đánh giá hệ thống | Thiết bị, đường nối khai đủ trên sơ đồ |

## Bảo trì, theo dõi định kỳ

| Hạn | Việc |
| --- | --- |
| Khi có bản 13.1.0 | Nâng Pillow, bỏ dòng bỏ qua CVE-2026-137940 trong `scripts/kiem-tra.sh` |
| Trước 31/03/2027 | Nâng Caddy, restic lên bản đã vá, rà lại `.trivyignore.yaml` |
| Mỗi tháng | Dựng lại image `trinh-duyet` để lấy bản vá Chromium |
| Khi chạy trên hệ thống thật | Chuyển kho backup sang Synology, đổi VM sang mạng Bridged |
| Khi VM có dữ liệu thật | Thử khôi phục lại, đối chiếu ảnh đính kèm |

## Tạm dừng

- Ticket kèm SLA (F35). Anh Trung tạm dừng, khi nào cần thì báo làm lại.

## Chưa xếp phiên bản

- Theo dõi backup của Veeam.
- Gửi email bằng Microsoft 365, mail server.
- Theo dõi Microsoft 365, Entra ID.
- Đăng nhập EveSystem bằng Entra ID.
- Trợ lý AI: nối repository GitHub, chọn thư mục làm việc, tạo ảnh, ba phần có trong EveBrain mà v0.1.7 chưa làm.
- Trò chuyện: nói vào micro. Trình duyệt gửi tiếng nói ra máy chủ của Google hoặc Microsoft nên cần cách nhận dạng ngay trong EveSystem.
- Hiển thị: đổi ngôn ngữ, định dạng ngày giờ, múi giờ.
- Grafana, chỉ cài khi cần phân tích số liệu sâu.
