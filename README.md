# EveSystem

Ứng dụng web hỗ trợ System Admin: kế hoạch bảo trì, sổ việc, thiết bị, báo cáo. Chạy trong mạng nội bộ, không mở ra Internet.

Phiên bản mới nhất: xem [CHANGELOG.md](CHANGELOG.md). Tiến độ xem ở [STATUS.md](STATUS.md), quyết định đã chốt xem ở [DECISIONS.md](DECISIONS.md), việc sắp làm xem ở [BACKLOG.md](BACKLOG.md).

## Thành phần

| Container | Nhiệm vụ |
| --- | --- |
| caddy | Nhận HTTPS cổng 443, chỉ cho máy có IP riêng (LAN, VPN) |
| web | Ứng dụng Django |
| worker | Bộ chạy nền, cứ 10 phút tìm việc tới hạn, tự chạy bù sau khi tắt máy |
| postgres | Cơ sở dữ liệu |
| backup | Backup có mã hoá lúc 02:00 hằng ngày, lỡ giờ thì chạy bù |
| prometheus | Thu, lưu số liệu của thiết bị trong 90 ngày, tối đa 20 GB |
| nhat-ky | Nhận syslog của thiết bị qua cổng 514 (TCP, UDP) từ các mạng đã khai, giữ 365 ngày, tối đa 20 GB. Chỉ web tra cứu được |
| snmp_exporter | Đọc SNMP từ thiết bị |
| blackbox_exporter | Kiểm tra thiết bị còn kết nối hay không |
| canh-bao | Đưa danh sách thiết bị cho Prometheus, xét sự cố mỗi 15 giây |
| openbao | Kho mật khẩu thiết bị, tự mở khoá khi khởi động |
| cong | Cổng kết nối: phiên SSH, Remote Desktop, trang quản trị trong trình duyệt, nơi duy nhất đọc được mật khẩu quản trị trong kho |
| doc-cau-hinh | Đọc cấu hình, bảng ARP của thiết bị bằng tài khoản chỉ đọc, kiểm tra cấu hình bảo mật |
| theo-doi | Nghe nhật ký thiết bị, có người đăng nhập hoặc sửa cấu hình thì yêu cầu backup ngay, ghi nhật ký thay đổi |
| chep-nas | Chép bản cứu hộ, backup hằng ngày sang Synology bằng SFTP |
| chep-drive | Chép bản cứu hộ, backup hằng ngày lên Google Drive, không tới được mạng nội bộ |
| trinh-duyet | Chromium trong vùng riêng để mở trang quản trị của thiết bị, không có đường ra mạng, đóng là xoá hết |
| chay-lenh | Nơi duy nhất gửi lệnh theo kịch bản tới thiết bị. Tự kiểm tra lại chữ ký, quyền, từng dòng lệnh trước khi chạy |
| gui-tin | Gửi cảnh báo qua Zalo Bot, Telegram, Gmail, báo Healthchecks.io |
| tro-ly | Lấy câu hỏi AI đã bấm Gửi, chuyển cho cong-ai, ghi câu trả lời |
| bo-quet | Quét lỗ hổng bằng nmap trong dải mạng đã khai báo, giao việc cho Greenbone trên VM riêng khi quét sâu, chỉ gửi được tới IP nội bộ, không tới được cơ sở dữ liệu |
| cong-ai | Nơi duy nhất gọi hãng AI hoặc Ollama, giữ mã đăng nhập đã mã hoá, không tới được cơ sở dữ liệu |
| do-toc-do | Đo tốc độ Internet bằng LibreSpeed theo lịch, chỉ canh-bao gọi vào được, không có mật khẩu, không tới được mạng nội bộ |
| claude-code | Tắt sẵn. Chạy Claude Code bằng gói Claude của anh, chỉ cong-ai gọi vào được |

Container `khoi-tao`, `kho-cau-hinh` chỉ chạy lúc cài hoặc cập nhật rồi tự thoát.

## Tài liệu

- [Hướng dẫn sử dụng](docs/huong-dan-su-dung.md): từng chức năng, việc nên làm khi hệ thống còn trống.
- [Cài đặt, vận hành](docs/cai-dat-van-hanh.md): cài đặt chi tiết, backup, khôi phục, cập nhật, rollback, xử lý lỗi.
- [Tài khoản Domain Controller](docs/tai-khoan-dc.md): tạo tài khoản quyền vừa đủ để kiểm tra Active Directory, mở khoá người dùng. Chưa thử trên Windows Server thật.

## Cài đặt

Yêu cầu: Ubuntu Server 24.04, Docker Engine kèm Docker Compose.

