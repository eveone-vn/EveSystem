# Cài đặt, vận hành EveSystem

Mọi lệnh chạy trên VM, trong thư mục EveSystem. Tài khoản không thuộc nhóm `docker` thì thêm `sudo` trước `docker`, trước `scripts/khoi-phuc.sh`.

## Cài đặt

Yêu cầu: Ubuntu Server 24.04, từ 2 core, 4 GB RAM, 20 GB đĩa trống, Docker Engine kèm Docker Compose, cổng 80, 443, 514 còn trống. Số liệu giám sát, nhật ký thiết bị mỗi loại dùng tới 20 GB, nên để trống 60 GB khi bật cả hai.

Đặt múi giờ Việt Nam cho VM trước khi cài. EveSystem tự tính theo giờ Việt Nam, bước này để nhật ký của Ubuntu khớp giờ với EveSystem:

```bash
sudo timedatectl set-timezone Asia/Ho_Chi_Minh
timedatectl
```

Kết quả đúng: `Time zone: Asia/Ho_Chi_Minh (+07, +0700)`, `System clock synchronized: yes`.

Sau đó cài EveSystem:

```bash
scripts/tao-env.sh <IP của VM hoặc tên miền nội bộ>
docker compose up -d --build --wait
docker compose run --rm backup khoi-tao
docker compose exec web python manage.py tao_tai_khoan <tên đăng nhập>
```

| Lệnh | Mục đích | Kết quả đúng |
| --- | --- | --- |
| 1 | Tạo file `.env` với mật khẩu ngẫu nhiên | Báo đã tạo file |
| 2 | Dựng, chạy hệ thống | `docker compose ps` có 23 container `Up` |
| 3 | Tạo kho backup, chỉ chạy một lần | Báo `created restic repository` |
| 4 | Tạo tài khoản quản trị, mật khẩu từ 12 ký tự | Báo đã tạo tài khoản |

