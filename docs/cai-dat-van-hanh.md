# Cài đặt, vận hành EveSystem v0.1

Mọi lệnh chạy trên VM, trong thư mục EveSystem. Tài khoản không thuộc nhóm `docker` thì thêm `sudo` trước `docker`, trước `scripts/khoi-phuc.sh`.

## Cài đặt

Yêu cầu: Ubuntu Server 24.04, từ 2 core, 4 GB RAM, 20 GB đĩa trống, Docker Engine kèm Docker Compose, cổng 80, 443 còn trống.

```bash
scripts/tao-env.sh <IP của VM hoặc tên miền nội bộ>
docker compose up -d --build --wait
docker compose run --rm backup khoi-tao
docker compose exec web python manage.py tao_tai_khoan <tên đăng nhập>
```

| Lệnh | Mục đích | Kết quả đúng |
| --- | --- | --- |
| 1 | Tạo file `.env` với mật khẩu ngẫu nhiên | Báo đã tạo file |
| 2 | Dựng, chạy hệ thống | `docker compose ps` có 5 container `Up` |
| 3 | Tạo kho backup, chỉ chạy một lần | Báo `created restic repository` |
| 4 | Tạo tài khoản quản trị, mật khẩu từ 12 ký tự | Báo đã tạo tài khoản |

> **Cảnh báo:** chép dòng `RESTIC_PASSWORD` trong `.env` cất ở nơi khác VM. Mất mật khẩu này thì không khôi phục được backup.

## Cảnh báo chứng chỉ trên trình duyệt