```bash
scripts/tao-env.sh <tên miền nội bộ hoặc IP của VM>
docker compose up -d --build --wait
docker compose run --rm backup khoi-tao
docker compose exec web python manage.py tao_tai_khoan <tên đăng nhập>
```

- Lệnh 1 tạo file `.env` chứa mật khẩu ngẫu nhiên. File này chỉ nằm trên VM, không đưa lên GitHub.
- Lệnh 2 dựng, chạy hệ thống. Kiểm tra bằng `docker compose ps`, mọi container phải là `Up`.
- Lệnh 3 tạo kho backup, chỉ chạy một lần.
- Lệnh 4 tạo tài khoản quản trị, hỏi mật khẩu từ 12 ký tự. Lần đăng nhập đầu tiên sẽ hướng dẫn cài MFA rồi hiện 8 mã dự phòng.

> **Cảnh báo:** chép dòng `RESTIC_PASSWORD` trong `.env` cất ở nơi khác VM. Mất mật khẩu này thì không khôi phục được backup. Cất thêm khoá mở kho mật khẩu bằng `scripts/khoa-kho.sh hien`.

Thư mục backup mặc định nằm ngay trên VM nên chưa an toàn khi hỏng VM. Đổi sang ổ đĩa khác trước khi nhập dữ liệu thật, cách làm nằm trong [Cài đặt, vận hành](docs/cai-dat-van-hanh.md#đưa-kho-backup-ra-khỏi-vm).

## Bảo mật đăng nhập

- Mật khẩu băm bằng Argon2, bắt buộc MFA, mã dự phòng chỉ lưu dạng băm.
- Sai mật khẩu hoặc mã MFA 5 lần từ cùng một máy thì khoá 15 phút. Sai gộp từ nhiều máy lạ cũng bị khoá.
- Nhân viên chỉ thấy chức năng, chi nhánh được giao. PostgreSQL tự chặn dữ liệu của chi nhánh khác (Row Level Security).
- Phiên đăng nhập gắn với địa chỉ, trình duyệt. Đổi một trong hai thì nhập lại mã MFA.
- Tự đăng xuất sau 30 phút không thao tác, tối đa 12 giờ mỗi lần đăng nhập. Đổi mật khẩu thì các máy khác bị đăng xuất.
- Nhật ký kiểm toán chỉ thêm được. Cơ sở dữ liệu chặn cả sửa lẫn xoá.
- Mỗi container có tài khoản cơ sở dữ liệu, khoá mã hoá riêng. Chỉ `web`, `cong`, `khoi-tao` giữ `DJANGO_SECRET_KEY`.
- Khoá MFA được mã hoá bằng khoá sinh từ `DJANGO_SECRET_KEY` trước khi lưu. Đổi giá trị này thì phải cài lại MFA bằng lệnh `dat_lai_mfa`.
- Mật khẩu thiết bị nằm trong kho OpenBao. Trang web chỉ ghi vào kho, không đọc lại được. Super Admin xem lại phải nhập lý do, mật khẩu, mã MFA hoặc Face ID, có tin báo mỗi lần xem.

## Phát triển

- Kiểm tra code: `scripts/kiem-tra.sh`
- Dựng thử cả hệ thống bằng dữ liệu tạm: `scripts/chay-thu.sh`
- Quét lỗ hổng trong image: `scripts/quet-image.sh`
- Đổi phiên bản thư viện: sửa `app/requirements.in` rồi chạy `scripts/khoa-thu-vien.sh`

GitHub tự chạy ba lệnh đầu mỗi lần đưa code lên. Mỗi chức năng làm trên nhánh `feature/...`, gộp vào nhánh phát triển của phiên bản, ví dụ `dev/v0.1.1`. Nhánh `main` chỉ nhận code sau khi QA, Security đều đạt, anh Trung đã nghiệm thu.

Phát hành phiên bản: thêm mục mới lên đầu [CHANGELOG.md](CHANGELOG.md), ví dụ `## v0.1.1 - 31/12/2026`, rồi gộp vào `main`. Khi mọi phần kiểm tra đều đạt, GitHub tự gắn tag, tạo release bằng `scripts/gan-tag.sh`. Code trên `main` đã đổi mà chưa có mục mới thì bước này báo lỗi.

## Bản quyền

© 2026 Ngô Thành Trung (Trung NT). Giữ toàn quyền.

Repo để công khai không có nghĩa là được phép sử dụng. Muốn dùng thử hoặc dùng cho mục đích khác thì xin phép qua info@eveone.vn, xem [LICENSE](LICENSE). Riêng bộ quét ở thư mục `bo-quet` theo [Nmap Public Source License](bo-quet/LICENSE).

- Thành phần của bên thứ ba: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)
- Báo lỗ hổng bảo mật: [SECURITY.md](SECURITY.md)