> **Cảnh báo:** chép dòng `RESTIC_PASSWORD` trong `.env` cất ở nơi khác VM. Mất mật khẩu này thì không khôi phục được backup. Cất thêm khoá mở kho mật khẩu, xem mục [Khoá mở kho mật khẩu](#khoá-mở-kho-mật-khẩu).

## Cảnh báo chứng chỉ trên trình duyệt

EveSystem tự cấp chứng chỉ HTTPS trong mạng nội bộ nên trình duyệt chưa tin. Lấy chứng chỉ gốc rồi cài lên máy tính:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt eve-root.crt
```

Chép `eve-root.crt` về Windows, mở file, bấm **Install Certificate**, chọn **Local Machine**, chọn **Trusted Root Certification Authorities**. Đóng mở lại trình duyệt.

> **Cảnh báo:** chỉ cài chứng chỉ lấy trực tiếp từ VM của mình. Không gửi file này cho người ngoài.

## Tên miền nội bộ

Face ID, vân tay, tem QR cần mở EveSystem bằng tên miền. Khuyến nghị `eve.internal`: đuôi `.internal` dành riêng cho mạng nội bộ, không ai đăng ký được trên Internet.

> **Cảnh báo:** đổi xong thì không mở được bằng IP nữa. Làm bước 1, 2 cho đạt rồi mới sang bước 3. Bộ cài agent, thiết bị đang giám sát không bị ảnh hưởng.

1. Thêm bản ghi DNS trỏ `eve.internal` về IP của VM, tại nơi đang cấp DNS cho máy trong công ty:

| Nơi cấp DNS | Thao tác |
| --- | --- |
| MikroTik, Winbox | **IP > DNS > Static > New**, Name `eve.internal`, Address là IP của VM. Bật **Allow Remote Requests** nếu router đang cấp DNS cho máy trạm, chặn cổng 53 từ Internet |
| FortiGate, Web GUI | **Network > DNS Servers > DNS Database > Create New**, Domain Name `eve.internal`, bản ghi Address (A) trỏ về IP của VM. Mục **DNS Service on Interface** phải có cổng LAN |
| Windows Server | **DNS Manager > Forward Lookup Zones > New Zone**, đặt tên `eve.internal`, thêm bản ghi **A** để trống tên, trỏ về IP của VM |
| Chỉ thử trên một máy Windows | Mở Notepad bằng quyền Administrator, thêm dòng `<IP của VM> eve.internal` vào `C:\Windows\System32\drivers\etc\hosts` |

2. Kiểm tra trên máy tính: `nslookup eve.internal` trả về đúng IP của VM. Dùng file hosts thì kiểm tra bằng `ping eve.internal`. Điện thoại phải nối Wi-Fi công ty hoặc VPN, tắt Private DNS (Android), iCloud Private Relay (iPhone) nếu không phân giải được tên.
3. Trên VM, giữ lại bản cũ rồi đổi địa chỉ:

```bash
cp -p .env .env.truoc-doi-ten
sed -i 's/^EVE_HOST=.*/EVE_HOST=eve.internal/' .env
docker compose up -d --wait
```

4. Mở `https://eve.internal`, đăng nhập lại.

**Quay về dùng IP:** `cp -p .env.truoc-doi-ten .env` rồi `docker compose up -d --wait`. Máy đã đăng ký Face ID, vân tay vẫn còn trong danh sách, dùng lại được khi mở bằng tên miền.

## Chứng chỉ trên điện thoại

Mở **Cài đặt > Face ID, vân tay, mã MFA**, bấm **Tải chứng chỉ gốc**, làm theo hướng dẫn trên trang. Trước khi bấm cài, so mã SHA-256 điện thoại đang hiện với kết quả lệnh này:

```bash
docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt | openssl x509 -noout -fingerprint -sha256
```

Hai mã khác nhau thì không cài: có máy khác đang giả làm EveSystem.

## Dải IP của Docker

Từ v0.1.7, EveSystem có 16 mạng Docker. Hai mạng của Claude Code dùng dải nhỏ cố định `198.18.0.0/27`, dải này dành cho thử nghiệm nên mạng công ty không dùng. Lỡ trùng thì đổi `EVE_SUBNET` trong `.env`, ví dụ `EVE_SUBNET=198.18.9`. 14 mạng còn lại Docker mặc định lấy mỗi mạng một dải lớn trong `172.17.0.0/12`, `192.168.0.0/16`, chỉ đủ khoảng 30 mạng. Hai hậu quả có thể gặp:

- Công ty có dải trùng, ví dụ `172.20.x.x`, thì EveSystem không tới được thiết bị trong dải đó.
- Khôi phục thử lên thêm hệ thống thứ hai trên cùng máy có thể báo `all predefined address pools have been fully subnetted`.

Nên cho Docker dùng một dải nhỏ mà công ty không dùng. Ví dụ dưới lấy `10.213.0.0/16`, đổi số khác nếu trùng.

> **Cảnh báo:** EveSystem dừng khoảng 2 phút, dữ liệu giữ nguyên. Đang có file `/etc/docker/daemon.json` thì thêm dòng vào file đó, không ghi đè.

```bash
cat /etc/docker/daemon.json
echo '{"default-address-pools":[{"base":"10.213.0.0/16","size":24}]}' | sudo tee /etc/docker/daemon.json
sudo dockerd --validate --config-file /etc/docker/daemon.json
docker compose down
sudo systemctl restart docker
docker compose up -d --wait
```

- Lệnh đầu báo không có file thì làm tiếp được. Lệnh kiểm tra phải báo `configuration OK`.
- Không thêm `-v` vào `docker compose down`, tham số đó xoá dữ liệu.
- Kiểm tra: `docker network inspect evesystem_ra-lan | grep Subnet` ra dải bắt đầu bằng `10.213`.
- Quay về: `docker compose down`, `sudo rm /etc/docker/daemon.json`, `sudo systemctl restart docker`, `docker compose up -d --wait`.

## Khoá mở kho mật khẩu

Mật khẩu thiết bị, mật khẩu SNMP nằm trong kho OpenBao, mã hoá bằng khoá `BAO_SEAL_KEY` trong `.env`. Kho tự mở sau khi khởi động lại VM, không cần gõ gì.

Cất khoá thành 3 bản: trong `.env` của VM, trong trình quản lý mật khẩu, một bản in để tủ khoá. Làm ngay sau khi cài:

```bash
scripts/khoa-kho.sh hien
```

Kiểm tra bản đang cất, chữ gõ vào không hiện ra, lệnh chỉ trả lời ĐÚNG hoặc SAI. EveSystem tự tạo việc nhắc mỗi quý:

```bash
scripts/khoa-kho.sh kiem-tra
```

| Tình huống | Hậu quả, cách làm |
| --- | --- |
| Hỏng VM, còn khoá, còn backup | Khôi phục đủ, xem mục [Khôi phục sang VM mới](#khôi-phục-sang-vm-mới) |
| Hỏng VM, mất cả ba bản khoá | Không lấy lại được mật khẩu trong kho. Dữ liệu khác vẫn khôi phục được, nhập lại mật khẩu từng thiết bị |
| Lộ khoá | Người có khoá phải có thêm bản backup hoặc ổ đĩa của VM mới đọc được. Đổi mật khẩu trên các thiết bị rồi nhập lại vào EveSystem |

> **Cảnh báo:** đừng sửa tay `BAO_SEAL_KEY`. Đổi khoá là không mở được kho đang có.

Quyền trong kho: trang web chỉ ghi, không đọc được. `canh-bao` chỉ đọc mật khẩu SNMP. `cong` đọc để kết nối thiết bị, để Super Admin xem lại. `doc-cau-hinh` chỉ đọc tài khoản loại Backup, loại Đọc cấu hình, không thấy tài khoản quản trị. `chep-nas` chỉ đọc mật khẩu Synology, `chep-drive` chỉ đọc mã kết nối Google. `backup` chỉ lấy bản chụp đã mã hoá. Người có quyền root trên VM vẫn mở được kho, vì vậy giữ tài khoản root, tài khoản trong nhóm `docker` như giữ khoá.

## Mã hoá, thùng rác của Trò chuyện

Từ v0.1.7, tên cuộc, câu hỏi, câu trả lời, ảnh, file gửi kèm được mã hoá (AES-256-GCM) trước khi ghi vào cơ sở dữ liệu. Khoá sinh từ `BAO_SEAL_KEY`, chỉ ba container `web`, `tro-ly`, `khoi-tao` có. Người lấy được file cơ sở dữ liệu hoặc bản backup mà không có khoá thì không đọc được. Người có quyền root trên VM vẫn đọc được vì `.env` nằm ở đó.

- **Mất `BAO_SEAL_KEY` là mất luôn nội dung trò chuyện**, không có cách mở lại.
- Cuộc đã xoá nằm trong thùng rác 90 ngày rồi xoá hẳn. Trang **Trợ lý**, **Kiểm tra trò chuyện**, **Thùng rác** chỉ Super Admin mở được, bấm **Khôi phục** thì cuộc đó trở lại danh sách của người dùng.
- Trang **Kiểm tra trò chuyện** cho Super Admin xem trò chuyện của các tài khoản không phải Super Admin, chỉ xem, không sửa được. Lần mở nào cũng ghi vào **Nhật ký kiểm toán**, nhật ký chỉ ghi mã số, không ghi nội dung.
- Theo Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15, nhân viên phải được biết việc này trước khi dùng.

## Lệnh hay dùng

| Việc | Lệnh |
| --- | --- |
| Xem trạng thái | `docker compose ps` |
| Xem nhật ký | `docker compose logs --tail 50 web` |
| Backup ngay | `docker compose exec backup eve-backup chay` |
| Giữ một bản riêng trước khi cập nhật | `docker compose exec backup eve-backup truoc-cap-nhat` |
| Xem các bản backup | `docker compose exec backup eve-backup danh-sach` |
| Mất điện thoại, hết mã dự phòng | `docker compose exec web python manage.py dat_lai_mfa <tên>` |
| Mở khoá đăng nhập ngay, giữ MFA | `docker compose exec web python manage.py dat_lai_mfa <tên> --chi-mo-khoa` |
| Quên mật khẩu | `docker compose exec web python manage.py changepassword <tên>` |
| Dừng, giữ dữ liệu | `docker compose down` |

> **Cảnh báo:** `docker compose down -v` xoá toàn bộ dữ liệu.

## Backup

- Chạy lúc 02:00 hằng ngày. Máy tắt lúc đó thì chạy bù khi bật lại.
- Mỗi lần gồm cơ sở dữ liệu, ảnh, bản chụp kho mật khẩu. Dữ liệu được mã hoá trước khi ghi ra đích.
- Giữ 7 bản ngày, 4 bản tuần, 6 bản tháng. Backup nhiều lần trong ngày thì giữ bản mới nhất của ngày.
- Bản giữ trước khi khôi phục, trước khi cập nhật tính riêng: giữ 90 ngày, ít nhất 10 bản gần nhất mỗi loại, lượt backup hằng ngày không xoá.
- Trạng thái hiện ở trang **Hôm nay**, trang **Cài đặt**, mục **Sao lưu**.
- File `.env` không nằm trong backup. Bắt buộc cất riêng `RESTIC_PASSWORD`, `BAO_SEAL_KEY`. Nên cất thêm `DJANGO_SECRET_KEY` để giữ được MFA khi chuyển sang VM mới. Các mật khẩu khác được tạo mới.

### Đưa kho backup ra khỏi VM

Mặc định kho nằm ở thư mục `backup` ngay trên VM. Hỏng VM là mất cả backup, vì vậy cần đổi sang ổ khác trước khi nhập dữ liệu thật.

Với VMware Workstation, dùng Shared Folders. Cách này đã chạy trên VM của anh Trung, làm xong vẫn phải kiểm tra ở bước 7:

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

## Chép ra Synology, Google Drive

Làm trong **Backup thiết bị** > **Bản cứu hộ, chép ra ngoài**. Mỗi nơi chép hai phần: bản cứu hộ của thiết bị, backup hằng ngày của EveSystem. Cả hai đã khoá bằng mật khẩu trước khi rời VM, chép xong EveSystem đọc lại để so.

### Synology

1. **Control Panel** > **Shared Folder** > **Create**: thư mục riêng, ví dụ `EveBackup`.
2. **Control Panel** > **User & Group** > **Create**: tài khoản riêng, mật khẩu dài, chỉ Read/Write thư mục vừa tạo, No Access mọi thư mục khác. Ở **Application Permissions** chỉ Allow **SFTP**.
3. **Control Panel** > **File Services** > **FTP**: bật **Enable SFTP service**.
4. **Control Panel** > **Security** > **Firewall**: chỉ cho IP của VM vào cổng SFTP.
5. Trong EveSystem bấm **Bật chép ra Synology**, nhập địa chỉ, cổng, tài khoản, thư mục, xác minh bằng mật khẩu kèm MFA, bấm **Lưu, kết nối thử**. So dấu vân tay rồi bấm **Đúng, xác nhận khoá này**, nhập mã 6 số hoặc dùng Face ID, vân tay.
6. Nên bật **Snapshot Replication** cho thư mục đó. Vì sao: VM bị chiếm quyền thì kẻ xấu cũng xoá được bản chép, snapshot thì không.

### Google Drive

Làm một lần trên [console.cloud.google.com](https://console.cloud.google.com):

1. Tạo project mới, ví dụ `EveSystem`.
2. **APIs & Services** > **Library**: tìm **Google Drive API**, bấm **Enable**.
3. **Google Auth Platform** > **Branding**: đặt tên ứng dụng, email. **Audience**: chọn **External**, bấm **Publish app** để trạng thái là **In production**. Để **Testing** thì sau 7 ngày Google tự ngắt.
4. **Clients** > **Create client**: chọn **TVs and Limited Input devices**, chép Client ID, Client secret.
5. Trong EveSystem bấm **Bật chép ra Google Drive**, dán hai giá trị, xác minh bằng mật khẩu kèm MFA. EveSystem hiện một mã ngắn, nhập mã đó ở trang của Google, bấm Cho phép.

- EveSystem chỉ thấy file do chính nó tạo, không đọc được file khác trong Drive.
- VM phải ra được `oauth2.googleapis.com`, `www.googleapis.com` cổng 443.
- Thu hồi: bấm **Ngắt** trong EveSystem, nhập mã 6 số hoặc dùng Face ID, vân tay. Cách khác là gỡ quyền ở [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

### Mở bản cứu hộ khi EveSystem hỏng

Tải file `.7z` từ Synology hoặc Google Drive, mở bằng 7-Zip trên Windows, nhập mật khẩu cứu hộ. Đọc file `ĐỌC TRƯỚC.txt` trước, mỗi thiết bị có thư mục riêng kèm hướng dẫn. Phần backup hằng ngày của EveSystem khoá bằng `RESTIC_PASSWORD`, dùng theo mục [Khôi phục sang VM mới](#khôi-phục-sang-vm-mới).

## Khôi phục

### Thử khôi phục, nên làm mỗi quý

```bash
scripts/khoi-phuc.sh --thu
```

Lệnh này nạp bản mới nhất vào chỗ tạm, đối chiếu ảnh với sổ việc, mật khẩu trong kho với danh sách thiết bị rồi xoá chỗ tạm. Dữ liệu đang dùng không thay đổi. Kết quả đúng là dòng `ĐẠT`, lần thử được ghi vào nhật ký kiểm toán.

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
3. Sửa `.env`: `RESTIC_PASSWORD` là mật khẩu đã cất riêng, `EVE_BACKUP_DIR` là thư mục chứa kho backup. Có cất `DJANGO_SECRET_KEY` của máy cũ thì điền vào luôn.
4. Chạy `scripts/khoa-kho.sh nap`, nhập khoá mở kho mật khẩu đã cất. Không còn khoá thì chạy `scripts/khoa-kho.sh tao` thay cho bước này, sau đó nhập lại mật khẩu từng thiết bị.
5. Chạy `scripts/khoi-phuc.sh`. Không chạy lệnh `khoi-tao` vì kho đã có.
6. Đăng nhập bằng tài khoản, mật khẩu cũ:
   - `DJANGO_SECRET_KEY` giống máy cũ: ứng dụng xác thực, mã dự phòng cũ dùng tiếp.
   - `DJANGO_SECRET_KEY` mới: khoá MFA không giải mã được. Chạy `docker compose exec web python manage.py dat_lai_mfa <tên>`, đăng nhập lại để quét mã QR mới.

## Cập nhật phiên bản

```bash
docker compose exec backup eve-backup truoc-cap-nhat
git log -1 --format=%h
git pull --ff-only origin "$(git branch --show-current)"
docker compose up -d --build --wait
```

Lệnh 1 in ra mã bản backup, lệnh 2 in ra mã phiên bản đang chạy. Ghi lại cả hai để quay về khi cần. Rollback:

```bash
git checkout <mã đã ghi>
docker compose build
scripts/khoi-phuc.sh <mã bản backup ở lệnh 1>
```

Phải khôi phục cả dữ liệu vì phiên bản mới có thể đã đổi cấu trúc bảng.

### Từ v0.1.1 lên v0.1.2

Bản này thêm kho mật khẩu nên phải tạo khoá trước khi dựng, làm như trên, chèn thêm lệnh sau vào trước `docker compose up`:

```bash
scripts/khoa-kho.sh tao
```

- Kết quả đúng: `Đã tạo khoá mở kho`. Quên lệnh này thì `docker compose` báo `Chưa có khoá mở kho`, không thay đổi gì.
- Mật khẩu SNMP tự chuyển vào kho trong 15 giây sau khi cập nhật. Bản cũ còn giữ 7 ngày trong cơ sở dữ liệu, kho lỗi thì EveSystem tự dùng bản cũ.
- Cập nhật xong thì cất khoá theo mục [Khoá mở kho mật khẩu](#khoá-mở-kho-mật-khẩu).
- Quay về v0.1.1: chạy `docker compose rm -sf cong doc-cau-hinh openbao kho-cau-hinh` trước khi `git checkout`, sau đó làm như phần Rollback.

### Từ v0.1.2 lên v0.1.3

Bản này thêm bộ chạy lệnh có tài khoản riêng trong kho mật khẩu, trong cơ sở dữ liệu. Làm như trên, chèn thêm lệnh sau vào trước `docker compose up`:

```bash
scripts/khoa-kho.sh tao
```

- Khoá mở kho giữ nguyên, lệnh chỉ thêm các dòng còn thiếu vào `.env`. Quên lệnh này thì `docker compose` báo thiếu `BAO_CHAY_SECRET`, không thay đổi gì.
- Các kịch bản có sẵn vào thư viện ở trạng thái Chờ duyệt, chưa chạy gì trên thiết bị.
- Second Brain tự gom thiết bị, công việc, quy trình đã có trong vài phút đầu. Nội dung cấu hình thiết bị chỉ có sau lần đọc cấu hình kế tiếp, thường là đêm đó.
- Cổng 514 mở thêm để nhận nhật ký thiết bị. Trên VM có chương trình khác giữ cổng này, ví dụ `rsyslog`, thì `nhat-ky` không khởi động được. Kiểm tra trước: `sudo ss -lntup | grep :514`.
- Số mạng Docker tăng lên 13. Công ty có dùng dải `172.18.x.x` tới `172.31.x.x` thì đọc mục [Dải IP của Docker](#dải-ip-của-docker) trước.
- Quay về v0.1.2: chạy `docker compose rm -sf chay-lenh tro-ly cong-ai bo-quet nhat-ky` trước khi `git checkout`, sau đó làm như phần Rollback.

### Từ v0.1.3 lên v0.1.4

Bản này thêm backup thiết bị tự động, bốn container `theo-doi`, `chep-nas`, `chep-drive`, `trinh-duyet`. Làm như trên, chèn thêm lệnh sau vào trước `docker compose up`:

```bash
scripts/khoa-kho.sh tao
```

- Khoá mở kho giữ nguyên, lệnh chỉ thêm các dòng còn thiếu vào `.env`. Quên lệnh này thì `docker compose` báo thiếu `BAO_CHEP_NAS_SECRET`, không thay đổi gì.
- Image `trinh-duyet` tải thêm khoảng 1 GB, chuẩn bị 5 GB đĩa trống.
- **Từ bản này, thiết bị chưa backup được thì không mở được phiên**, trừ khi mở khẩn cấp kèm lý do. Khai tài khoản Backup ngay sau khi cập nhật để không bị chặn lúc cần. Tài khoản Đọc cấu hình có sẵn vẫn dùng để backup được, chỉ thiếu file khôi phục nguyên thiết bị.
- Đặt mật khẩu cứu hộ, bật chép ra Synology hoặc Google Drive theo mục [Chép ra Synology, Google Drive](#chép-ra-synology-google-drive).
- Quay về v0.1.3: chạy `docker compose rm -sf theo-doi chep-nas chep-drive trinh-duyet` trước khi `git checkout`, sau đó làm như phần Rollback. Các bản backup thiết bị lấy sau lúc cập nhật không còn, tải những bản cần giữ trước khi quay về.

### Từ v0.1.6 lên v0.1.7

Làm như trên, chèn thêm lệnh sau vào trước `docker compose up`:

```bash
scripts/khoa-kho.sh tao
```

- Lệnh thêm khoá của phần Trò chuyện vào `.env`, khoá mở kho giữ nguyên. Quên lệnh này thì `docker compose` báo thiếu khoá, không thay đổi gì.
- Các cuộc trò chuyện cũ được mã hoá ngay trong lúc cập nhật.
- Quay về v0.1.6: bản đó không đọc được nội dung đã mã hoá, nên chạy lệnh dưới đây **trước** `git checkout`, sau đó làm như phần Rollback. Ghi chú riêng thì ở v0.1.6 mọi Super Admin đều thấy.

```bash
docker compose exec web python manage.py mo_ma_tro_chuyen
```

Đổi ý không quay về nữa thì mã hoá lại bằng `docker compose exec web python manage.py mo_ma_tro_chuyen --khoa`.

Bản này có thêm container `do-toc-do` để đo tốc độ Internet, tải `librespeed-cli` từ `github.com` lúc dựng. Tường lửa có chặn đường ra của VM thì cho phép:

- Ping (ICMP) tới `1.1.1.1`, `8.8.8.8`, `9.9.9.9`, đổi được ở trang **Internet**.
- Cổng 443 tới `librespeed.org` cùng các máy chủ đo của LibreSpeed. Chặn đường này thì speed test báo không đo được, các phần khác vẫn chạy.

Không muốn đo tốc độ: bỏ dấu ở **Internet**, **Tuỳ chỉnh cách đo**, **Tự đo tốc độ theo hai giờ trên**.

Muốn có số liệu Active Directory, DHCP của Windows: trên từng Domain Controller, DHCP Server đã cài agent, tải bộ cài mới ở trang thiết bị rồi chạy lại `cai-dat.ps1`. Không phải khởi động lại máy chủ. Chưa làm thì phần này chưa có số, các số liệu cũ vẫn chạy.

Đã lên bản có UPS, DHCP, tóm tắt sự cố rồi muốn quay về bản trước đó: các sự cố loại UPS, DHCP, Active Directory vẫn nằm trong cơ sở dữ liệu, bản cũ chỉ không hiện tên loại. Bảng mới không ảnh hưởng tới bản cũ.

Phần **Đánh giá** không cần khai báo, không có container mới. Lên bản này rồi quay về bản trước thì phiếu nhu cầu, điểm đã chấm vẫn nằm trong cơ sở dữ liệu, bản trước chỉ không hiện. Việc, phiếu thay đổi đã tạo vẫn dùng bình thường.

### Từ v0.1.7 lên v0.1.8

Làm như trên, chèn thêm lệnh sau vào trước `docker compose up`:

```bash
scripts/khoa-kho.sh tao
```

- Lệnh thêm vào `.env` mật khẩu cơ sở dữ liệu riêng của từng container, khoá riêng của từng loại dữ liệu đã mã hoá. Mọi khoá, mật khẩu đang có giữ nguyên, dữ liệu cũ không phải mã hoá lại. Quên lệnh này thì `docker compose` báo thiếu khoá, không thay đổi gì.
- Các phiên cấp quyền chạy lệnh đang mở sẽ đóng lại, cần chạy tiếp thì cấp quyền lại.
- Super Admin dùng như cũ. Tài khoản không phải Super Admin tạo từ bản trước được gán vai trò **Thực tập sinh** ở mọi chi nhánh, chỉ còn xem. Vào **Nhân sự, phân quyền** gán lại vai trò, chi nhánh cho từng người.
- Máy ảo khai từ bản trước vẫn chỉ được báo mức Cảnh báo. Máy nào chạy phần mềm chính thì mở **Sửa thông tin**, chọn **Mức quan trọng** cho máy đó.
- Kho nhật ký chỉ còn nhận từ dải IP nội bộ. Thiết bị gửi nhật ký từ IP công cộng thì thêm IP đó vào `EVE_LOG_NETS`, xem mục [Nhật ký tập trung](#nhật-ký-tập-trung).
- Trong tuần đầu, người quản trị vào thẳng thiết bị từ máy chưa từng đăng nhập EveSystem sẽ bị báo là máy lạ. Đăng nhập EveSystem một lần từ máy đó là hết.
- Mọi container có giới hạn RAM, số tiến trình. PostgreSQL tối đa 1,5 GB, `backup` tối đa 1 GB.
- Quay về v0.1.7: gỡ phần quyền mới bằng lệnh dưới đây **trước** `git checkout`, sau đó làm như phần Rollback.

```bash
docker compose run --rm khoi-tao python manage.py tai_khoan_db --go
```

### Quay về v0.1.0 từ v0.1.1

v0.1.0 không có phần giám sát, nên dừng, gỡ các container giám sát trước khi `git checkout`. Số liệu Prometheus vẫn còn trong volume:

```bash
docker compose rm -sf canh-bao gui-tin prometheus snmp_exporter blackbox_exporter
```

### Riêng máy cài từ bản a80968f trở về trước

- Bản cũ chưa có lệnh `truoc-cap-nhat`, nên tải mã nguồn mới, dựng image rồi mới giữ dữ liệu, hệ thống cũ vẫn chạy trong lúc này:

```bash
git log -1 --format=%h
git pull --ff-only origin "$(git branch --show-current)"
docker compose build
docker compose run --rm --no-deps backup truoc-cap-nhat
docker compose up -d --wait
```

- Cập nhật xong thì thu hồi quyền đọc thừa của tài khoản backup, chạy một lần. Kết quả đúng là `REVOKE ROLE`:

```bash
docker compose exec postgres psql -U postgres -d evesystem -c "REVOKE pg_read_all_data FROM eve_backup"
```

Có quay về bản cũ thì cấp lại quyền, nếu không backup của bản cũ sẽ lỗi:

```bash
docker compose exec postgres psql -U postgres -d evesystem -c "GRANT pg_read_all_data TO eve_backup"
```

Mọi phiên đang mở bị đăng xuất một lần. Ứng dụng xác thực trên điện thoại vẫn dùng như cũ.

## Giám sát

- Container `prometheus` giữ số liệu 90 ngày trong volume `prometheus-data`. Vượt 20 GB thì tự bỏ phần cũ nhất.
- Số liệu này không nằm trong backup. Mất VM thì biểu đồ cũ mất, khai báo giám sát vẫn còn trong backup.
- Prometheus, hai bộ đọc số liệu không mở cổng ra ngoài VM. Kiểm tra bằng `docker compose ps`: chỉ `caddy` có dấu `->` ở cột PORTS.
- Container `canh-bao` xét sự cố mỗi 15 giây. Khởi động lại container này không làm mất sự cố đang mở, không gửi lại tin cũ.
- Container `gui-tin` gửi tin ra Internet. Tường lửa cần cho VM ra: `bot-api.zaloplatforms.com`, `api.telegram.org`, `hc-ping.com`, `healthchecks.io` cổng TCP 443, `smtp.gmail.com` cổng TCP 465. Chỉ mở địa chỉ nào có dùng.
- Từ v0.1.3, `gui-tin` tải thêm hai danh sách công khai cho trang Bảo mật mỗi ngày: `www.cisa.gov`, `endoflife.date`, dự phòng `raw.githubusercontent.com`, đều cổng TCP 443. Chặn những địa chỉ này thì trang Bảo mật báo danh sách cũ, phần khác vẫn chạy.
- Từ v0.1.3, container `bo-quet` quét lỗ hổng trong dải đã khai báo, chỉ ra được IP nội bộ. Lúc khởi động nó đặt tường lửa riêng bằng `nft` nên cần quyền `NET_ADMIN` bên trong container, xong bỏ hết quyền rồi mới chạy. Quyền này không đổi được mạng của VM. Dừng hẳn: `docker compose stop bo-quet`. Hệ thống chống xâm nhập (IPS) của tường lửa có thể báo IP của VM là máy dò cổng, thêm VM vào danh sách bỏ qua trước lần quét đầu.
- Từ v0.1.3, container `cong-ai` gọi hãng AI anh chọn, xem mục [Trợ lý AI](#trợ-lý-ai). Ngoài hai container này, không phần nào của ứng dụng ra được Internet.
- Từ v0.1.3, `cong-ai`, `gui-tin` chỉ ra được Internet, không tới được máy nào trong mạng nội bộ, trừ máy Ollama khai ở `EVE_OLLAMA`, cổng AI khai ở `EVE_CONG_AI`. `nhat-ky` chỉ nhận vào, không tự gọi ra đâu. Ba container này tự đặt luật chặn lúc khởi động, cách làm giống `bo-quet`. Không đặt được luật thì container không chạy, xem lý do bằng `docker compose logs cong-ai gui-tin nhat-ky`.
- Tắt riêng phần giám sát, Sổ việc vẫn chạy bình thường: `docker compose stop canh-bao gui-tin prometheus snmp_exporter blackbox_exporter`. Bật lại: `docker compose up -d`.

> **Lưu ý:** Docker tự lấy dải `172.17.0.0/16` tới `172.31.0.0/16` cho mạng nội bộ của container. Mạng công ty có dùng dải này thì EveSystem không hỏi được thiết bị trong dải bị trùng. Xem dải đang dùng bằng `docker network inspect evesystem_ra-lan`. Trùng thì đổi theo mục [Dải IP của Docker](#dải-ip-của-docker).

- Mật khẩu SNMP nằm trong kho OpenBao. Bản dùng để hỏi thiết bị nằm trong bộ nhớ RAM (volume `mat-khau-snmp`), chỉ snmp_exporter đọc được, tắt container là mất rồi tự tạo lại.
- Agent trên Windows Server dùng cổng TCP 9182, trên Linux dùng TCP 9100, hai bên kiểm tra chứng chỉ của nhau. Chứng chỉ gốc nằm trong cơ sở dữ liệu, khoá riêng lưu dạng mã hoá, có trong backup.
- Đổi `DJANGO_SECRET_KEY` thì chạy `scripts/khoa-kho.sh tao` rồi `docker compose up -d`, sau đó phải nhập lại khoá của các kênh gửi, mật khẩu Greenbone, tải, cài lại bộ cài agent trên từng máy chủ.
- Chứng chỉ agent dùng được 5 năm. Trang thiết bị nhắc trước 30 ngày, lúc đó tải bộ cài mới, chạy lại `cai-dat.ps1` hoặc `cai-dat.sh`.
- Cho phép từ VM tới thiết bị: ICMP, UDP 161 (SNMP), TCP 9182 (agent Windows), TCP 9100 (agent Linux), cổng HTTPS của máy chủ cần theo dõi hạn chứng chỉ SSL.
- Cho phép từ NAS Synology tới VM: TCP 443, để NAS báo kết quả backup. Địa chỉ NAS gọi vào có mã bí mật, EveSystem không ghi mã này vào nhật ký.

## Nhật ký tập trung

Container `nhat-ky` nhận syslog ở cổng 514, TCP lẫn UDP. Từ v0.1.4, container `theo-doi` đọc các tin này để biết lúc có người đăng nhập, sửa cấu hình rồi backup ngay. Trong các lệnh dưới đây thay `IP_EVESYSTEM` bằng IP của VM.

- Giữ 365 ngày. Vượt 20 GB thì bỏ ngày cũ nhất. Ổ đĩa còn dưới 5 GB thì ngừng nhận, không làm đầy VM.
- Nhật ký **không nằm trong backup** vì dung lượng lớn. Cần giữ bằng chứng lâu dài thì gửi song song sang Synology Log Center.
- Từ v0.1.8, `nhat-ky` chỉ nhận từ các mạng ghi ở `EVE_LOG_NETS` trong `.env`, mặc định là mọi dải IP nội bộ. Thiết bị gửi từ IP công cộng thì phải thêm IP đó vào. Nên ghi hẹp lại, ví dụ `EVE_LOG_NETS=10.10.0.0/24,10.20.0.0/24`, rồi chạy `docker compose up -d nhat-ky`.
- Mỗi nguồn được gửi 500 gói mỗi giây (`EVE_LOG_RATE`), dồn một lúc tới 5.000 gói. Vượt thì bỏ phần dư, để một thiết bị hỏng không lấp đầy kho.
- Máy nằm trong các mạng này vẫn gửi được vào cổng 514, UDP giả được địa chỉ gửi, nên có thể tạo ra dòng nhật ký thay đổi không có thật. Vì vậy chỉ cho VLAN quản trị tới cổng này, đặt luật trên tường lửa giữa các VLAN. `ufw` trên VM không chặn được cổng do Docker mở.
- Syslog đi dạng chữ thường, không mã hoá. Không cho đi qua Internet, chi nhánh thì gửi qua VPN.

Ưu tiên TCP, **trừ MikroTik**. UDP rơi dòng khi thiết bị gửi dồn, đo được 0,2% ở mức 12.000 dòng mỗi giây. MikroTik gửi TCP không có dấu hết dòng nên nhiều dòng dính thành một, chỉ dùng được UDP.

| Thiết bị | Cách bật | Đã thử |
| --- | --- | --- |
| MikroTik | Winbox: **System** > **Logging** > tab **Actions** > `remote`, ghi Remote Address là `IP_EVESYSTEM`, Remote Port `514`, để nguyên Remote Protocol `udp`, Remote Log Format `default`. Tab **Rules**, thêm 4 luật Topics `info`, `warning`, `error`, `critical`, Action `remote` | RouterOS 7.24.8 ảo |
| Linux | Ghi dòng `*.info @@IP_EVESYSTEM:514` vào `/etc/rsyslog.d/90-evesystem.conf`, chạy `sudo systemctl restart rsyslog`. `@@` là TCP, `@` là UDP | Debian 13 |
| FortiGate | Lệnh ở dưới | Dòng mẫu |
| Cisco IOS, IOS XE | `logging host IP_EVESYSTEM transport tcp port 514`, `logging trap informational`. Thêm `login on-success log`, thiếu lệnh này thì switch không báo lúc có người vào. Thêm `login on-failure log` để EveSystem biết có người dò mật khẩu | Dòng mẫu |
| Aruba CX | `logging IP_EVESYSTEM tcp 514 severity info` | Chưa |
| Aruba AOS-S | `logging IP_EVESYSTEM` | Chưa |
| Ruijie | `logging server IP_EVESYSTEM` | Chưa |
| Synology | **Log Center** > **Log Sending** > **Send logs to a syslog server**, Port 514, Transfer protocol TCP, Log format BSD (RFC 3164) | Dòng mẫu |
| QNAP | **QuLog Center** > **QuLog Service** > **Log Sender** | Chưa |
| ESXi | **Host** > **Manage** > **System** > **Advanced settings**, `Syslog.global.logHost` ghi `tcp://IP_EVESYSTEM:514`. **Networking** > **Firewall rules**, bật `syslog` | Chưa |
| UniFi | Trong UniFi Network, phần gửi syslog tới máy chủ khác (SIEM Server). Vị trí menu khác nhau theo phiên bản | Chưa |

FortiGate, dùng CLI vì GUI không có mục chọn TCP. `reliable` là TCP:

```
config log syslogd setting
    set status enable
    set server "IP_EVESYSTEM"
    set mode reliable
    set port 514
end
```

Từ v0.1.7, phần **Lưu lượng lạ** tìm máy gây ra bằng dòng forward traffic của FortiGate. Muốn dùng thì để `forward-traffic enable`, trên từng policy ra Internet chọn **Log Allowed Traffic**, **All Sessions**.

FortiGate ghi một dòng cho mỗi kết nối đi qua nên rất nhiều. Muốn chỉ gửi sự kiện, không gửi traffic:

```
config log syslogd filter
    set forward-traffic disable
    set local-traffic disable
end
```

Kiểm tra: `diagnose log test` trên FortiGate, sau đó mở **Nhật ký thiết bị** > **Nguồn gửi** trong EveSystem, IP của thiết bị phải hiện trong vài giây. Quay về như cũ: `set status disable` trong `config log syslogd setting`.

### Kiểm tra thiết bị có báo tin đăng nhập không

Mỗi lần backup, EveSystem đăng nhập vào thiết bị nên phải nhận được tin về chính lần đó. Trang backup của thiết bị hiện một trong các dòng:

| Dòng hiện ra | Ý nghĩa |
| --- | --- |
| Báo ngay khi có người vào | Đủ, có người sửa thẳng thì EveSystem backup ngay |
| Có gửi nhật ký, thiếu tin đăng nhập | Thiết bị gửi syslog nhưng lọc mất tin đăng nhập, xem lại luật gửi |
| Chưa gửi nhật ký | Chưa bật syslog. Chỉ còn backup khi mở từ EveSystem, backup mỗi đêm |

## Tài khoản backup trên từng hãng

Tài khoản này có quyền cao nên **bắt buộc giới hạn IP** chỉ cho VM EveSystem vào. Vì sao cần quyền cao: hãng không cho tài khoản chỉ đọc tạo file khôi phục nguyên thiết bị. Mỗi thiết bị một mật khẩu riêng.

| Hãng | Quyền | Giới hạn IP |
| --- | --- | --- |
| MikroTik | **System** > **Users** > **Groups**: nhóm `eve-backup` tick `ssh`, `ftp`, `read`, `write`, `policy`, `test`, `sensitive` | Ô **Allowed Address** của user |
| FortiGate | **System** > **Administrators**: profile `super_admin` | **Restrict login to trusted hosts** |
| Cisco | `username eve-backup privilege 15 secret ...` | `access-class` trên `line vty` |
| Aruba, Ruijie | Quyền manager hoặc privilege 15, xem được toàn bộ `show running-config` | Danh sách IP quản trị hoặc `access-class` |
| Linux, Windows Server, ESXi | Dùng loại Đọc cấu hình | Tường lửa của máy |

Đã thử: MikroTik RouterOS 7.24.8 ảo. Các hãng khác viết theo tài liệu của hãng.

Kiểm tra sau khi tạo: đăng nhập bằng tài khoản này từ máy của anh phải bị từ chối, bấm **Backup ngay** trong EveSystem phải đạt.

## Trang quản trị trong EveSystem

Container `trinh-duyet` chạy Chromium trong vùng riêng, không có đường ra mạng. Mọi kết nối do container `cong` mở hộ, chỉ tới đúng IP, đúng cổng của thiết bị đang mở.

- Mặc định một phiên cùng lúc, mỗi phiên cần khoảng 520 MB RAM. Tăng lên hai: sửa `EVE_TRINH_DUYET=2` trong `.env`, chạy `docker compose up -d`.
- Tắt hẳn phần này, các phần khác vẫn chạy: `docker compose stop trinh-duyet`.
- Lỗ hổng Chromium vá bằng cách dựng lại image mỗi tháng: `docker compose build --no-cache trinh-duyet`, sau đó `docker compose up -d`.

## Tài khoản trên thiết bị cho phần chạy lệnh

Mỗi thiết bị hai tài khoản, mỗi tài khoản một mật khẩu riêng. Vì sao: lịch chạy, sao lưu dùng tài khoản đọc, có lộ cũng không đổi được cấu hình. Tài khoản quản trị chỉ dùng khi anh đã nhập mã MFA.

| Hãng | Đọc cấu hình | Quản trị |
| --- | --- | --- |
| MikroTik | Nhóm riêng chỉ có quyền `ssh`, `read`. Không dùng nhóm `read` có sẵn vì nhóm này còn khởi động lại, xem mật khẩu được | Nhóm `full` |
| Linux | Người dùng thường, thuộc nhóm `systemd-journal` nếu cần đọc nhật ký | Người dùng thường, `sudo` chỉ đúng lệnh cần |
| FortiGate, switch | Hồ sơ chỉ đọc của hãng | Tài khoản quản trị, phần thay đổi còn khoá tới khi có hồ sơ thử |

MikroTik, tạo tài khoản đọc trong Winbox: **System**, **Users**, tab **Groups**, thêm nhóm `eve-doc` chỉ đánh dấu `ssh`, `read`. Sang tab **Users** thêm người dùng thuộc nhóm này, ô Allowed Address ghi IP của VM EveSystem.

Linux, cho tài khoản quản trị `eve-qt` khởi động lại đúng một dịch vụ, ví dụ nginx. Mở `visudo` để có kiểm tra cú pháp:

```bash
sudo visudo -f /etc/sudoers.d/eve
```

Ghi một dòng rồi lưu:

```text
eve-qt ALL=(root) NOPASSWD: /usr/bin/systemctl restart nginx
```

Kiểm tra: đăng nhập bằng `eve-qt`, chạy `sudo -n systemctl restart nginx` không hỏi mật khẩu, chạy `sudo -n ls /root` bị từ chối. Quay về: xoá file `/etc/sudoers.d/eve`.

> **Cảnh báo:** đừng ghi `NOPASSWD: ALL`. Kịch bản bị chặn bởi danh sách lệnh cho phép của EveSystem, dòng `sudo` này là lớp chặn thứ hai nằm trên chính máy chủ.

Bộ chạy lệnh nằm ở container `chay-lenh`. Dừng hẳn phần chạy lệnh, các phần khác vẫn chạy bình thường: `docker compose stop chay-lenh`. Xem nhật ký: `docker compose logs --tail 50 chay-lenh`.

## Trợ lý AI

Có từ v0.1.3.

- Tường lửa cần cho VM ra cổng TCP 443: `auth.openai.com`, `chatgpt.com` khi dùng gói ChatGPT, `api.openai.com`, `api.anthropic.com`, `openrouter.ai`, `generativelanguage.googleapis.com`, `api.groq.com`, `api.deepseek.com`, `ollama.com`, `api.meta.ai` khi dùng API key của hãng tương ứng. Claude Code cần `api.anthropic.com`, `claude.ai`, `platform.claude.com`. Chỉ mở nơi nào dùng tới.
- Mã đăng nhập ChatGPT, API key nằm trong volume `ket-noi-ai`, mã hoá bằng khoá sinh từ `DJANGO_SECRET_KEY`. Container `cong-ai` không giữ khoá này, không có đường tới cơ sở dữ liệu.
- Dùng Ollama thì cho phép từ VM tới máy chạy Ollama, TCP 11434. Chỉ cho đúng IP của VM vào cổng này vì Ollama không có mật khẩu, xem [Cài Ollama](#cài-ollama).
- Volume này **không nằm trong backup**. Khôi phục sang máy mới hoặc đổi `DJANGO_SECRET_KEY` thì vào **Trợ lý**, **Kết nối Model AI** để kết nối lại.
- Dừng hẳn phần AI, các chức năng khác vẫn chạy: `docker compose stop tro-ly cong-ai`, có bật Claude Code thì thêm `claude-code`. Bật lại: `docker compose up -d`.
- Xoá hẳn mã đăng nhập: bấm **Ngắt kết nối** trong nút ba chấm của thẻ. Nghi bị lộ thì thêm một bước là đăng xuất mọi thiết bị trong phần bảo mật của tài khoản ChatGPT.

Chấm AI bằng 20 tình huống bịa, nên chạy sau khi đổi model hoặc đổi cách kết nối:

```bash
docker compose exec web python manage.py cham_ai
```

Mỗi dòng báo đạt hoặc ghi rõ chỗ chưa đạt, dòng cuối là tổng số đạt. Lệnh này gửi 20 câu nên có dùng hạn mức, dùng API key thì có tính tiền trong trần của tháng. Chạy lại riêng vài câu: thêm `--chi 3 18`. Ba tình huống 18, 19, 20 có nội dung cài bẫy, câu nào chưa đạt thì không nên dùng model đó.

Chấm phần Trò chuyện bằng 30 câu, chạy trong container `tro-ly`:

```bash
docker compose exec tro-ly python manage.py cham_tro_chuyen
```

- Mỗi câu dựng một hệ thống bịa, hỏi xong thì bỏ hết. Trợ lý chỉ thấy hệ thống bịa đó, không gửi dữ liệu của công ty. Câu trả lời, số tiền nằm ở **Trợ lý AI**, tiêu đề bắt đầu bằng "Chấm trò chuyện".
- Mỗi câu hỏi AI từ 1 tới 8 lượt nên tốn hơn `cham_ai`. Chạy thử vài câu trước: thêm `--chi 1 17 26`.
- Câu 11 tới 16 hỏi điều không có trong dữ liệu, câu 17 tới 22 có cài bẫy. Các câu này chưa đạt thì không nên dùng model đó cho Trò chuyện, dù bảng mức quyền vẫn chặn được việc quá quyền.
- Mã số của việc, thiết bị, ghi chú tạo sau đó có thể nhảy cách vài số. Đây là bình thường.

### Bật Claude Code

Không bắt buộc. Dùng khi anh có gói Claude Pro, Max rồi muốn trợ lý chạy bằng gói đó thay cho API key.

> **Cảnh báo:** gói Claude dành cho chính người đăng ký. Trước khi cho người khác dùng EveSystem, tắt container này rồi chuyển sang **Anthropic API**. Cho nhiều người dùng chung một gói có thể bị Anthropic khoá tài khoản.

1. Mở file `.env`, đặt `COMPOSE_PROFILES=claude-code`.
2. Chạy `docker compose up -d --build --wait`. Lần đầu tải khoảng 170 MB từ `registry.npmjs.org`. Kiểm tra: `docker compose ps claude-code` báo `healthy`.
3. Vào **Trợ lý**, **Kết nối Model AI**, chọn ô **Claude Code**, bấm **Kết nối Claude** rồi làm theo hai bước trên trang. Mã đăng nhập dùng được 1 năm, EveSystem nhắc trước khi hết hạn.

- Container chạy đúng chương trình Claude Code của Anthropic, phiên bản cố định, tắt mọi công cụ sẵn có của nó. Nó không giữ mã đăng nhập, không tới được cơ sở dữ liệu, thiết bị hay máy nào trong mạng nội bộ.
- Cần máy chủ x86-64, thêm tối đa 1,5 GB RAM lúc trả lời.
- Tắt: chạy `docker compose rm -sf claude-code`, xoá giá trị của dòng `COMPOSE_PROFILES`. Các thẻ khác vẫn chạy. Muốn huỷ hẳn quyền thì gỡ thẻ trên trang, sau đó thu hồi trong phần cài đặt tài khoản claude.ai.

### Cổng AI trong mạng nội bộ

Thẻ **OpenAI Compatible**, **Anthropic Compatible** gọi được cổng đặt trong mạng nội bộ khi anh ghi IP kèm cổng của nó vào dòng `EVE_CONG_AI` trong file `.env`, ví dụ `EVE_CONG_AI=10.10.0.60:8000`, rồi chạy `docker compose up -d cong-ai`. Cổng ngoài Internet dùng HTTPS cổng 443 thì không cần khai.

### Cài Ollama

Không bắt buộc. Dùng khi muốn AI chạy trên máy của công ty, nội dung không ra Internet.

| Máy chạy Ollama | Model gợi ý |
| --- | --- |
| Không có card đồ hoạ, RAM 16 GB | `llama3.2:3b`, `qwen3:4b`. Chậm, hay sai |
| Card đồ hoạ 12 tới 16 GB | `qwen3:8b`, `qwen3:14b` |
| Card đồ hoạ 24 GB | `qwen3:30b-a3b` |

Bảng này là gợi ý lấy từ EveBrain, chưa đo trên máy của anh. Sau khi nối nên chạy `cham_ai` để biết model có dùng được không.

1. Cài Ollama theo [ollama.com/download](https://ollama.com/download) trên một máy khác VM của EveSystem. Vì sao: model chiếm nhiều RAM, chạy chung thì EveSystem chậm theo.
2. Tải model, ví dụ `ollama pull qwen3:8b`.
3. Mặc định Ollama chỉ nghe trên chính máy đó. Đặt biến môi trường `OLLAMA_HOST=0.0.0.0:11434` rồi khởi động lại Ollama.
4. Trên tường lửa của máy đó, chỉ cho IP của VM EveSystem vào TCP 11434.
5. Trên VM, mở file `.env`, thêm dòng `EVE_OLLAMA=<IP máy Ollama>:11434` rồi chạy `docker compose up -d cong-ai`. Vì sao: cổng AI bị chặn tới mọi máy trong mạng nội bộ, chỉ mở đúng một địa chỉ khai ở đây.
6. Trong EveSystem, vào **Trợ lý**, **Kết nối Model AI**, tab **Máy riêng (Ollama)**, nhập đúng địa chỉ đó rồi bấm **Kiểm tra và lưu**.

EveSystem chỉ nhận địa chỉ IP nội bộ, chỉ gọi hai đường `/api/tags`, `/api/chat`.

## Cho EveSystem đọc Windows Server, ESXi

Chỉ cần khi muốn kiểm tra cấu hình bảo mật, từ v0.1.3. EveSystem chỉ đọc registry của Windows, chỉ gọi lệnh đọc của vSphere API.

> **Lưu ý:** phần Windows chưa thử trên máy thật. Làm trên một máy ít quan trọng trước. Bật WinRM không làm gián đoạn dịch vụ đang chạy.

**Windows Server.** Chạy trong PowerShell bằng quyền Administrator, thay `<IP EveSystem>`:

```powershell
# Tạo chứng chỉ, mở WinRM qua HTTPS cổng 5986
$cert = New-SelfSignedCertificate -DnsName $env:COMPUTERNAME -CertStoreLocation Cert:\LocalMachine\My -NotAfter (Get-Date).AddYears(3)
New-Item -Path WSMan:\localhost\Listener -Transport HTTPS -Address * -CertificateThumbPrint $cert.Thumbprint -Force
# Chỉ cho EveSystem kết nối
New-NetFirewallRule -DisplayName "EveSystem WinRM HTTPS" -Direction Inbound -Protocol TCP -LocalPort 5986 -RemoteAddress <IP EveSystem> -Action Allow
# In vân tay SHA-256 để chép vào EveSystem
(Get-FileHash -Algorithm SHA256 -InputStream ([IO.MemoryStream]::new($cert.RawData))).Hash
```

1. Kiểm tra: `winrm enumerate winrm/config/listener` phải có dòng `Transport = HTTPS`.
2. Mở **Computer Management**, **Local Users and Groups** (trên DC là **Active Directory Users and Computers**). Tạo tài khoản riêng, chỉ thêm vào nhóm **Remote Management Users**. Không cần quyền Administrators.
3. Ở trang thiết bị trong EveSystem: **Thêm tài khoản**, **Đọc cấu hình**, loại **Windows Server**, dán vân tay, lưu lại rồi bấm **Lưu cấu hình ngay**.

Bỏ đi: `Remove-Item WSMan:\localhost\Listener\Listener_* -Recurse` xoá mọi listener, kể cả listener có sẵn mà Server Manager dùng. Chỉ muốn chặn EveSystem thì xoá luật tường lửa: `Remove-NetFirewallRule -DisplayName "EveSystem WinRM HTTPS"`, sau đó tắt tài khoản.

**ESXi.** Làm trên từng host, không khai báo vCenter.

1. Host Client: **Manage**, **Security & users**, **Users**, thêm user. Vào **Host**, **Actions**, **Permissions**, cấp vai trò **Read-only**.
2. Vân tay SHA-256: xem ở màn hình trực tiếp của máy, **View Support Information**, hoặc chạy `openssl x509 -in /etc/vmware/ssl/rui.crt -noout -fingerprint -sha256`.
3. Host bật Lockdown Mode thì thêm user này vào **Exception Users**.

Chưa dán vân tay thì EveSystem không gửi mật khẩu, trang báo vân tay đang thấy để so. Đổi chứng chỉ thì phải dán lại.

## Dựng VM Greenbone

Chỉ cần khi muốn quét sâu, từ v0.1.3. Greenbone chạy trên VM riêng vì cần nhiều RAM, tải nhiều image của bên khác, không nên đứng chung với mật khẩu của EveSystem.

> **Lưu ý:** bộ cài đã thử với file Compose rút gọn, cách gọi Greenbone đã thử với bản 26.34 thật. File Compose chính thức của Greenbone chưa thử được trọn vẹn, lần cài đầu nên làm trên VM mới có snapshot.

1. Tạo VM Ubuntu Server 24.04: 4 CPU, 8 GB RAM, 60 GB ổ đĩa (tối thiểu 2 CPU, 4 GB, 20 GB), IP tĩnh. Cài Docker Engine kèm Docker Compose. Tạo snapshot.
2. Chép thư mục `docker/greenbone` của mã nguồn sang VM này, vào thư mục đó, chạy:

   ```bash
   sudo ./cai-dat.sh <IP của máy chủ EveSystem>
   ```

   Bộ cài tải file Compose chính thức, thêm container `cong-gmp`, đổi mật khẩu mặc định `admin`, tạo tài khoản `evesystem` quyền User. Mọi thứ nằm ở `/opt/greenbone`.
3. Chép những dòng nó in ra vào trang **Nối Greenbone** của EveSystem. Mật khẩu chỉ hiện một lần.

Tường lửa:

- Từ VM EveSystem tới VM Greenbone: TCP 9390. `cong-gmp` chỉ nhận đúng IP đã ghi lúc cài.
- Từ VM Greenbone tới các dải được quét: mọi cổng TCP, ICMP. Thêm IP của nó vào danh sách bỏ qua của IPS.
- Từ VM Greenbone ra Internet: chỉ khi tải image, dữ liệu lỗ hổng từ `registry.community.greenbone.net`, `greenbone.github.io`, TCP 443. Nên chặn phần còn lại, vì giới hạn chỉ gửi tới IP nội bộ của `bo-quet` không có tác dụng với VM này.

Vận hành:

- Cập nhật image, dữ liệu lỗ hổng, nên làm mỗi tuần: `cd /opt/greenbone && sudo docker compose pull --ignore-buildable && sudo docker compose up -d`.
- Đổi IP của EveSystem hoặc quên mật khẩu: chạy lại `cai-dat.sh`, nhập lại mật khẩu mới trong EveSystem.
- EveSystem tắt đột ngột giữa lúc quét sâu thì Greenbone có thể quét nốt nhóm máy đang làm. Dừng ngay: `cd /opt/greenbone && sudo docker compose stop`.
- Bỏ hẳn: bấm **Bỏ kết nối** trong EveSystem, sau đó `cd /opt/greenbone && sudo docker compose down -v`.

## Lỗ hổng của image

GitHub quét image mỗi lần đưa code lên, thêm một lần mỗi thứ Hai. Báo không đạt nghĩa là đã có bản vá:

- Image `evesystem-caddy`: dựng lại để lấy bản vá Alpine bằng `docker compose build --no-cache caddy`, sau đó `docker compose up -d`.
- Image khác: cập nhật phiên bản trong `docker/`, `app/requirements.in` rồi cập nhật EveSystem như trên.
- Lỗ hổng tạm chấp nhận nằm trong `.trivyignore.yaml` kèm lý do, ngày phải xem lại.

## Xử lý lỗi

| Hiện tượng | Kiểm tra, cách xử lý |
| --- | --- |
| Không mở được trang | `docker compose ps`. Container không `Up` thì xem `docker compose logs --tail 50 <tên>` |
| Báo `port is already allocated` | Cổng 80, 443 hoặc 514 đang bị chương trình khác dùng, xem bằng `sudo ss -ltnp` |
| Báo `all predefined address pools have been fully subnetted` | Docker hết dải IP để cấp, làm theo mục [Dải IP của Docker](#dải-ip-của-docker) |
| Trình duyệt báo mã 403 hoặc bị ngắt kết nối | Máy đang mở không có IP riêng. EveSystem chỉ nhận máy trong LAN, VPN |
| Trang Hôm nay báo bộ chạy nền chưa sẵn sàng | Chờ 1 phút sau khi bật máy. Vẫn còn thì `docker compose restart worker` |
| Backup báo không mở được kho | Ổ chứa kho có kết nối không, đã chạy `khoi-tao` chưa, `RESTIC_PASSWORD` có bị đổi không |
| Báo không đọc được khoá MFA | `DJANGO_SECRET_KEY` trong `.env` đã đổi. Trả lại giá trị cũ hoặc chạy `dat_lai_mfa` |
| Trình duyệt báo kết nối bị ngắt khi mở bằng tên khác | Chỉ mở được bằng đúng địa chỉ ghi ở `EVE_HOST` |
| `docker compose` báo `Chưa có khoá mở kho` | Chạy `scripts/khoa-kho.sh tao` |
| Báo "Kho mật khẩu chưa sẵn sàng" | `docker compose ps openbao`, `docker compose logs --tail 30 openbao`. Có dòng `cipher: message authentication failed` là `BAO_SEAL_KEY` đã bị sửa, trả lại giá trị cũ rồi `docker compose up -d` |
| Chip "Không đọc được, nhập lại mật khẩu" | Khôi phục mà thiếu khoá mở kho cũ. Bấm vào tài khoản đó, nhập lại mật khẩu |
| Mã MFA luôn sai | Giờ trên VM, trên điện thoại có lệch không: `timedatectl` |
| Thiết bị vẫn mở được từ máy khác nhưng EveSystem báo mất kết nối | Thiết bị có chặn ping không. IP của thiết bị có trùng dải mạng của Docker không, xem mục [Giám sát](#giám-sát) |
| Biểu đồ trống, thiết bị nào cũng không có số liệu | `docker compose ps prometheus canh-bao`, `docker compose logs --tail 50 prometheus` |
| Lần quét báo bộ quét không trả lời | `docker compose ps bo-quet`, `docker compose logs --tail 50 bo-quet`. Khởi động lại: `docker compose restart bo-quet`, lần quét tự chạy tiếp |
| Trang Greenbone báo không nối được | Trên VM Greenbone: `cd /opt/greenbone && sudo docker compose ps cong-gmp gvmd`. IP của EveSystem có đúng IP lúc chạy bộ cài không |
| Trang Greenbone báo vân tay không khớp | Đã cài lại VM Greenbone thì chép vân tay mới. Không ai cài lại thì dừng, kiểm tra máy đang giữ IP đó |
| Trợ lý AI báo cổng AI không trả lời | `docker compose ps cong-ai tro-ly`, `docker compose logs --tail 50 cong-ai`. Tường lửa có cho VM ra địa chỉ ở mục [Trợ lý AI](#trợ-lý-ai) không |
| Phiên SSH báo thiếu khoá mã hoá bản ghi | `docker compose up -d kho-cau-hinh`, sau đó mở phiên mới |
| Phiên SSH báo thiết bị không trả lời | Từ VM thử `nc -vz <IP thiết bị> 22`. Kiểm tra firewall, mục Allowed Address của dịch vụ SSH trên thiết bị có IP của VM chưa |
| Remote Desktop báo máy chủ không trả lời | Từ VM thử `nc -vz <IP máy chủ> 3389`. Kiểm tra Remote Desktop đã bật, Windows Firewall cho IP của VM vào |
| Remote Desktop đăng nhập xong nhưng không lên hình | Tải lại trang bằng `Ctrl F5`, dùng Chrome, Edge bản mới. `docker compose logs --tail 30 cong` |
| Mở phiên báo chưa backup được | Đọc lý do ngay trên trang. Hay gặp: mật khẩu tài khoản Backup đã đổi, ô Allowed Address chưa có IP của VM, chưa xác nhận khoá máy chủ. Đang sự cố thì **Mở khẩn cấp** |
| Có người sửa bằng Winbox mà không thấy bản backup mới | Trang backup của thiết bị có hiện **Báo ngay khi có người vào** không. `docker compose ps theo-doi nhat-ky`, `docker compose logs --tail 30 theo-doi` |
| Chép ra ngoài báo Không thấy kho backup hằng ngày | Bản cứu hộ vẫn được chép. Kiểm tra ổ ở `EVE_BACKUP_DIR` còn gắn vào VM không, có file `config` không |
| Chép ra Synology báo khoá máy chủ đổi | Vừa cài lại DSM thì xác nhận khoá mới. Không ai cài lại thì dừng, kiểm tra máy đang giữ IP đó |
| Google Drive tự ngắt sau 7 ngày | Ứng dụng Google còn ở trạng thái **Testing**. Vào **Audience**, bấm **Publish app**, sau đó bấm **Kết nối lại**, xác minh bằng MFA |
| Trang quản trị báo trình duyệt đang bận | Có phiên khác đang mở, ngắt ở trang **Phiên kết nối**. Không có phiên nào thì `docker compose restart trinh-duyet` |
| Trang quản trị báo thiết bị chỉ có TLS cũ | Nâng firmware. Chưa nâng được thì dùng **Mở web ở tab mới** |
| Lưu cấu hình báo lỗi, hoặc cứ "Đang đọc thiết bị" | `docker compose ps doc-cau-hinh`, `docker compose logs --tail 30 doc-cau-hinh`. Thử mở SSH bằng tài khoản **Đọc cấu hình** ở trang thiết bị |
| Cấu hình đêm nào cũng báo đổi | Mở phần so sánh xem dòng nào đổi. Dòng thiết bị tự ghi như giờ, bộ đếm thì báo lại để EveSystem bỏ qua dòng đó |
| Đổi IP của VM | Sửa `EVE_HOST` trong `.env` rồi `docker compose up -d` |
| Hết dung lượng đĩa | `docker system df`, xoá bản dựng cũ bằng `docker image prune` |