EveSystem tự cấp chứng chỉ HTTPS trong mạng nội bộ nên trình duyệt chưa tin. Lấy chứng chỉ gốc rồi cài lên máy tính:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt eve-root.crt
```

Chép `eve-root.crt` về Windows, mở file, bấm **Install Certificate**, chọn **Local Machine**, chọn **Trusted Root Certification Authorities**. Đóng mở lại trình duyệt.

> **Cảnh báo:** chỉ cài chứng chỉ lấy trực tiếp từ VM của mình. Không gửi file này cho người ngoài.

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

## Backup

- Chạy lúc 02:00 hằng ngày. Máy tắt lúc đó thì chạy bù khi bật lại.
- Mỗi lần gồm cơ sở dữ liệu, ảnh. Dữ liệu được mã hoá trước khi ghi ra đích.
- Giữ 7 bản ngày, 4 bản tuần, 6 bản tháng.
- Trạng thái hiện ở trang **Hôm nay**, trang **Cài đặt**.
- File `.env` không nằm trong backup. Chỉ cần cất riêng `RESTIC_PASSWORD`, các mật khẩu khác được tạo mới khi khôi phục sang VM mới.

### Đưa kho backup ra khỏi VM

Mặc định kho nằm ở thư mục `backup` ngay trên VM. Hỏng VM là mất cả backup, vì vậy cần đổi sang ổ khác trước khi nhập dữ liệu thật.

Với VMware Workstation, dùng Shared Folders. Phần này soạn theo tài liệu, chưa chạy thử trên VM thật nên làm xong phải kiểm tra ở bước 7:

1. Trên máy Windows, tạo thư mục ở ổ đĩa khác ổ chứa VM, ví dụ `E:\EveBackup`.
2. Trong VMware, mở **VM > Settings > Options > Shared Folders**, chọn **Always enabled**, thêm thư mục trên với tên `EveBackup`.
3. Trong VM, chạy `sudo apt install open-vm-tools`, `sudo mkdir -p /mnt/eve-backup`, rồi thêm dòng sau vào `/etc/fstab`. Số 1000 là kết quả lệnh `id -u`:

```
.host:/EveBackup /mnt/eve-backup fuse.vmhgfs-fuse allow_other,uid=1000,gid=1000,nofail,x-systemd.before=docker.service 0 0
```

4. Chạy `sudo systemctl daemon-reload`, `sudo mount /mnt/eve-backup`.
5. Chép kho đang có: `cp -R backup/. /mnt/eve-backup/`
6. Sửa `.env`: `EVE_BACKUP_DIR=/mnt/eve-backup`, chạy `docker compose up -d`.
7. Kiểm tra: `docker compose exec backup eve-backup chay`, sau đó `scripts/khoi-phuc.sh --thu`.

`x-systemd.before=docker.service` để ổ này có trước khi Docker chạy. Mất kết nối ổ thì backup báo lỗi trên trang **Hôm nay**, không ghi nhầm vào VM.

Khi chạy trên hệ thống thật, thay Shared Folders bằng thư mục NFS hoặc SMB của Synology, các bước còn lại giống nhau.

## Khôi phục

### Thử khôi phục, nên làm mỗi quý

```bash
scripts/khoi-phuc.sh --thu
```

Lệnh này nạp bản mới nhất vào chỗ tạm, đối chiếu ảnh với sổ việc rồi xoá chỗ tạm. Dữ liệu đang dùng không thay đổi. Kết quả đúng là dòng `ĐẠT`, lần thử được ghi vào nhật ký kiểm toán.

### Khôi phục trên VM đang chạy

```bash
docker compose exec backup eve-backup danh-sach
scripts/khoi-phuc.sh <mã bản backup>
```

- Không ghi mã thì lấy bản hằng ngày mới nhất.
- **Cảnh báo:** dữ liệu ghi sau thời điểm của bản backup sẽ mất. EveSystem ngừng vài phút.
- Lệnh tự giữ lại dữ liệu hiện tại thành một bản riêng, ghi chú "trước khi khôi phục". Muốn quay lại thì chạy lệnh khôi phục với mã của bản đó.
- Nạp cơ sở dữ liệu bị lỗi giữa chừng thì dữ liệu cũ còn nguyên, hệ thống tự mở lại.

### Khôi phục sang VM mới

1. Cài Docker, lấy mã nguồn EveSystem đúng phiên bản đang dùng hoặc mới hơn.
2. Chạy `scripts/tao-env.sh <IP của VM mới>`.
3. Sửa `.env`: `RESTIC_PASSWORD` là mật khẩu đã cất riêng, `EVE_BACKUP_DIR` là thư mục chứa kho backup.
4. Chạy `scripts/khoi-phuc.sh`. Không chạy lệnh `khoi-tao` vì kho đã có.
5. Đăng nhập bằng tài khoản cũ, ứng dụng xác thực cũ. Mã dự phòng cũ hết hiệu lực, vào **Cài đặt** tạo lại.

## Cập nhật phiên bản

```bash
docker compose exec backup eve-backup chay
git log -1 --format=%h
git pull
docker compose up -d --build --wait
```

Lệnh 2 in ra mã phiên bản đang chạy, ghi lại để quay về khi cần. Rollback:

```bash
docker compose exec backup eve-backup danh-sach
git checkout <mã đã ghi>
docker compose build
scripts/khoi-phuc.sh <mã bản backup làm ngay trước khi cập nhật>
```

Phải khôi phục cả dữ liệu vì phiên bản mới có thể đã đổi cấu trúc bảng.

## Xử lý lỗi

| Hiện tượng | Kiểm tra, cách xử lý |
| --- | --- |
| Không mở được trang | `docker compose ps`. Container không `Up` thì xem `docker compose logs --tail 50 <tên>` |
| Báo `port is already allocated` | Cổng 80 hoặc 443 đang bị chương trình khác dùng, xem bằng `sudo ss -ltnp` |
| Trình duyệt báo mã 403 hoặc bị ngắt kết nối | Máy đang mở không có IP riêng. EveSystem chỉ nhận máy trong LAN, VPN |
| Trang Hôm nay báo bộ chạy nền chưa sẵn sàng | Chờ 1 phút sau khi bật máy. Vẫn còn thì `docker compose restart worker` |
| Backup báo không mở được kho | Ổ chứa kho có kết nối không, đã chạy `khoi-tao` chưa, `RESTIC_PASSWORD` có bị đổi không |
| Mã MFA luôn sai | Giờ trên VM, trên điện thoại có lệch không: `timedatectl` |
| Đổi IP của VM | Sửa `EVE_HOST` trong `.env` rồi `docker compose up -d` |
| Hết dung lượng đĩa | `docker system df`, xoá bản dựng cũ bằng `docker image prune` |
