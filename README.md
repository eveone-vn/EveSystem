# EveSystem

Ứng dụng web hỗ trợ System Admin: kế hoạch bảo trì, sổ việc, thiết bị, báo cáo. Chạy trong mạng nội bộ, không mở ra Internet.

Phiên bản đang làm: v0.1. Tiến độ xem ở [STATUS.md](STATUS.md), quyết định đã chốt xem ở [DECISIONS.md](DECISIONS.md).

## Thành phần

| Container | Nhiệm vụ |
| --- | --- |
| caddy | Nhận HTTPS cổng 443, chỉ cho máy có IP riêng (LAN, VPN) |
| web | Ứng dụng Django |
| worker | Bộ chạy nền, cứ 10 phút tìm việc tới hạn, tự chạy bù sau khi tắt máy |
| postgres | Cơ sở dữ liệu |
| backup | Backup có mã hoá lúc 02:00 hằng ngày, lỡ giờ thì chạy bù |

Container `khoi-tao` chỉ chạy lúc cài hoặc cập nhật rồi tự thoát.

## Cài đặt

Yêu cầu: Ubuntu Server 24.04, Docker Engine kèm Docker Compose.

```bash
scripts/tao-env.sh <tên miền nội bộ hoặc IP của VM>
docker compose up -d --build --wait
docker compose run --rm backup khoi-tao
docker compose exec web python manage.py tao_tai_khoan <tên đăng nhập>
```

- Lệnh 1 tạo file `.env` chứa mật khẩu ngẫu nhiên. File này chỉ nằm trên VM, không đưa lên GitHub.
- Lệnh 2 dựng, chạy hệ thống. Kiểm tra bằng `docker compose ps`, cả 5 container phải là `Up`.
- Lệnh 3 tạo kho backup, chỉ chạy một lần.
- Lệnh 4 tạo tài khoản quản trị, hỏi mật khẩu từ 12 ký tự. Lần đăng nhập đầu tiên sẽ hướng dẫn cài MFA rồi hiện 8 mã dự phòng.

> **Cảnh báo:** chép dòng `RESTIC_PASSWORD` trong `.env` cất ở nơi khác VM. Mất mật khẩu này thì không khôi phục được backup.

Thư mục backup mặc định nằm ngay trên VM nên chưa an toàn khi hỏng VM. Đổi `EVE_BACKUP_DIR` trong `.env` sang ổ đĩa khác trước khi nhập dữ liệu thật.

## Lệnh hay dùng

| Việc | Lệnh |
| --- | --- |
| Xem trạng thái | `docker compose ps` |
| Xem nhật ký | `docker compose logs --tail 50 web` |
| Backup ngay | `docker compose exec backup eve-backup chay` |
| Xem các bản backup | `docker compose exec backup eve-backup danh-sach` |
| Mất điện thoại, hết mã dự phòng | `docker compose exec web python manage.py dat_lai_mfa <tên>` |
| Mở khoá đăng nhập ngay, giữ MFA | `docker compose exec web python manage.py dat_lai_mfa <tên> --chi-mo-khoa` |
| Quên mật khẩu | `docker compose exec web python manage.py changepassword <tên>` |
| Dừng, giữ dữ liệu | `docker compose down` |

> **Cảnh báo:** `docker compose down -v` xoá toàn bộ dữ liệu.

## Bảo mật đăng nhập

- Mật khẩu băm bằng Argon2, bắt buộc MFA, mã dự phòng chỉ lưu dạng băm.
- Sai mật khẩu hoặc mã MFA 5 lần từ cùng một máy thì khoá 15 phút.
- Tự đăng xuất sau 30 phút không thao tác. Đổi mật khẩu thì các máy khác bị đăng xuất.
- Nhật ký kiểm toán chỉ thêm được. Cơ sở dữ liệu chặn cả sửa lẫn xoá.
- Đổi `DJANGO_SECRET_KEY` thì mã dự phòng cũ hết hiệu lực, cần tạo lại trong Cài đặt.

## Địa điểm, thiết bị, nhập Excel

1. Vào **Thiết bị**, bấm **Địa điểm** để thêm trụ sở, chi nhánh trước.
2. Thêm từng thiết bị bằng **Thêm thiết bị** hoặc bấm **Nhập từ Excel**, tải file mẫu, điền rồi chọn file.
3. Màn hình xem trước cho biết dòng nào đúng, dòng nào lỗi kèm cách sửa. Chưa bấm **Nhập** thì dữ liệu chưa thay đổi.
4. Dòng lỗi tải về thành file riêng để sửa rồi nhập lại.

- Mỗi lần nhập tối đa 5 MB, 1.000 dòng. Chỉ nhận file `.xlsx`.
- Trùng tên với thiết bị đã có thì báo lỗi, trừ khi chọn **Cập nhật thiết bị đã có cùng tên**. Ô để trống thì giữ thông tin cũ.
- Thiết bị không xoá được, chỉ chuyển sang **Ngừng dùng** để giữ lịch sử.
- Không ghi mật khẩu thiết bị vào ô Ghi chú. Kho mật khẩu có từ v0.3.

