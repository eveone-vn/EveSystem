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
```

- Lệnh 1 tạo file `.env` chứa mật khẩu ngẫu nhiên. File này chỉ nằm trên VM, không đưa lên GitHub.
- Lệnh 2 dựng, chạy hệ thống. Kiểm tra bằng `docker compose ps`, cả 5 container phải là `Up`.
- Lệnh 3 tạo kho backup, chỉ chạy một lần.

> **Cảnh báo:** chép dòng `RESTIC_PASSWORD` trong `.env` cất ở nơi khác VM. Mất mật khẩu này thì không khôi phục được backup.

Thư mục backup mặc định nằm ngay trên VM nên chưa an toàn khi hỏng VM. Đổi `EVE_BACKUP_DIR` trong `.env` sang ổ đĩa khác trước khi nhập dữ liệu thật.

## Lệnh hay dùng

| Việc | Lệnh |
| --- | --- |
| Xem trạng thái | `docker compose ps` |
| Xem nhật ký | `docker compose logs --tail 50 web` |
| Backup ngay | `docker compose exec backup eve-backup chay` |
| Xem các bản backup | `docker compose exec backup eve-backup danh-sach` |
| Dừng, giữ dữ liệu | `docker compose down` |

> **Cảnh báo:** `docker compose down -v` xoá toàn bộ dữ liệu.

## Phát triển

- Kiểm tra code: `scripts/kiem-tra.sh`
- Dựng thử cả hệ thống bằng dữ liệu tạm: `scripts/chay-thu.sh`
- Đổi phiên bản thư viện: sửa `app/requirements.in` rồi chạy `scripts/khoa-thu-vien.sh`

GitHub tự chạy hai lệnh đầu mỗi lần đưa code lên. Mỗi chức năng làm trên nhánh `feature/...`, gộp vào `v0.1`. Nhánh `main` chỉ nhận code sau khi QA, Security đều đạt.

## Thành phần bên thứ ba đặt sẵn

- HTMX 2.0.11, giấy phép 0BSD
- Phông Be Vietnam Pro, giấy phép SIL OFL 1.1