## Sổ việc, ảnh, tra cứu

- **Ghi nhanh việc** có ở mọi trang, chỉ bắt buộc 3 mục: loại việc, thiết bị, nội dung. Việc chưa xong thì bỏ chọn **Đã làm xong, chốt luôn**.
- Việc đã chốt không sửa, không xoá được. Cần thêm thông tin thì dùng **Ghi bổ sung**. Cơ sở dữ liệu cũng chặn việc sửa.
- Ô tìm ở đầu trang tìm cả thiết bị lẫn việc. Trang **Công việc** lọc theo từ khoá, loại, thiết bị, địa điểm, trạng thái, thời gian.
- Ảnh được trình duyệt thu nhỏ còn tối đa 1920 px, xoá vị trí GPS trước khi gửi. Máy chủ ghi lại ảnh lần nữa để loại dữ liệu ẩn.
- Mỗi lần gửi tối đa 5 ảnh, mỗi việc tối đa 20 ảnh. Ảnh tự xoá sau 12 tháng, phần chữ vẫn giữ.

## Quy trình, kế hoạch định kỳ

1. Vào **Quy trình** để xem 5 mẫu có sẵn, sửa cho đúng công ty hoặc thêm mẫu mới. Bấm **Tạo việc từ mẫu này** khi cần làm ngay, ví dụ nhân viên nghỉ việc.
2. Vào **Kế hoạch**, bấm **Thêm kế hoạch**: chọn chu kỳ tuần, tháng, quý hoặc năm, ngày của lần tới, quy trình đi kèm.
3. Tới hạn thì việc tự xuất hiện trong **Công việc**, có sẵn các bước để đánh dấu.

- Hệ thống kiểm tra kế hoạch 10 phút một lần. Máy tắt qua ngày tới hạn thì khi bật lại vẫn tạo đủ các lần đã lỡ, không tạo trùng.
- Thời gian **Tạm dừng** không được tạo bù. Thiết bị **Ngừng dùng** thì kế hoạch của thiết bị đó không tạo việc.
- Kế hoạch đặt vào ngày 29, 30, 31 sẽ lấy ngày cuối tháng khi tháng đó ngắn hơn.
- Còn bước bắt buộc chưa xong thì không chốt được việc.
- Đổi các bước của quy trình sẽ tạo bản mới. Việc đã tạo giữ nguyên các bước của bản cũ.

## Trang Hôm nay, ngày hết hạn

- **Hôm nay** cho biết việc quá hạn, việc tới hạn hôm nay, mục sắp hết hạn. Bấm **Làm việc này** để mở việc.
- Vào **Ngày hết hạn**, bấm **Thêm mục** để ghi bản quyền, chứng chỉ SSL, tên miền, hợp đồng. Ngày bảo hành ghi ở trang thiết bị, tự có trong danh sách.
- Mục còn không quá 60 ngày thì hiện trên trang Hôm nay, đổi màu khi còn 30 ngày, 7 ngày. Mục quá hạn vẫn hiện cho tới khi gia hạn hoặc ngừng theo dõi.
- Gia hạn xong thì bấm **Gia hạn**, ghi ngày mới. Ngày cũ nằm trong nhật ký kiểm toán.

## Báo cáo tháng

1. Vào **Báo cáo**, chọn tháng, địa điểm. Mặc định là tháng trước.
2. Ghi **Nhận xét của IT**, phần này nằm ở đầu bản PDF.
3. Bấm **Tải PDF cho quản lý** hoặc **Tải Excel chi tiết**. Mỗi lần tải đều ghi vào nhật ký kiểm toán.

- Việc thuộc tháng nào thì tính theo ngày làm, chưa làm thì theo hạn. Bấm vào con số để mở **Công việc** với đúng bộ lọc đó.
- Mục sắp hết hạn tính tới ngày lập báo cáo, không phải ngày cuối tháng.
- Bản Excel có 4 trang tính: tổng hợp, danh sách việc, thiết bị sửa nhiều, sắp hết hạn.

## Phát triển

- Kiểm tra code: `scripts/kiem-tra.sh`
- Dựng thử cả hệ thống bằng dữ liệu tạm: `scripts/chay-thu.sh`
- Đổi phiên bản thư viện: sửa `app/requirements.in` rồi chạy `scripts/khoa-thu-vien.sh`

GitHub tự chạy hai lệnh đầu mỗi lần đưa code lên. Mỗi chức năng làm trên nhánh `feature/...`, gộp vào `v0.1`. Nhánh `main` chỉ nhận code sau khi QA, Security đều đạt.

## Thành phần bên thứ ba đặt sẵn

- HTMX 2.0.11, giấy phép 0BSD
- Phông Be Vietnam Pro, giấy phép SIL OFL 1.1
