# Hướng dẫn sử dụng EveSystem

Cài đặt, backup, khôi phục, xử lý lỗi xem ở [Cài đặt, vận hành](cai-dat-van-hanh.md).

## Đăng nhập

1. Mở `https://<IP hoặc tên miền của Eve>`. Lần đầu trình duyệt cảnh báo chứng chỉ, cách xử lý nằm trong [Cài đặt, vận hành](cai-dat-van-hanh.md#cảnh-báo-chứng-chỉ-trên-trình-duyệt).
2. Nhập tên đăng nhập, mật khẩu, mã 6 số từ ứng dụng xác thực trên điện thoại.
3. Lần đầu đăng nhập, màn hình hướng dẫn quét mã QR rồi hiện 8 mã dự phòng. Cất mã ở nơi an toàn, mỗi mã dùng được một lần khi không có điện thoại.

- Sai mật khẩu hoặc mã 5 lần từ cùng một máy thì khoá 15 phút. Từ v0.1.8, sai gộp từ nhiều máy lạ cũng bị khoá, máy từng đăng nhập trong 90 ngày vẫn vào được.
- Từ v0.1.8, đang dùng mà đổi mạng hoặc đổi trình duyệt thì nhập lại mã 6 số.
- Tự đăng xuất sau 30 phút không thao tác, tối đa 12 giờ mỗi lần đăng nhập.
- Hết phiên khi đang gõ dở thì nội dung vẫn còn trên màn hình: bấm **Đăng nhập ở tab mới** rồi quay lại bấm lưu.
- Từ lần đăng nhập trước có từ 5 lần nhập sai hoặc có lần bị tạm khoá thì trang **Hôm nay** hiện cảnh báo kèm đường dẫn tới nhật ký.
- Đổi mật khẩu, tạo lại mã dự phòng trong **Cài đặt**. Đổi mật khẩu thì các máy khác bị đăng xuất.

## Face ID, vân tay

Dùng khuôn mặt, vân tay hoặc Windows Hello thay cho mã 6 số. Mật khẩu vẫn phải nhập. Cần mở EveSystem bằng tên miền, máy đã tin chứng chỉ, xem [Tên miền nội bộ](cai-dat-van-hanh.md#tên-miền-nội-bộ).

1. Trên chính máy cần dùng, vào **Cài đặt**, bấm **Face ID, vân tay, mã MFA**, bấm **Đăng ký máy này**.
2. Đặt tên máy, nhập mật khẩu kèm mã 6 số, bấm **Tiếp tục**.
3. Bấm **Quét khuôn mặt, vân tay**. Xong thì EveSystem gửi tin báo ra các kênh đã bật.

- Từ lần sau, bấm **Dùng Face ID, vân tay** ở bước nhập mã khi đăng nhập, khi xem mật khẩu, khi tạo lại mã dự phòng.
- Mất máy thì vào danh sách này bấm **Gỡ máy**. Phiên đang mở bằng máy đó bị thoát ngay.
- Máy ghi "Đồng bộ sang các máy khác cùng tài khoản hãng": khoá nằm trong iCloud Keychain hoặc Google Password Manager, máy nào dùng chung tài khoản đó cũng xác minh được.
- Ảnh khuôn mặt, dấu vân tay không rời khỏi máy. EveSystem chỉ giữ khoá công khai, tối đa 10 máy cho mỗi tài khoản.
- Lệnh `dat_lai_mfa` trên VM gỡ luôn mọi máy đã đăng ký.

## Nhân sự, phân quyền (từ v0.1.8)

Menu **Cài đặt**, mục **Nhân sự, phân quyền**. Chỉ Super Admin mở được. Super Admin luôn toàn quyền nên không nằm trong các bảng ở đây.

### Tạo tài khoản cho nhân viên

1. Bấm **Tạo tài khoản**, nhập họ tên, email, chọn vai trò, chi nhánh.
2. Bấm **Tạo tài khoản, gửi email**. EveSystem gửi một email gồm tên đăng nhập, mật khẩu tạm, link kích hoạt qua hộp thư Gmail đã khai ở **Kênh gửi**.
3. Nhân viên mở link khi đang ở mạng công ty hoặc đã bật VPN, đặt mật khẩu mới, quét mã QR cài MFA, cất 8 mã dự phòng.
4. Super Admin nhận tin khi tài khoản được kích hoạt.

- Link dùng một lần, hết hạn sau 24 giờ. Quá hạn thì mở tài khoản đó, bấm **Gửi lại email kích hoạt**.
- Nhận tin kích hoạt mà nhân viên nói chưa mở link thì bấm **Khoá tài khoản** ngay.

### Vai trò, mức quyền

Có sẵn 4 vai trò: **Admin**, **IT Helpdesk**, **IT Support**, **Thực tập sinh**. Tab **Vai trò** để sửa, thêm vai trò mới, so các vai trò với nhau. Sửa vai trò thì mọi người giữ vai trò đó đổi theo.

Mỗi chức năng có một mức: Không thấy, Chỉ xem, Xem sửa, Xem sửa xoá, Toàn quyền. Không thấy thì menu, nút, đường dẫn của chức năng đó không hiện.

- **Quyền riêng một người:** mở nhân viên, tab **Quyền**, đánh dấu lại ô cần đổi rồi bấm **Lưu**. Đặt ngày ở **Quyền riêng tự thu về ngày** thì hết ngày đó tự trở lại đúng vai trò.
- **Quyền riêng ở một chi nhánh:** chọn chi nhánh phía trên bảng trước khi đánh dấu.
- **Chép quyền từ người khác:** lấy vai trò, quyền riêng, việc rủi ro. Không lấy chi nhánh.
- **Xem thử menu:** cho biết người đó nhìn thấy những mục nào.

### Chi nhánh

Nhân viên chỉ thấy, chỉ làm được với thiết bị, việc, sự cố, nhật ký của chi nhánh được giao. Cơ sở dữ liệu tự chặn phần còn lại, không chỉ ẩn trên trang. Ô **Giao cho** của công việc, kế hoạch cũng chỉ có người được giao chi nhánh đó.

### Việc rủi ro, xin duyệt

Sáu việc đặt riêng khỏi bảng quyền: xem mật khẩu thiết bị; chạy lệnh làm thay đổi thiết bị; khôi phục cấu hình; tắt giám sát, tắt cảnh báo; chép dán qua phiên RDP, trang quản trị; xuất dữ liệu ra file. Mỗi việc chọn **Không được**, **Phải xin duyệt** hoặc **Tự làm**.

1. Việc phải xin duyệt thì bấm vào sẽ mở trang ghi lý do. Admin của chi nhánh đó, Super Admin nhận được yêu cầu ở tab **Chờ duyệt**.
2. Duyệt xong, người xin bấm **Làm tiếp**. Mỗi lần duyệt chỉ dùng cho đúng việc, đúng thiết bị đó, trong 30 phút.
3. Không ai duyệt được yêu cầu của chính mình.

### Nghỉ việc, mất điện thoại, nghi lộ tài khoản

Mở nhân viên, tab **Tài khoản, MFA**:

- **Khoá tài khoản:** vào lại không được nữa, phiên đang mở bị ngắt. Lịch sử việc đã làm còn nguyên.
- **Đặt lại MFA:** dùng khi mất điện thoại, lần đăng nhập sau phải cài lại.
- **Kết thúc mọi phiên**, **Gửi email đặt lại mật khẩu:** dùng khi nghi lộ mật khẩu.

## Giờ hiển thị

- Mọi ngày giờ trong EveSystem, kể cả nhật ký kiểm toán, báo cáo, lịch việc định kỳ, đều là giờ Việt Nam.
- Đồng hồ ở đầu trang lấy giờ của máy chủ làm chuẩn. Máy đang xem để sai giờ hoặc sai múi giờ thì đồng hồ vẫn đúng.

## Bắt đầu với hệ thống trống

1. **Địa điểm**: thêm trụ sở, chi nhánh.
2. **Thiết bị**: thêm từng thiết bị hoặc nhập từ Excel.
3. **Quy trình**: đọc 5 mẫu có sẵn, sửa cho đúng công ty.
4. **Kế hoạch**: đặt lịch kiểm tra, bảo trì định kỳ.
5. **Ngày hết hạn**: ghi bản quyền, SSL, tên miền, hợp đồng.
6. Mỗi sáng mở **Hôm nay**, làm lần lượt việc quá hạn, việc hôm nay.

## Trang Hôm nay, ngày hết hạn

- **Hôm nay** cho biết việc quá hạn, việc tới hạn hôm nay, mục sắp hết hạn. Bấm **Làm việc này** để mở việc.
- Vào **Ngày hết hạn**, bấm **Thêm mục** để ghi bản quyền, chứng chỉ SSL, tên miền, hợp đồng. Ngày bảo hành ghi ở trang thiết bị, tự có trong danh sách.
- Mục còn không quá 60 ngày thì hiện trên trang Hôm nay, đổi màu khi còn 30 ngày, 7 ngày. Mục quá hạn vẫn hiện cho tới khi gia hạn hoặc ngừng theo dõi.
- Gia hạn xong thì bấm **Gia hạn**, ghi ngày mới. Ngày cũ nằm trong nhật ký kiểm toán.
- Chứng chỉ SSL: ghi thêm **Địa chỉ dùng chứng chỉ**, ví dụ `mail.congty.example` hoặc `10.0.0.5:8443`. EveSystem đọc ngày hết hạn từ chứng chỉ đang chạy mỗi 6 giờ, đổi chứng chỉ thì ngày tự đổi theo. Không đọc được thì giữ ngày cũ, ghi lý do ngay dưới tên mục.

## Sổ việc, ảnh, tra cứu

- **Ghi nhanh việc** có ở mọi trang, chỉ bắt buộc 3 mục: loại việc, thiết bị, nội dung. Việc chưa xong thì bỏ chọn **Đã làm xong, chốt luôn**.
- Việc đã chốt không sửa, không xoá được. Cần thêm thông tin thì dùng **Ghi bổ sung**. Cơ sở dữ liệu cũng chặn việc sửa.
- Việc tạo nhầm: mở việc, chọn **Không làm việc này**, ghi lý do. Việc đã huỷ không tính vào báo cáo, vẫn xem được khi lọc trạng thái **Đã huỷ**.
- Giờ xong nhỏ hơn giờ bắt đầu thì màn hình hỏi lại, đánh dấu xác nhận nếu đúng là việc làm qua nửa đêm.
- Ô tìm ở đầu trang tìm cả thiết bị lẫn việc, gõ không dấu cũng ra: `tuong lua` ra "tường lửa". Trang **Công việc** lọc theo từ khoá, loại, thiết bị, địa điểm, trạng thái, thời gian.
- Ảnh được trình duyệt thu nhỏ còn tối đa 1920 px, xoá vị trí GPS trước khi gửi. Máy chủ ghi lại ảnh lần nữa để loại dữ liệu ẩn.
- Mỗi lần gửi tối đa 5 ảnh, mỗi việc tối đa 20 ảnh. Ảnh tự xoá sau 12 tháng, phần chữ vẫn giữ.

## Địa điểm, thiết bị, nhập Excel

1. Vào **Thiết bị**, bấm **Địa điểm** để thêm trụ sở, chi nhánh trước.
2. Thêm từng thiết bị bằng **Thêm thiết bị** hoặc bấm **Nhập từ Excel**, tải file mẫu, điền rồi chọn file.
3. Màn hình xem trước cho biết dòng nào đúng, dòng nào lỗi kèm cách sửa. Chưa bấm **Nhập** thì dữ liệu chưa thay đổi.
4. Dòng lỗi tải về thành file riêng để sửa rồi nhập lại.

- Mỗi lần nhập tối đa 5 MB, 1.000 dòng. Chỉ nhận file `.xlsx`.
- Trùng tên với thiết bị đã có thì báo lỗi, trừ khi chọn **Cập nhật thiết bị đã có cùng tên**. Ô để trống thì giữ thông tin cũ.
- Thiết bị không xoá được, chỉ chuyển sang **Ngừng dùng** để giữ lịch sử. Chỉ Super Admin làm được.
- Không ghi mật khẩu thiết bị vào ô Ghi chú. Kho mật khẩu có từ v0.1.2.
- **Mã tài sản** để trống thì EveSystem tự đặt, ví dụ `TB-0042`. Mã đã có thì xoá trắng cũng không mất, tem đã dán vẫn đúng.

### Tủ rack, vị trí U

1. Vào **Thiết bị**, bấm **Tủ rack** để thêm tủ: tên, địa điểm, phòng, số U.
2. Ở trang sửa thiết bị, chọn **Tủ rack**, ghi **U thấp nhất** là vạch U dưới cùng mà thiết bị chiếm, **Số U chiếm** là chiều cao.

- U1 ở dưới cùng. Hai thiết bị đang dùng không xếp chồng được lên nhau, màn hình báo tên thiết bị đang chiếm chỗ.
- Thiết bị nằm trong tủ mà chưa rõ U, như thanh nguồn gắn dọc, thì để trống **U thấp nhất**.
- Thiết bị **Ngừng dùng** nhả chỗ trong tủ. Dùng trở lại mà chỗ cũ đã có thiết bị khác thì EveSystem báo để xếp lại.
- Tủ đang có thiết bị thì không đổi được địa điểm, không thu nhỏ được xuống dưới chỗ thiết bị đang nằm.

### Module gắn kèm

- Module rời như SFP, card mạng, nguồn phụ là một thiết bị có mã tài sản, ghi chú riêng, gắn vào một thiết bị chính.
- Mở thiết bị chính: **Thêm module** để tạo mới, **Gắn module có sẵn** để chọn module đã khai báo.
- Module luôn theo địa điểm của thiết bị chính. Chuyển thiết bị chính sang nơi khác thì module đi theo.
- Mở module: **Chuyển sang thiết bị khác** hoặc **Tháo ra**. Mỗi lần gắn, chuyển, tháo đều có ngày giờ, người làm trong mục **Gắn, tháo module**.
- Module không mang tiếp module khác.

### Tài khoản EveSystem dùng trên thiết bị

Chỉ Super Admin thêm, sửa, xem lại được. Trên trang thiết bị, thẻ **Tài khoản EveSystem dùng**, bấm **Thêm tài khoản**:

| Loại | Dùng để | Quyền cần cấp trên thiết bị |
| --- | --- | --- |
| Backup | EveSystem tự backup trước, sau mỗi thay đổi, tạo file khôi phục nguyên thiết bị | Quyền cao, chỉ cho IP của EveSystem đăng nhập. Xem [Tài khoản backup trên từng hãng](cai-dat-van-hanh.md#tài-khoản-backup-trên-từng-hãng) |
| Đọc cấu hình | Backup cấu hình dạng chữ, đọc bảng ARP, chạy kịch bản chỉ đọc, chạy theo lịch | Chỉ đọc |
| Quản trị | Mở phiên SSH, RDP khi có người bấm, chạy kịch bản có thay đổi, hoàn tác, khôi phục khi anh đã duyệt | Đủ để làm việc, mỗi thiết bị một mật khẩu riêng |

- Tường lửa, router, switch nên có đủ Backup, Quản trị. Linux, Windows Server, ESXi dùng Đọc cấu hình thay cho Backup là đủ.
- Mật khẩu nằm trong kho OpenBao, không hiện lại ở trang sửa. Để trống ô mật khẩu là giữ như cũ.
- Khoá SSH: chỉ dùng cho SSH, dán khoá riêng dạng OpenSSH, không đặt passphrase.
- **Hỏi mỗi lần, không lưu:** dùng cho thiết bị anh không muốn cất mật khẩu trong EveSystem.
- **Enable password:** chỉ Cisco, Ruijie, Aruba cần, khi đăng nhập xong còn phải gõ `enable`.

Xem lại mật khẩu, ví dụ để cắm dây console tại chỗ: bấm **Xem**, chọn lý do, nhập mật khẩu EveSystem kèm mã 6 số hoặc Face ID. Mật khẩu hiện 30 giây rồi ẩn, lần xem được ghi nhật ký kiểm toán, có tin báo qua kênh gửi cảnh báo.

### Mở SSH trong trình duyệt

Chỉ Super Admin dùng được. Thiết bị cần có IP quản trị, một tài khoản trong thẻ **Tài khoản EveSystem dùng**.

1. Ở trang thiết bị, bấm **Mở SSH**, chọn tài khoản, lý do, nhập mã 6 số hoặc dùng Face ID rồi bấm **Mở phiên**.
2. Lần đầu tới một thiết bị, EveSystem hiện dấu vân tay của khoá máy chủ SSH. So với thiết bị, đúng thì bấm **Đúng, xác nhận**.
3. Làm việc như trong PuTTY. Bôi đen rồi `Ctrl C` để sao chép, `Ctrl V` để dán. Điện thoại có hàng phím Tab, Esc, Ctrl C, mũi tên ở dưới.
4. Ghi kết quả vào ô **Ghi vào Sổ việc** rồi bấm **Lưu ghi chú**. Phiên chưa gắn với việc nào thì EveSystem tạo việc mới, việc này còn mở để anh chốt sau.
5. Xong bấm **Ngắt kết nối**.

| Điều cần biết | Chi tiết |
| --- | --- |
| Hỏi lại MFA, Face ID | Phiên đầu tiên, hiệu lực 15 phút cho các phiên sau. Muốn phiên nào cũng hỏi thì đổi ở **Cài đặt**, mục **Kết nối thiết bị** |
| Tự ngắt | Sau 15 phút không gõ, khi đăng xuất EveSystem, khi có người bấm ngắt ở trang **Phiên kết nối** |
| Bản ghi | Chữ hiện trên màn hình được ghi lại, mã hoá, giữ 90 ngày. Không ghi phím bấm nên mật khẩu gõ ở chỗ không hiện chữ thì không bị lưu. Lệnh có mật khẩu nằm ngay trong dòng lệnh thì vẫn nằm trong bản ghi |
| Enable password | Thiết bị có khai báo thì trang phiên có nút **Gõ enable**, EveSystem tự điền, không hiện mật khẩu |
| Khoá máy chủ SSH đổi | EveSystem dừng, chưa gửi mật khẩu, có tin báo khẩn cấp. Vừa thay thiết bị hoặc cài lại thì bấm **Bỏ khoá cũ** ở trang thiết bị, mở SSH lại để xác nhận khoá mới |
| Switch, router đời cũ | Báo "chỉ có thuật toán mã hoá cũ" thì nâng firmware. Không nâng được thì bật **Cho phép thuật toán mã hoá cũ** ở tài khoản thiết bị, chỉ nên dùng trong mạng quản trị riêng |

### Mở Remote Desktop trong trình duyệt

Dùng cho Windows Server. Không cần cài phần mềm, mật khẩu trên máy chủ không xuống trình duyệt.

Chuẩn bị trên máy chủ, làm một lần:

1. **System Properties**, tab **Remote**: chọn **Allow remote connections to this computer**, giữ dấu chọn **Allow connections only from computers running Remote Desktop with Network Level Authentication**. EveSystem chỉ nối tới máy có NLA.
2. Tài khoản riêng cho EveSystem nằm trong nhóm Remote Desktop Users hoặc Administrators.
3. Windows Firewall chỉ cho IP của VM EveSystem vào cổng 3389.

Khai báo trong EveSystem: ở thẻ **Tài khoản EveSystem dùng**, bấm **Thêm tài khoản**, chọn **Quản trị**, **Remote Desktop**. Tài khoản trong domain ghi dạng `CONGTY\ten`, tài khoản trên chính máy chủ ghi dạng `.\ten`.

Mở phiên: bấm **Mở Remote Desktop** ở trang thiết bị, các bước chọn lý do, xác thực, ghi chú giống SSH. Lần đầu EveSystem hiện **Thumbprint** của chứng chỉ. Trên máy chủ mở `certlm.msc`, vào **Remote Desktop**, **Certificates**, mở chứng chỉ, tab **Details** để so.

| Điều cần biết | Chi tiết |
| --- | --- |
| Phím | Ctrl Alt Del, phím Windows bấm ở cột bên phải vì máy tính của mình giữ hai phím này |
| Bộ nhớ tạm | Chỉ chuyển chữ, chỉ khi bấm **Gửi bộ nhớ tạm lên máy chủ** hoặc **Lấy bộ nhớ tạm về**. Không chuyển file, không nối ổ đĩa, máy in |
| Bản ghi | Không quay màn hình. EveSystem lưu người mở, giờ mở, giờ đóng, lý do, ghi chú. Cần xem đã làm gì thì xem Event Viewer trên máy chủ |
| Ngắt kết nối | Chương trình trên máy chủ vẫn chạy. Muốn thoát hẳn thì **Sign out** trong Windows trước |
| Chứng chỉ RDP đổi | Windows tự tạo chứng chỉ mới khoảng 6 tháng một lần, lúc đó EveSystem dừng, có tin báo. So lại Thumbprint, đúng thì bấm **Bỏ khoá cũ** ở trang thiết bị rồi mở lại |
| Không đăng nhập được | Máy chủ phải cho phép NTLM. Domain tắt hẳn NTLM, tài khoản nằm trong nhóm Protected Users thì EveSystem chưa mở được |

Trang **Phiên kết nối** có các phiên đang mở, lịch sử, bản ghi. Có người lạ đang vào thiết bị thì bấm **Ngắt mọi phiên**, sau đó đổi mật khẩu EveSystem.

### Mở trang quản trị (Web GUI) trong EveSystem

Dùng khi muốn sửa bằng Web GUI của FortiGate, MikroTik, switch, Synology mà vẫn được backup trước, backup sau, ghi nhật ký như phiên SSH.

1. Ở trang thiết bị, bấm **Mở trang quản trị**. Kiểm tra lại HTTPS hay HTTP, số cổng, chọn lý do, xác minh rồi bấm **Mở phiên**.
2. Lần đầu EveSystem hiện dấu vân tay SHA-256 của chứng chỉ trên thiết bị. So đúng thì bấm **Đúng, xác nhận**. Từ lần sau chứng chỉ đổi thì EveSystem dừng, báo cho anh.
3. Đăng nhập trên trang của thiết bị như bình thường. Dán mật khẩu: bấm **Gửi bộ nhớ tạm lên trang**, bấm vào ô mật khẩu rồi bấm `Ctrl V`.
4. Xong bấm **Ngắt kết nối**. Mọi dữ liệu trong trình duyệt đó bị xoá.

| Điều cần biết | Chi tiết |
| --- | --- |
| Đi được tới đâu | Chỉ đúng IP, đúng cổng của thiết bị đó. Không ra Internet, không sang thiết bị khác |
| File | Không tải lên, không tải xuống được. Cần nạp file, ví dụ firmware, thì bấm **Mở web ở tab mới**, nhớ bấm **Backup ngay** trước |
| Số phiên cùng lúc | Một. VM còn nhiều RAM thì tăng lên hai, xem [Cài đặt, vận hành](cai-dat-van-hanh.md#trang-quản-trị-trong-evesystem) |
| Tự ngắt | Sau 15 phút không thao tác |
| Bản ghi | Không quay màn hình, không lưu chữ gõ trên trang. EveSystem lưu người mở, giờ, lý do, phần cấu hình đã đổi |
| HTTP | Mật khẩu đi qua mạng nội bộ không mã hoá. Nên bật HTTPS trên thiết bị |
| Điện thoại | Xem, bấm được, không gõ chữ được |
| Winbox | Không mở được trong EveSystem. Sửa bằng Winbox thì EveSystem vẫn backup nhờ tin đăng nhập của thiết bị, xem mục dưới |

## Backup thiết bị

Menu **Thay đổi, backup**, mục **Backup thiết bị**. EveSystem tự lấy cấu hình trước, sau mỗi lần sửa, anh không phải nhớ.

| Khi nào | EveSystem làm gì |
| --- | --- |
| Mở phiên SSH, Remote Desktop, trang quản trị trong EveSystem | Đọc cấu hình mới từ thiết bị xong mới cho vào, kể cả khi vừa backup. Đóng phiên thì backup lại |
| Chạy kịch bản có thay đổi, hoàn tác, khôi phục | Backup trước, backup sau |
| Có người vào thẳng thiết bị bằng Winbox, Web GUI, SSH | Thiết bị báo tin đăng nhập, EveSystem backup ngay. Họ sửa xong 60 giây thì lấy thêm một bản |
| Mỗi đêm lúc 02:10 | Đọc lại mọi thiết bị để không sót thay đổi nào |

> **Lưu ý:** với Winbox, Web GUI mở ngoài EveSystem, bản backup có sau khi đăng nhập vài giây. Người sửa quá nhanh thì bản trước là bản gần nhất đang có, thường là bản đêm qua. Muốn chắc chắn có bản ngay trước khi sửa thì mở từ EveSystem.

### Bật cho một thiết bị

1. Trên thiết bị, tạo tài khoản backup theo [bảng từng hãng](cai-dat-van-hanh.md#tài-khoản-backup-trên-từng-hãng).
2. Ở trang thiết bị trong EveSystem, bấm **Thêm tài khoản**, chọn **Backup**, chọn **Loại thiết bị**, lưu lại.
3. Mở SSH một lần tới thiết bị để xác nhận khoá máy chủ, chưa có bước này thì EveSystem không gửi mật khẩu.
4. Bấm **Backup ngay** để thử.
5. Bật gửi nhật ký tới EveSystem theo [Nhật ký tập trung](cai-dat-van-hanh.md#nhật-ký-tập-trung). Trang backup của thiết bị phải hiện **Báo ngay khi có người vào**. Hiện chữ khác thì EveSystem chưa biết lúc có người vào sửa thẳng.

| Thiết bị | EveSystem lưu gì | Đã thử |
| --- | --- | --- |
| MikroTik | File chữ `.rsc`, file khôi phục `.backup` | RouterOS 7.24.8 ảo |
| FortiGate | File cấu hình đầy đủ, dùng được để Restore | Chưa |
| Cisco IOS, IOS XE, Cisco Business, Aruba, Ruijie | `running-config` | Chưa |
| Linux | Các file anh khai, cài đặt SSH, tường lửa | OpenSSH trên Debian |
| Windows Server, VMware ESXi | Danh sách cài đặt bảo mật, không khôi phục được từ bản này | Chưa thử Windows. ESXi trên máy giả lập vSphere |

Thiết bị không có trong danh sách, ví dụ UniFi Controller: tải file backup từ thiết bị rồi bấm **Nạp file**. File nạp tay có hiệu lực 24 giờ khi mở phiên.

### Chưa backup được thì sao

EveSystem không cho mở phiên, báo rõ lý do. Có hai cách:

- Sửa nguyên nhân rồi bấm **Backup ngay**, ví dụ mật khẩu tài khoản backup đã đổi.
- Đang sự cố thì bấm **Mở khẩn cấp**, ghi lý do. Lần nào cũng hỏi lại mã 6 số hoặc Face ID. Phiên này không có bản để quay về, lý do vào nhật ký kiểm toán.

### Xem, ghim, tải

- Mỗi bản giữ 1 năm. Cấu hình không đổi thì không thêm bản mới, chỉ ghi lại là bản đang có vẫn đúng. Bản mới nhất, bản đã ghim thì luôn giữ.
- **Ghim** bản cấu hình đang chạy ổn định, ví dụ "Trước khi đổi đường Internet", để không bao giờ bị xoá.
- **So sánh:** chọn hai bản. Mật khẩu, khoá VPN luôn được che, chỉ báo là có đổi. Dòng nào nghi có bí mật thì che cả dòng. File lớn hơn 2 MB vẫn được lưu, không so sánh trên trang.
- **Tải:** phải nhập lại mã 6 số hoặc Face ID, có nhật ký, có tin báo. File tải về không mã hoá, dùng xong thì xoá.

### Nhật ký thay đổi

Menu **Thay đổi, backup**, mục **Nhật ký thay đổi**. Mỗi lần cấu hình khác bản trước là một dòng: lúc nào, ai sửa, sửa bằng gì, từ địa chỉ nào, sửa những dòng nào.

- Mở từ EveSystem, chạy kịch bản, theo phiếu thì lý do có sẵn.
- Sửa thẳng trên thiết bị thì EveSystem nhắn hỏi lý do qua kênh cảnh báo. Bấm vào tin, ghi một câu rồi **Lưu lý do**.
- **Chưa có lý do:** lọc các lần chưa ai giải thích. Không phải người trong nhóm làm thì xem ai đã đăng nhập, đổi mật khẩu thiết bị.
- Nhiều lần sửa liên tiếp của cùng một người, cách nhau dưới 15 phút, gộp thành một dòng tới khi có lý do.
- **Chưa rõ ai sửa:** cấu hình đã khác từ trước khi mở phiên mà thiết bị không báo ai làm. EveSystem không tính cho người vừa mở phiên.

### Hoàn tác một lần sửa

Với MikroTik. Mở lần sửa trong **Nhật ký thay đổi**, bấm **Hoàn tác lần này**, xem lệnh ngược, xác minh rồi bấm **Duyệt, hoàn tác**. EveSystem backup trước, dùng chức năng Undo của RouterOS từng bước tới khi cấu hình trùng bản cũ, sau đó backup lại.

- Chỉ hoàn tác được lần sửa mới nhất. Đã có người sửa tiếp thì EveSystem dừng, không đụng gì.
- RouterOS không còn nhớ thao tác, ví dụ đã khởi động lại, thì không hoàn tác tự động được. Gõ tay các lệnh gợi ý hoặc khôi phục nguyên thiết bị.
- Hãng khác: trang hiện hai bản để đối chiếu, sửa lại bằng tay hoặc làm theo hướng dẫn khôi phục.

### Khôi phục nguyên thiết bị

Ở trang backup của thiết bị, bấm **Khôi phục** tại bản cần về.

> **Cảnh báo:** thiết bị khởi động lại, mạng đi qua nó mất khoảng 1 phút hoặc lâu hơn. Mọi thay đổi sau bản đó bị mất. Nên có đường vào dự phòng.

- **MikroTik:** duyệt bằng MFA rồi EveSystem tự nạp file `.backup`, chờ thiết bị lên lại, so với bản cũ. Chỉ nạp khi cùng model, cùng bản RouterOS.
- **FortiGate, Cisco, Aruba, Ruijie:** EveSystem hiện hướng dẫn từng bước kèm file để anh tự nạp. Các hướng dẫn này viết theo tài liệu của hãng, chưa thử trên thiết bị thật.

### Safe Mode khi mở SSH tới MikroTik

Phiên SSH bằng tài khoản Quản trị tự bật Safe Mode. Mất kết nối giữa chừng thì RouterOS tự bỏ các thay đổi chưa giữ, không bị nhốt ngoài thiết bị.

- Sửa xong, kiểm tra thấy ổn thì bấm **Giữ thay đổi**.
- Bấm **Ngắt kết nối** mà chưa giữ thì EveSystem hỏi lại.
- Lệnh có hơn 50 thay đổi, ví dụ `/import`, thì RouterOS tự thoát Safe Mode, trang sẽ báo.

### Bản cứu hộ, chép ra ngoài

EveSystem hỏng thì vẫn phải khôi phục được thiết bị. Vào **Backup thiết bị**, bấm **Bản cứu hộ, chép ra ngoài**.

1. Bấm **Đặt mật khẩu cứu hộ**. EveSystem tạo mật khẩu, chỉ hiện một lần. Cất một bản trong trình quản lý mật khẩu, một bản in để tủ khoá. Gõ lại mật khẩu từ nơi vừa cất, xác minh bằng MFA rồi bấm **Đã cất, dùng mật khẩu này**.
2. Mỗi ngày EveSystem đóng một file `.7z` gồm bản mới nhất của mọi thiết bị, các bản đã ghim, hướng dẫn khôi phục từng thiết bị. Tường lửa, router có bản mới thì đóng lại ngay.
3. Bật **Chép ra Synology**, **Chép ra Google Drive** theo hướng dẫn hiện ngay trên trang, chi tiết ở [Cài đặt, vận hành](cai-dat-van-hanh.md#chép-ra-synology-google-drive). Khai báo, sửa, kết nối lại đều phải xác minh bằng mật khẩu kèm MFA hoặc Face ID.
4. Bấm **Tải**, xác minh bằng MFA để tải thử một file, mở bằng 7-Zip trên máy tính của anh để chắc chắn mật khẩu đúng.

> **Cảnh báo:** mất mật khẩu cứu hộ thì không ai mở được các file này.

### In tem QR

1. Ở **Thiết bị**, lọc danh sách cần in rồi bấm **In tem QR**. In một thiết bị thì bấm nút này ở trang của thiết bị đó.
2. Chọn khổ nhãn, số bản, bỏ chọn thiết bị không in, bấm **Tải PDF để in**.
3. Mở file PDF, in ra máy in nhãn, chọn **Actual size**, không chọn **Fit**.

- Tem có mã QR, tên thiết bị, mã tài sản. Không có IP trên tem lẫn trong mã QR.
- Quét bằng điện thoại trong LAN hoặc VPN, đăng nhập xong thì mở đúng hồ sơ thiết bị.
- Khổ nhãn chọn lần cuối được nhớ riêng trên từng máy tính.
- Đổi tên miền của EveSystem thì phải in lại tem. Sửa tên thiết bị, mã tài sản thì tem cũ vẫn quét được.

## Phiếu thay đổi

Dùng cho việc có thể làm gián đoạn: đổi policy, nâng firmware, đổi VLAN, đổi đường Internet. Vào **Thay đổi**, bấm **Lập phiếu**.

| Bước | Việc cần làm |
| --- | --- |
| 1. Soạn phiếu | Thiết bị, lý do, ảnh hưởng, giờ làm. Bốn mục phải đủ: bản sao lưu cấu hình, cách quay về như cũ, đã báo người bị ảnh hưởng, đường vào dự phòng khi mất kết nối |
| 2. Duyệt | Đủ bốn mục mới duyệt được. Một người thì phiếu ghi rõ là tự duyệt |
| 3. Thực hiện | Bấm **Bắt đầu làm**, EveSystem lưu cấu hình trước khi đổi. Mở SSH từ phiếu thì phiên gắn với phiếu |
| 4. Kiểm tra lại | Bấm **Đã làm xong**, EveSystem lưu cấu hình sau khi đổi, hiện chỗ khác nhau |
| 5. Đóng | Chọn kết quả, ghi đã thử gì rồi bấm **Đóng phiếu** |

- Bản sao lưu phải lấy trong 24 giờ gần đây. Thiết bị chưa đọc tự động được thì ghi nơi cất bản sao lưu vào phiếu.
- **Khẩn cấp:** bắt đầu được khi chưa đủ bốn mục, phiếu ghi lại đã thiếu gì.
- Sửa phiếu đã duyệt thì phải duyệt lại. Phiếu đã bắt đầu thì không huỷ được, quay về như cũ rồi đóng phiếu.

## Sơ đồ

Menu **Hạ tầng**, mục **Sơ đồ mạng** có 5 trang: **Mạng**, **Liên địa điểm**, **Máy chủ**, **Vùng an ninh**, **Tủ rack**. Super Admin có thêm trang **Đánh giá**. Trang Tủ rack có mục riêng trên menu. Màu, chữ tình trạng trên từng ô lấy từ phần giám sát.

### Khai đường nối

1. Mở **Sơ đồ**, **Mạng**, chọn địa điểm. Bấm **Thêm đường Internet** để khai thiết bị nhận đường truyền.
2. Bấm **Thêm đường nối**, chọn hai thiết bị, ghi tên cổng hai đầu. Loại VPN dùng cho đường nối giữa hai địa điểm, ghi tên đường VPN đúng như trên thiết bị thì sơ đồ biết khi nào VPN đứt.
3. Thiết bị có bật SNMP, LLDP thì EveSystem tự đọc mỗi ngày rồi gợi ý. Bấm **Xác nhận** mới đưa vào sơ đồ, bấm **Bỏ qua** thì không hỏi lại. Cần ngay thì bấm **Đọc LLDP ngay**.

- Chuyển thiết bị sang địa điểm khác thì sơ đồ hai nơi đổi theo, đường nối cũ hiện **Cần xác nhận lại**. Bấm **Vẫn đúng** hoặc sửa lại.
- Thiết bị ngừng dùng không hiện trên sơ đồ, đường nối vẫn được giữ.

### Chỉnh bố cục, tải file

- Bấm **Chỉnh bố cục** rồi kéo từng ô. Không dùng chuột thì chọn thiết bị ở ô **Đang chọn**, bấm 4 nút mũi tên. Vị trí tự lưu, tải lại trang vẫn giữ nguyên.
- **Tải ảnh PNG**, **Tải PDF** luôn ra nền sáng để in. PDF của sơ đồ mạng có thêm danh sách đường nối. File có tên thiết bị, cổng, vì vậy không gửi ra ngoài công ty.

### Kiểm tra sơ đồ

EveSystem tự chỉ ra: thiết bị chưa có đường nối, một cổng khai hai lần, nhiều thiết bị đi qua một mình một switch, chỉ có một đường Internet, đường nối cần xác nhận lại. Đây là gợi ý, EveSystem không tự sửa gì.

### AI gợi ý bố trí (từ v0.1.3)

1. Mở **Sơ đồ**, **Mạng**, bấm **AI gợi ý bố trí**. Địa điểm cần có từ 3 thiết bị, đang bật Trợ lý AI.
2. Đọc **Bản sẽ gửi cho AI**. Tên thiết bị, địa điểm đã được che, không có IP nào. Bấm **Gửi bản đã che**.
3. Trang kết quả vẽ gợi ý bằng nét đứt, đánh số giống danh sách bên dưới. Mỗi gợi ý có lý do, bấm **Nhận** hoặc **Bỏ qua** từng mục.

| Gợi ý | Bấm Nhận thì |
| --- | --- |
| Nối thêm một dây | Sơ đồ có thêm đường nối mới, hiện **Cần xác nhận lại** |
| Chuyển một dây sang thiết bị khác | Đường nối đổi một đầu, bỏ tên cổng cũ ở đầu đó, hiện **Cần xác nhận lại** |
| Xếp lại thành hàng | Chỉ đổi chỗ các ô trên sơ đồ |

- Nhận gợi ý **không đổi gì trên thiết bị**. Nối dây thật xong thì bấm **Vẫn đúng** ở danh sách đường nối. Trước lúc đó phần kiểm tra sơ đồ chưa tính dây này là đường dự phòng.
- **Hoàn tác** trả sơ đồ về đúng như trước. Đường nối đã xác nhận hoặc đã sửa tay thì phải đổi lại ở trang Sơ đồ.
- Nối thêm dây giữa hai switch phải bật STP trước, nếu không sẽ có vòng lặp làm nghẽn cả mạng.
- Gợi ý nhắc tới thiết bị, đường nối không có thật thì EveSystem tự bỏ, trang ghi rõ đã bỏ mấy mục.

### Máy chủ, backup

- Thêm máy ảo ở **Thiết bị** với loại **Máy ảo**, sau đó bấm **Sửa** ở trang **Máy chủ** để chọn máy chủ đang chạy nó, vai trò, nơi backup.
- Bấm **Khai bản sao nữa** khi bản backup trên NAS được chép tiếp sang nơi khác. EveSystem nhắc khi chưa đủ quy tắc 3-2-1.

### Vùng an ninh

1. **Thêm vùng**: WAN, DMZ, LAN, Wi-Fi khách, Máy chủ quản trị.
2. **Thêm quy định**: vùng nào được mở kết nối tới vùng nào, vùng nào phải chặn.
3. **Thêm policy**: khai lại policy đang mở trên tường lửa. Policy khác quy định thì trang chỉ ra, sửa trên tường lửa hoặc ghi lý do giữ.

### Đánh giá hệ thống (từ v0.1.7)

Chấm từng địa điểm theo 31 tiêu chí, đề xuất thiết bị nên thêm, nên thay kèm lộ trình. Chỉ Super Admin mở được. EveSystem chỉ đọc, không sửa gì trên thiết bị.

1. Mở **Sơ đồ mạng**, **Đánh giá**, chọn địa điểm. Bấm **Điền phiếu nhu cầu**: số người dùng, camera, tốc độ Internet, chịu ngừng được bao lâu, cấp độ muốn đạt. Các ô lấy được từ danh mục thiết bị thì đã điền sẵn.
2. Trang **Kết quả chấm** xếp tiêu chí theo 7 nhóm. Mỗi dòng ghi bằng chứng, nơi lấy số liệu, căn cứ theo tiêu chuẩn nào.
3. Dòng **Chưa rõ** nghĩa là thiếu dữ liệu, không tính là đạt. Bấm nút ở cuối dòng để bổ sung: mở đúng trang cần khai hoặc **Tự khai** kèm bằng chứng. Phần tự khai có hạn, hết hạn thì trở về **Chưa rõ**.
4. Chọn một trong ba phương án **Tiết kiệm**, **Cân bằng**, **Đầy đủ**. Ở trang **Thiết bị, việc cần làm**, bỏ dấu hoặc thêm từng hạng mục thì điểm, sơ đồ đổi ngay. Bấm **Thông số, cách tính** để xem công thức.
5. Trang **Sơ đồ đề xuất** so **Hiện tại** với **Đề xuất**: ô mới ghi **Thêm**, ô cần đổi máy ghi **Thay**, dây nối thêm màu xanh lá. Bấm từng ô để xem lý do.
6. Trang **Lộ trình** chia ba chặng 30 ngày, 3 tháng, 12 tháng. Bấm **Tạo việc cho ... hạng mục** thì mỗi hạng mục thành một việc trong Sổ việc. Hạng mục đụng tới thiết bị đang chạy có thêm phiếu thay đổi nháp, phải duyệt trước khi làm. Bấm lại không tạo trùng.
7. Bấm **Tải đề xuất** để lấy bản Word, Excel, PDF trình quản lý. File ghi nhãn **Nội bộ** vì nêu điểm yếu của hệ thống, không gửi ra ngoài công ty.

- EveSystem không tự ghi model, giá. Ô **Đơn giá** điền theo báo giá của nhà cung cấp, tổng tiền tự cộng.
- **Nhờ AI tóm tắt** gửi điểm, tiêu chí đã che tên thiết bị. AI chỉ viết lại bằng lời dễ hiểu, không chấm điểm.
- **Thiết lập**, **Bộ tiêu chí**: đổi tỉ trọng từng nhóm, hệ số trong công thức, tắt tiêu chí không dùng. Đổi thì điểm của mọi địa điểm đổi theo.
- **Thiết lập**, **Bảng vòng đời thiết bị**: ngày hãng ngừng hỗ trợ, mỗi dòng có link nguồn. Model chưa có trong bảng thì ghi **Chưa rõ**, bấm **Thêm dòng** để bổ sung theo thông báo của hãng.
- EveSystem tự chấm lại mỗi tháng hoặc sau khi sơ đồ, nhu cầu thay đổi. Trang **Lộ trình** vẽ điểm theo thời gian.
- Đây là bản tự đánh giá để lên kế hoạch, không thay cho chứng nhận ISO hay hồ sơ đề xuất cấp độ.

## IP, VLAN

1. Vào **IP, VLAN**, bấm **Thêm dải IP**: địa điểm, dải (ví dụ `10.10.0.0/24`), số VLAN nếu có, gateway, dải DHCP.
2. Thiết bị đã ghi **IP quản trị** nằm trong dải tự vào danh sách. IP khác của máy in, camera, card mạng phụ thì bấm **Lấy IP trống tiếp theo** hoặc bấm vào ô IP còn trống.
3. Không dùng IP nữa thì bấm **Thu hồi**, IP trở lại ô trống.

- Hai thiết bị trong cùng dải không dùng chung được một IP, màn hình báo tên thiết bị đang dùng. Hai địa điểm khác nhau được dùng dải trùng nhau.
- Thiết bị khai báo trước khi có dải IP mà bị trùng thì hiện cảnh báo ở đầu trang, sửa một trong hai thiết bị là hết.
- IP quản trị chỉ sửa ở trang thiết bị. Thiết bị **Ngừng dùng** tự nhả IP.
- Địa chỉ trong dải DHCP tính là đã dùng, không được gợi ý làm IP trống. Vẫn ghi được IP trong dải này cho máy đã đặt giữ chỗ (reservation) trên máy chủ DHCP.
- **Nhập từ Excel**: tải file mẫu, điền, xem trước rồi mới lưu, dòng sai không được lưu. File từ **Xuất Excel** nhập lại được. Mỗi lần xuất đều vào nhật ký vì file có toàn bộ IP nội bộ.

### So với bảng ARP

Bảng ARP cho biết IP nào đang có máy dùng. Ở trang thiết bị làm gateway của dải IP, mở tài khoản **Đọc cấu hình**, bật **Đọc bảng ARP mỗi đêm để so với trang IP, VLAN**. EveSystem đọc mỗi đêm, cần ngay thì bấm **So lại ngay** ở trang **IP, VLAN**.

| Khuyến nghị | Nghĩa | Nên làm |
| --- | --- | --- |
| IP lạ, chưa khai báo | Có máy đang dùng IP chưa ghi trong EveSystem, không tính dải DHCP | Tìm máy theo MAC, sau đó **Khai báo** hoặc **Bỏ qua** |
| Đổi địa chỉ MAC | IP cũ, máy khác. Có thể vừa thay thiết bị, có thể trùng IP | Kiểm tra rồi bấm **Đã kiểm tra** |
| Không thấy dùng 30 ngày | IP có ghi nhưng không thấy máy nào dùng | Hỏi lại người dùng trước khi **Thu hồi IP** |

EveSystem chỉ khuyến nghị, không tự xoá IP nào.

## Kho vật tư, bàn giao

### Vật tư theo số lượng

1. Vào **Kho vật tư**, bấm **Thêm vật tư**: tên, đơn vị, mức báo sắp hết, nơi cất.
2. Bấm **Nhập kho** để lập phiếu nhập, **Xuất kho** khi lấy ra dùng, chọn được thiết bị đã lắp vào.
3. Đếm lại kho thì mở vật tư, nhập **Số đếm được**. Lệch với sổ thì EveSystem tự lập phiếu cho phần chênh.

- Số tồn luôn cộng từ phiếu. Không xuất được quá số đang còn.
- Phiếu đã lập không sửa, không xoá được. Ghi nhầm thì lập phiếu ngược lại.
- Còn bằng hoặc dưới mức báo thì hiện ở trang **Hôm nay**, trong tin sáng.
- Máy tính, switch, ổ cứng có serial thì khai báo ở **Thiết bị** vì quản lý theo từng chiếc.

### Biên bản bàn giao, thu hồi

1. Ở trang thiết bị bấm **Lập biên bản bàn giao**, hoặc vào **Kho vật tư** bấm **Tạo biên bản**.
2. Thêm thiết bị, vật tư, tình trạng, ảnh lúc giao.
3. Bấm **Tải PDF để ký**, in ra cho hai bên ký, chụp lại bản đã ký rồi bấm **Đã ký xong**.

- Bấm **Đã ký xong** thì biên bản khoá lại, **Người giữ** của thiết bị đổi theo, vật tư trong biên bản tự trừ hoặc cộng vào kho.
- Lập nhầm thì **Huỷ biên bản**, ghi lý do. Biên bản đã ký thì lập biên bản thu hồi.
- Ảnh của biên bản giữ cùng biên bản, không tự xoá sau 12 tháng như ảnh của Sổ việc.

### Kết nối thiết bị: Domain Controller

Domain Controller không khai tài khoản như máy chủ khác. Xem mục [Active Directory](#active-directory).

## Bật giám sát cho thiết bị

1. Trên thiết bị: bật SNMPv3, tạo tài khoản **chỉ đọc**, chỉ cho IP của EveSystem hỏi.
2. Trong EveSystem: mở thiết bị, bấm **Bật giám sát**. Thiết bị phải có IP quản trị.
3. Bấm **Thêm bộ mật khẩu mới**, nhập đúng tên, thuật toán, mật khẩu đã đặt trên thiết bị. Nhiều thiết bị dùng chung một bộ được.
4. Bấm **Thử kết nối**. EveSystem nói rõ chỗ cần sửa nếu chưa đạt.
5. Thử đạt thì bấm **Lưu, bật giám sát**. Số liệu đầu tiên có sau khoảng 1 phút.

- Thiết bị không có SNMP thì chọn **Chỉ kiểm tra kết nối**, không cần mật khẩu.
- Chỉ dùng **SNMP v2c** cho thiết bị cũ vì community đi trên mạng không mã hoá.
- Mỗi địa điểm chọn một **thiết bị cửa ngõ**, thường là tường lửa. Mất thiết bị này thì EveSystem hiểu là cả địa điểm mất kết nối.
- Đổi mật khẩu SNMP: đổi trên thiết bị trước, sau đó vào **Cài đặt**, **Mật khẩu SNMP** sửa bộ tương ứng.
- Quên mật khẩu: Super Admin bấm **Xem** ở bộ đó, nhập lại mật khẩu đăng nhập kèm mã MFA. Mật khẩu hiện 30 giây, lần xem nằm trong nhật ký kiểm toán.

### Chu kỳ đọc của từng thiết bị (từ v0.1.7)

Mở thiết bị, bấm **Sửa khai báo**, xem ô **Chu kỳ đọc**. Áp dụng sau khoảng 15 giây, không phải khởi động lại gì.

| Ô | Chọn gì |
|---|---|
| Kiểm tra kết nối | **Tự động**: 10 giây cho tường lửa, router, máy chủ, thiết bị cửa ngõ, switch nối thẳng với tường lửa trên Sơ đồ; 30 giây cho thiết bị khác. Có thể chọn cố định 10 hoặc 30 giây |
| Đọc số liệu | **Nhanh** 30 giây, **Thường** 60 giây, **Kiên nhẫn** 90 giây. Kiên nhẫn chờ lâu hơn, thử lại nhiều hơn, mỗi lần hỏi ít hơn, dùng cho thiết bị cũ hay chập chờn khi đọc SNMP |
| Báo mất kết nối sau | Để trống thì dùng mức mặc định ở **Cài đặt**, **Ngưỡng cảnh báo**. Nhập số giây, từ 60 tới 3600, để đặt riêng |

Nhờ AI đề xuất: bấm **Nhờ AI đề xuất** ở ô này cho một thiết bị, hoặc **Nhờ AI đề xuất chu kỳ đọc** ở **Cài đặt**, **Ngưỡng cảnh báo** cho mọi thiết bị đọc chập chờn trong 7 ngày qua. AI chỉ chọn được trong các mức ở bảng trên, thời gian báo mất kết nối không quá 10 phút với tường lửa, router, switch, máy chủ, lưu trữ, không quá 30 phút với thiết bị khác. Từng đề xuất có nút **Nhận**, **Bỏ qua**. Nhận rồi vẫn bấm **Hoàn tác** được. Tên thiết bị được che trước khi gửi, IP không gửi.

### Loại thiết bị, số liệu đọc được

Chọn đúng **Loại thiết bị** để EveSystem biết phải hỏi gì. Chọn **Loại khác** thì chỉ có kết nối, thời gian chạy, cổng mạng.

| Loại | Số liệu | Bật ở đâu |
| --- | --- | --- |
| MikroTik | CPU, RAM, ổ đĩa, nhiệt độ, nguồn, quạt, từng cổng | Winbox: **IP**, **SNMP** |
| FortiGate | CPU, RAM, số phiên, VPN IPsec, đồng bộ HA, cảm biến, từng cổng | **System**, **SNMP**; cổng quản trị phải bật **SNMP** trong Administrative Access |
| Windows Server | CPU, RAM, ổ đĩa, card mạng, dịch vụ tự chạy đang dừng. DHCP Server, Domain Controller có thêm số riêng | Bộ cài agent, xem bên dưới |
| VMware ESXi | CPU, RAM, datastore, card mạng | Bật SNMP bằng `esxcli system snmp set` |
| Synology | CPU, RAM, nhiệt độ, volume, RAID, từng ổ đĩa, nguồn, quạt, UPS cắm vào NAS | **Control Panel**, **Terminal & SNMP**, thẻ **SNMP** |
| Linux | CPU, RAM, ổ đĩa, card mạng | Bộ cài agent, xem bên dưới |
| Cisco (IOS, IOS XE, NX-OS, CBS, SG) | CPU, RAM, nhiệt độ, nguồn, quạt, từng cổng kèm gói lỗi. CBS, SG không có RAM | IOS: lệnh `snmp-server`; CBS, SG: trang web, mục **SNMP** |
| Ruijie | CPU, RAM, nhiệt độ, nguồn, quạt, từng cổng | Trang web hoặc lệnh `snmp-server` |
| UniFi | Số máy đang kết nối Wi-Fi của Access Point, từng cổng | UniFi Network: **Settings**, tìm chữ **SNMP** |
| Aruba (Instant, AOS-S, AOS-CX) | CPU, RAM, số máy đang kết nối Wi-Fi, từng Access Point trong cụm, nguồn, quạt, từng cổng | Trang web, mục **SNMP** |
| Bộ lưu điện (UPS) | Điện lưới hay pin, phần trăm pin, số phút còn lại, tải | Card mạng của UPS, mục **SNMP** |
| Dell iDRAC 7 trở lên | Ổ cứng, SMART, RAID, pin card RAID, RAM, nguồn, quạt, nhiệt độ | **iDRAC Settings**, **Services**, **SNMP Agent** |

- Datastore VMFS của ESXi hiện bằng 8 ký tự đầu của mã, ví dụ "datastore 5c18205f", vì SNMP của ESXi không trả về tên. Xem mã trong vSphere Client, mục **Storage**, cột **Location**.
- Dell iDRAC là một thiết bị riêng, khai báo tách với hệ điều hành chạy trên máy chủ đó vì hai bên có IP khác nhau. Thời gian chạy là của máy chủ, không phải của iDRAC.
- Aruba Instant: khai báo IP của Virtual Controller. EveSystem đọc mọi Access Point trong cụm, mất một cái thì báo Cảnh báo.
- Switch UniFi chỉ có tình trạng kết nối, từng cổng. USW Flex, USW Ultra không có SNMP, chọn **Chỉ kiểm tra kết nối**.
- Aruba Instant On, camera, máy in: chọn **Loại khác**, có thời gian chạy, từng cổng nếu thiết bị có SNMP.
- Số liệu của các loại trên đã thử với thiết bị giả lập, agent Linux đã cài thử trên Ubuntu 24.04. **Chưa kiểm chứng trên thiết bị thật.** Thiết bị thật thiếu số liệu nào thì gửi tên hãng, model, firmware để bổ sung.

### Xem biểu đồ của một thiết bị

Mở trang thiết bị đang được giám sát:

- Phía trên là tình trạng hiện tại: còn kết nối hay không, CPU, RAM, thời gian chạy liên tục, ổ đĩa, phần cứng, cổng mạng.
- Bên dưới là biểu đồ. Chọn 1 giờ, 24 giờ, 7 ngày hoặc 90 ngày. Thiết bị có nhiều cổng, nhiều ổ đĩa thì chọn ngay trên biểu đồ.
- Bấm "Bảng số liệu" để xem con số của từng thời điểm.
- Chỗ đường biểu đồ bị ngắt là lúc không thu được số liệu.
- Dưới mỗi ổ đĩa, datastore, volume có **ngày dự báo đầy**, tính từ tốc độ tăng trong 28 ngày qua. Chưa đủ 7 ngày số liệu thì ghi rõ là chưa đủ. Một lần chép dữ liệu lớn hoặc dọn ổ đĩa gần như không làm lệch dự báo. Đây là ước tính để lên kế hoạch, không phải ngày chính xác.

### UPS, DHCP, Active Directory (từ v0.1.7)

Số liệu nằm ở trang của thiết bị, có khối riêng để đưa lên [Màn hình giám sát](#màn-hình-giám-sát-từ-v017).

| Phần | Lấy từ đâu | Việc cần làm |
| --- | --- | --- |
| UPS cắm vào Synology | SNMP của Synology | Bật hỗ trợ UPS trong DSM, giám sát NAS bằng SNMP |
| UPS có card mạng | SNMP của UPS | Thêm UPS thành một thiết bị, chọn loại **Bộ lưu điện (UPS)** |
| DHCP trên FortiGate | SNMP, có sẵn phần trăm đã cấp. Tên dải lấy từ bản backup cấu hình | Giám sát bằng SNMP, bật backup cấu hình |
| DHCP trên MikroTik | SNMP có số địa chỉ đã cấp, tổng số địa chỉ lấy từ bản backup cấu hình | Như FortiGate. Có nhiều dải thì chỉ có một con số chung, ghi là ước tính |
| DHCP trên Windows Server | Agent | Cài agent, máy đã cài từ bản trước thì tải bộ cài mới, chạy lại |
| Active Directory | Agent trên Domain Controller | Cài agent trên từng Domain Controller, máy đã cài thì chạy lại bộ cài mới |

- Phần Active Directory chỉ có số tài khoản đang bị khoá, lỗi đồng bộ giữa các DC. Không giữ tên tài khoản, không giữ mật khẩu nào. Muốn xem tên thì dùng trang [Active Directory](#active-directory).
- DC tự kiểm tra 5 phút một lần bằng một tác vụ trong Task Scheduler tên **EveSystem AD**. Quá 30 phút không có kết quả mới thì EveSystem báo.
- UPS không cắm vào NAS, không có card mạng thì EveSystem không đọc được.
- Mới thử bằng số liệu giả lập. **Chưa kiểm chứng trên UPS, DHCP Server, Domain Controller thật.**

### Cài agent trên Windows Server

Nên dùng agent vì dịch vụ SNMP của Windows chỉ có SNMP v2c, không mã hoá, không báo dịch vụ đang dừng.

1. Mở máy chủ trong EveSystem, bấm **Bật giám sát**, chọn loại **Windows Server**, cách lấy số liệu **Agent**.
2. Điền IP mà máy chủ sẽ thấy khi EveSystem kết nối tới, bấm **Tải bộ cài**.
3. Chép file zip sang máy chủ, làm theo file `HUONG-DAN.txt` bên trong. Không phải khởi động lại máy chủ.
4. Quay lại EveSystem, bấm **Thử kết nối**, đạt thì bấm **Lưu, bật giám sát**.

- VM chạy EveSystem đang dùng mạng **NAT** của VMware Workstation thì máy chủ thấy IP của máy tính Windows chạy VMware, không thấy IP của VM. Điền IP của máy tính đó.
- Mỗi bộ cài chỉ dùng cho một máy, có khoá riêng bên trong. Cài xong thì xoá bộ cài.

### Cài agent trên Linux

Dùng cho Ubuntu, Debian, Rocky, Proxmox, các bản Linux có systemd.

1. Mở máy chủ trong EveSystem, bấm **Bật giám sát**, chọn loại **Linux**, cách lấy số liệu **Agent**.
2. Điền IP của EveSystem như phần Windows Server, bấm **Tải bộ cài**, được file `.tar.gz`.
3. Chép file sang máy chủ, chạy ba lệnh:

   ```bash
   tar -xzf evesystem-agent-*.tar.gz
   cd eve-agent
   sudo bash cai-dat.sh
   ```

4. Quay lại EveSystem, bấm **Thử kết nối**, đạt thì bấm **Lưu, bật giám sát**.

- Agent chạy bằng tài khoản riêng, chỉ đọc số liệu, chỉ trả lời IP của EveSystem kể cả khi máy không bật tường lửa.
- Script tự mở cổng TCP 9100 trên ufw hoặc firewalld. Có tường lửa khác thì tự mở cổng này cho IP của EveSystem.
- Gỡ bỏ: `sudo bash go-bo.sh` trong thư mục `eve-agent`.

## Trang Tổng quan

Đây là trang mở ra sau khi đăng nhập, dành cho người trực. Số liệu tự làm mới mỗi phút, có cảnh báo mới thì đổi ngay trong khoảng 15 giây.

- **Hàng ô trên cùng:** Cảnh báo, Mạng nội bộ, Internet, VPN, Máy chủ, Lưu trữ, Backup, Bảo mật. Ô Cảnh báo luôn ở góc trên bên trái, bấm vào thì mở bảng cảnh báo. Bấm các ô khác thì mở trang tương ứng.
- **Thao tác nhanh:** kết nối thiết bị, chạy lệnh, lập phiếu, tra IP, đặt bảo trì. Cạnh đó là tên người đang trực.
- **Cần xử lý:** sự cố đang mở, nặng nhất ở trên. Bấm **Nhận** để nhận xử lý ngay tại chỗ, **Xử lý** để xem hướng xử lý.
- **Đường kết nối:** Internet, tường lửa, core switch, từng nhánh, VPN. Đoạn nào hỏng thì đổi màu, có dấu riêng để không phải phân biệt bằng màu.
- **Tuổi của số liệu** nằm cạnh tên trang. Quá 3 phút chưa có số mới thì chuyển vàng, quá 10 phút thì chuyển đỏ, trang bỏ hết màu xanh để không ai hiểu nhầm là đang tốt.
- Chọn **địa điểm** ở góc trên để chỉ xem một chi nhánh.

Có sẵn hai trang: **Bàn điều hành** đủ mọi mảng, **Theo sơ đồ** đặt sơ đồ đường kết nối ở giữa. Bấm dấu cộng để thêm trang từ mẫu: Quản trị mạng, Quản trị máy chủ, Trực helpdesk, Bảo mật. Mỗi tài khoản có bố cục riêng, tối đa 10 trang.

Sửa bố cục chỉ làm trên máy tính:

1. Bấm "Sửa bố cục".
2. Kéo tên khối để di chuyển, kéo góc dưới bên phải để đổi kích thước. Không kéo được thì dùng các nút trên từng khối.
3. Bấm nút có hình con mắt gạch chéo để ẩn. Khối đã ẩn nằm trong khung "Đang ẩn", hiện lại hoặc bỏ hẳn từ đó.
4. Bấm "Lưu bố cục". Chưa bấm thì bố cục cũ vẫn giữ nguyên.

Trang này tự làm mới nhưng không giữ phiên đăng nhập: sau 30 phút không thao tác vẫn tự đăng xuất.

## Sự cố, cảnh báo

EveSystem xét số liệu mỗi 15 giây. Có vấn đề thì tạo một sự cố, hiện ở trang Tổng quan, trang Hôm nay, mục Sự cố trên menu.

| Mức | Khi nào |
| --- | --- |
| Khẩn cấp | Tường lửa, router, switch, máy chủ, thiết bị lưu trữ không trả lời đủ 90 giây; ổ đĩa từ 90%; ổ cứng hỏng, RAID suy giảm; cả địa điểm mất kết nối; không thu được số liệu; UPS chạy bằng pin đủ 1 phút; dải DHCP đã cấp từ 95%; DC không đồng bộ được quá 24 giờ |
| Cảnh báo | Wi-Fi, camera, máy in không trả lời đủ 5 phút; đường hầm VPN của tường lửa bị ngắt đủ 2 phút; CPU, RAM trên 90% liên tục 10 phút; ổ đĩa từ 80% hoặc dự báo đầy trong 14 ngày; nguồn, quạt, HA cần kiểm tra; thiết bị khởi động lại ngoài giờ bảo trì; thiết bị còn kết nối nhưng 10 phút không đọc được số liệu; UPS tải trên 80% liên tục 5 phút; dải DHCP đã cấp từ 85%; từ 5 tài khoản AD đang bị khoá; DC lỗi đồng bộ từ 2 lần liền, quá 1 giờ |

- **Mất đường mạng của một địa điểm:** chỉ có một sự cố cho cả địa điểm, thiết bị phía sau không báo riêng. Muốn vậy phải đánh dấu "cửa ngõ" cho router hoặc tường lửa trong phần khai báo giám sát.
- **Đã nhận:** bấm khi bắt đầu xử lý để ngừng nhắc. Chưa ai nhận thì nhắc lại sau 30 phút, sau đó 2 giờ, rồi mỗi 4 giờ.
- **Tự hết:** thiết bị trả lời đều trong 1 phút thì sự cố tự đóng. Ổ đĩa phải xuống thấp hơn ngưỡng 2% mới đóng, để không báo đi báo lại quanh một con số.
- **VPN bị ngắt (từ v0.1.7):** chỉ báo đường hầm từng kết nối trong 7 ngày gần nhất, nên đường đã bỏ, đường mới khai chưa dùng không báo.
- **Khởi động lại:** chỉ báo một tin, không nhắc lại, không cần bấm Đã nhận, tự đóng sau 1 giờ. Khởi động lại có kế hoạch thì đặt giờ bảo trì trước. Thiết bị chỉ có SNMP thì dịch vụ SNMP khởi động lại cũng có thể bị tính là khởi động lại. Thiết bị chạy liên tục trên 490 ngày thì lần khởi động lại đầu tiên không báo, vì bộ đếm của nhiều hãng tự quay về 0 ở ngày 497.
- **Ngoài giờ làm việc:** mức Khẩn cấp vẫn gửi ngay, mức Cảnh báo để tới tin sáng. Giờ làm việc đặt ở Cài đặt, mục Kênh gửi, mặc định 08:00 tới 17:30, thứ Hai tới thứ Bảy.
- **Tin sáng:** gửi khi bắt đầu giờ làm việc, gồm cảnh báo ngoài giờ, việc hôm nay, mục sắp hết hạn. Ngày nghỉ không gửi. Tin có tên việc, tên mục hết hạn nên không ghi mật khẩu, IP vào các tên đó.
- **Tự tạo việc:** sự cố Khẩn cấp kéo dài quá 15 phút thì có một việc trong Sổ việc. Trang của việc hiện giờ bắt đầu, giờ hết, thời gian gián đoạn.
- **Tài khoản EveSystem bị khoá:** mỗi lần khoá có một tin, tối đa 5 tin mỗi giờ.
- **Lịch sử:** lọc theo địa điểm, mức, thời gian, bấm "Xuất Excel" để tải về.

### Tóm tắt sự cố (từ v0.1.7)

Dùng để lưu lại hoặc gửi quản lý sau khi xử lý xong.

1. Mở sự cố, bấm **Viết tóm tắt**. Năm phần Diễn biến, Ảnh hưởng, Nguyên nhân, Đã xử lý, Phòng ngừa đã điền sẵn những gì EveSystem biết chắc.
2. Sửa lại cho đúng. Muốn AI viết giúp thì bấm **Nhờ AI viết**, xem bản AI viết rồi mới đưa vào ô. Tên thiết bị, IP được che trước khi gửi.
3. Bấm **Lưu**. Đánh dấu đưa vào báo cáo tháng thì bản này nằm trong báo cáo của tháng đó.
4. Tải file Word theo mẫu có sẵn hoặc [mẫu của công ty](#mẫu-báo-cáo-của-công-ty-từ-v017).

- Bản nháp chỉ ghi điều có trong dữ liệu, phần nguyên nhân chưa rõ thì để anh tự viết.
- Hai người cùng sửa thì người lưu sau được báo, không ghi đè bản của người trước.

### Đăng nhập lạ, dò mật khẩu, cổng gần đầy (từ v0.1.8)

EveSystem đọc nhật ký thiết bị gửi về, số liệu của cổng mạng để báo thêm các việc dưới đây. Thiết bị phải gửi nhật ký về EveSystem thì bốn dòng về nhật ký mới có.

| Báo khi | Mức | Tự đóng khi |
| --- | --- | --- |
| Có người vào thẳng thiết bị từ địa chỉ lạ | Cảnh báo trong giờ làm việc, Khẩn cấp ngoài giờ | Có người bấm Đã nhận, 1 giờ không thấy thêm |
| Người đó sửa cấu hình | Khẩn cấp | Như trên |
| Sai mật khẩu từ 5 lần trong 10 phút trên một thiết bị | Cảnh báo, đăng nhập được sau đó thì Khẩn cấp | Có người bấm Đã nhận, 15 phút không thấy thêm |
| Địa chỉ không thuộc thiết bị nào gửi nhật ký vào | Cảnh báo | 15 phút không thấy thêm |
| Một nguồn gửi nhật ký gấp 10 lần thường ngày, từ 50.000 dòng trong 10 phút | Cảnh báo | 15 phút không vượt nữa |
| Cổng switch, router, tường lửa dùng từ 90% băng thông liên tục 10 phút | Cảnh báo | Xuống dưới 72% |
| Cổng có từ 60 gói lỗi mỗi phút liên tục 10 phút | Cảnh báo | Xuống dưới 48 gói |

- **Địa chỉ lạ** là địa chỉ chưa đăng nhập EveSystem trong 90 ngày qua, cũng chưa từng vào thiết bị nào từ hơn 7 ngày trước. Việc do EveSystem tự làm, phiên mở từ EveSystem thì không báo.
- Tin gửi đi chỉ có tên thiết bị. Địa chỉ, tài khoản xem ở trang sự cố, mục **Ai đã vào thiết bị**.
- Tắt từng loại ở **Cài đặt**, **Ngưỡng cảnh báo**, bỏ đánh dấu **Báo khi có**. Tin khoá SSH của thiết bị bị đổi thì không tắt được.

### Đặt mức quan trọng cho một thiết bị (từ v0.1.8)

Mở thiết bị, bấm **Sửa thông tin**, ô **Mức quan trọng**. Để **Tự chọn theo loại thiết bị** thì tường lửa, router, switch, máy chủ, NAS được báo sau 90 giây ở mức Khẩn cấp, loại khác sau 5 phút ở mức Cảnh báo. Máy ảo chạy phần mềm kế toán, ERP thì chọn **Quan trọng** để được báo như máy chủ, kể cả ngoài giờ.

### Bảng cảnh báo, hộp cảnh báo tự hiện (từ v0.1.6)

- **Bảng cảnh báo** mở bằng ô Cảnh báo ở trang Tổng quan. Bên trái là các cảnh báo đang mở, bên phải là chi tiết: đang thấy gì, ảnh hưởng tới đâu, lỗi nằm ở một thiết bị hay cả khu, cấu hình nào vừa đổi trong 3 giờ trước đó, ba bước nên làm.
- **Mở chỗ lỗi:** bấm tên cảnh báo hoặc nút có hình tâm ngắm thì mở đúng trang, đúng dòng đang lỗi, ví dụ đúng ổ đĩa, đúng thiết bị trên sơ đồ.
- **Dải hướng dẫn (từ v0.1.7):** trang mở từ một cảnh báo có dải ở đầu trang, gồm tên lỗi, đã bao lâu, nút **Nhận xử lý**, các nút sửa nhanh hợp với loại lỗi, các bước nên làm. Dải đi theo khi bấm sang trang khác bằng các nút đó. Mở trang không tính là đã nhận, phải bấm **Nhận xử lý**.
- **Nút sửa nhanh** chỉ mở chức năng đã có, ví dụ Mở SSH, Mở trang quản trị, So cấu hình, Đưa về bản cũ, Nhật ký lúc đó. Việc làm thay đổi thiết bị vẫn phải xem trước, xác minh như bình thường. EveSystem không mở được Winbox, MikroTik thì dùng trang quản trị hoặc SSH.
- **Link trong tin Zalo, Telegram, email** cũng mở đúng chỗ lỗi, chưa đăng nhập thì đăng nhập xong sẽ tới đó.
- **Hộp cảnh báo tự hiện** giữa màn hình khi đang ở trang khác, chậm nhất khoảng 15 giây sau khi có cảnh báo. Đang gõ chữ, đang trong phiên SSH, Remote Desktop thì hộp vẫn hiện nhưng không giành bàn phím. Chưa ai nhận thì hiện lại sau 5 phút. Có người nhận hoặc sự cố đã hết thì hộp tự đóng ở mọi máy.
- **Chỉ hiện mức Khẩn cấp:** đánh dấu ở cuối bảng cảnh báo, áp dụng cho tài khoản của anh.
- **Âm báo:** đánh dấu ở cuối bảng cảnh báo, áp dụng cho riêng máy đang dùng, chỉ kêu với mức Khẩn cấp. Trình duyệt chỉ cho kêu sau khi đã bấm vào trang ít nhất một lần.
- Đang ở tab khác thì tên tab nhấp nháy. Cho phép thông báo thì Windows cũng hiện tin.
- Thiết bị đang trong giờ bảo trì không làm hộp tự hiện.

**Giờ bảo trì:** đặt ở Cài đặt, mục Bảo trì, hoặc nút "Đặt giờ bảo trì" ở trang thiết bị. Trong giờ này sự cố vẫn được ghi, không gửi tin, không tạo việc. Hết giờ mà chưa hoạt động lại thì gửi tin ngay. Xong sớm thì bấm Kết thúc. Tắt máy chủ ảo hoá thì chọn cả địa điểm vì máy ảo cũng mất kết nối theo.

Đổi ngưỡng ở **Cài đặt**, mục **Ngưỡng cảnh báo**. Một thiết bị vượt ngưỡng mà vẫn bình thường thì thêm ngưỡng riêng cho thiết bị đó, có ô ghi lý do để sau này xem lại.

## Màn hình giám sát (từ v0.1.7)

Hai màn hình chạy liên tục 24/24 cho tivi, màn hình lớn. Chỉ xem, không có thanh cuộn, tự phóng vừa Full HD, 4K, 1366 x 768, màn hình 21:9. Chỉ Super Admin dùng được, nằm trong nhóm **Giám sát** của menu.

### Mở màn hình

1. Vào menu **Giám sát**, mục **Màn hình giám sát**, bấm **Mở Màn hình 1** hoặc **Mở Màn hình 2**. Màn hình chạy ở tab mới.
2. Kéo tab đó sang màn hình lớn, bấm **Toàn màn hình**.

Trang quản trị vẫn tự đăng xuất sau 30 phút, màn hình giám sát thì không. Muốn ngắt một màn hình thì bấm **Ngắt** ở bảng Đang chạy.

### Sắp xếp khối

Bấm **Sắp xếp khối**. Kéo khối để đổi chỗ, kéo góc dưới bên phải để đổi cỡ, bấm khối ở danh sách để thêm. Dùng được bàn phím: Tab để chọn, phím mũi tên để dời, Shift kèm phím mũi tên để đổi cỡ, Delete để bỏ, Ctrl + Z để hoàn tác. Xong bấm **Lưu**, màn hình đang chạy tự đổi theo.

Cùng trang này có tên màn hình, địa điểm được hiện, giờ kêu khi có cảnh báo Khẩn cấp, giờ giảm sáng ban đêm.

### Tài khoản chỉ xem cho máy phát

Dùng khi tivi, mini PC đặt cố định, không có quản trị viên ngồi cạnh.

1. Bấm **Thêm tài khoản chỉ xem**, đặt tên, mật khẩu, IP của máy phát, quét mã MFA.
2. Trên máy phát mở `https://<tên EveSystem>/man-hinh/vao` rồi đăng nhập.

- Tài khoản này chỉ mở được màn hình giám sát, không vào được trang nào khác. IP, tên tài khoản không hiện trên màn hình.
- **Tắt MFA:** chỉ tắt được khi đã giới hạn IP, dải IP không rộng hơn /24. Người tắt phải nhập mã MFA của mình, có ghi nhật ký.
- **Tải lại trang** trong khoảng 15 giây thì không phải đăng nhập lại. Đóng trình duyệt, khởi động lại máy thì phải đăng nhập.
- **Mất mạng** thì màn hình tự nối lại. Mất liên lạc quá 2 giờ thì phải đăng nhập lại.

### Khi có cảnh báo

- Bảng cảnh báo hiện giữa màn hình tới khi có người nhận xử lý hoặc sự cố đã hết.
- Bấm vào cảnh báo thì mở trang đăng nhập quản trị, đăng nhập xong tới thẳng chỗ lỗi. Bấm trên màn hình chỉ xem không tính là đã nhận.
- Màn hình đang giảm sáng thì tự sáng lại khi có cảnh báo mới.
- **Người đang trực** lấy từ phần Bàn giao ca.

### Khi chạy 24/24

- **Số liệu cũ:** quá 20 giây không có số liệu mới thì hiện dải vàng, kèm giờ của số liệu cuối. Có lại thì dải tự ẩn.
- **Dịch hình:** mỗi 2 phút cả khung nhích vài điểm ảnh để không in vết lên tivi.
- **Giảm sáng:** mặc định 22:00 tới 06:00, đổi giờ hoặc tắt ở **Sắp xếp khối**.
- **Không tự tắt màn hình:** trang giữ cho màn hình luôn sáng. Máy phát vẫn nên đặt **Sleep** là **Never** trong Windows.
- **Cập nhật EveSystem:** lên bản mới thì màn hình tự tải lại, không phải đăng nhập lại.

## Internet, speed test (từ v0.1.7)

Menu **Giám sát**, **Internet**.

### Chất lượng Internet

EveSystem ping ba nơi ngoài Internet mỗi 10 giây, tính trong 5 phút gần nhất:

| Số | Nghĩa | Bắt đầu nhắc |
| --- | --- | --- |
| Trả lời | Thời gian một gói đi rồi về | Từ 150 ms |
| Mất gói | Phần trăm lần ping không có trả lời | Từ 1%, từ 5% là nặng |
| Dao động | Thời gian trả lời thay đổi nhiều hay ít. Dao động lớn thì cuộc gọi, họp trực tuyến bị vấp | Từ 30 ms |

- Ba ô đầu trang lấy nơi trả lời tốt nhất. Chỉ một nơi bị lỗi thì đó là lỗi của nơi đó, không phải của đường truyền.
- Bảng **Đường Internet** đọc cổng WAN của tường lửa, router: đang nối hay ngắt, đang tải bao nhiêu. Khai đường Internet kèm đúng tên cổng ở trang **Sơ đồ mạng**, bật giám sát cho thiết bị đó.
- Phần này chỉ để xem, chưa gửi cảnh báo.

### Speed test

- Mỗi ngày đo hai lượt, mặc định 06:30, 12:30. Mỗi lượt tải xuống 15 giây, tải lên 15 giây. Trong lúc đo, Internet của công ty chậm hẳn, nên chọn giờ ít người làm.
- Super Admin bấm **Chạy ngay** để đo thêm. Hai lượt cách nhau ít nhất 10 phút.
- Nhập tốc độ gói cước ở **Tuỳ chỉnh cách đo** thì có thêm phần trăm đạt được. Dưới 70% thì ô chuyển sang màu cảnh báo.
- Mặc định tự chọn máy chủ trả lời nhanh nhất trong danh sách của LibreSpeed. Máy chủ ở xa thường cho kết quả thấp hơn thật. Muốn so sánh giữa các ngày thì chọn cố định một máy chủ.
- Kết quả hiện trên màn hình giám sát ở khối **Speed test**, trong khối **Băng thông**.

### Lưu lượng lạ

EveSystem so lưu lượng 10 phút qua của từng cổng switch, router, tường lửa với cùng giờ đó của 7 ngày trước. Gấp từ 3 lần, đạt ít nhất 20 Mbps, kéo dài gần đủ 10 phút thì báo mức Cảnh báo. Đợt tăng vài phút không báo.

- **7 ngày đầu là đang học.** Chưa đủ số liệu thì trang **Internet**, khối **Băng thông** ghi còn mấy ngày, chưa báo gì. Hệ thống đã giám sát từ trước thì dùng luôn số liệu cũ.
- Việc chạy hằng đêm, hằng tuần như backup được tính vào mức thường, tuần đầu tiên có thể báo một lần.
- Một máy tải nhiều thì mọi cổng trên đường đi cùng tăng. EveSystem gộp thành một sự cố cho cả địa điểm, cổng gần máy đó nhất xếp đầu. Muốn xếp đúng thì khai đường nối giữa các switch ở **Sơ đồ mạng**.
- Đổi số lần, mức sàn hoặc tắt hẳn ở **Cài đặt**, **Ngưỡng cảnh báo**.

Trong trang sự cố:

1. **Các cổng cùng tăng:** lưu lượng lúc phát hiện, mức thường, đang nối tới đâu.
2. **Máy gây ra:** cộng nhật ký tường lửa đúng 10 phút đó, xếp máy dùng nhiều nhất lên đầu. Phần này cần FortiGate gửi nhật ký forward traffic, xem tài liệu Cài đặt, vận hành. Không có thì chỉ biết tới cổng.
3. **Xem cổng**, **Nhật ký lúc đó**, **Tắt cổng này.** Nút tắt cổng mở kịch bản **Tắt một cổng** đã điền sẵn thiết bị, tên cổng. Anh vẫn xem lệnh, xác nhận rồi mới chạy. Cổng nối tới switch, router, tường lửa thì bị từ chối.
4. **Bình thường:** đã biết máy nào dùng vào việc gì thì bấm. Các cổng đó lên tới mức này không báo nữa trong 8 ngày, đủ để EveSystem tự học mức mới. Chỉ Super Admin bấm được.

### Công ty có hai đường Internet

Ping, speed test đi bằng đường mà máy chủ EveSystem đang dùng. Muốn đo đường thứ hai thì phải thêm policy route trên tường lửa cho máy chủ này trong lúc đo. Trạng thái, lưu lượng của cả hai đường vẫn đọc được từ tường lửa.

## Cổng switch (từ v0.1.6)

Menu **Hạ tầng**, mục **Cổng switch**. Mặt trước của từng switch vẽ theo số cổng đọc được: cổng nào đang nối, đang tắt, có lỗi, dùng nhiều băng thông. Bấm một cổng để tới dòng của cổng đó trong bảng: tốc độ, lưu lượng, thiết bị nối ở đầu kia nếu đã khai trong sơ đồ. Mặt trước vẽ theo số liệu đọc được, không phải hình chụp của từng model.

Trang này chỉ xem, không bật tắt cổng.

## Bàn giao ca (từ v0.1.6)

Menu **Công việc**, mục **Bàn giao ca**.

1. Người đang trực bấm **Giao ca**, chọn người nhận, ghi lời dặn. Không ghi mật khẩu vào đây.
2. EveSystem tự gom việc trong ca: sự cố đang mở, việc còn dở, backup cần xem lại, phiếu thay đổi đang mở, cấu hình đã đổi, sự cố đã hết.
3. Người nhận thấy dòng nhắc ở trang Tổng quan, Hôm nay. Bấm **Xem rồi nhận ca**, đọc xong bấm **Nhận ca**.

- Nhận rồi thì phiếu không sửa, không xoá được. Chưa nhận thì người giao sửa hoặc thu hồi được.
- Ca trước quên giao thì bấm **Tự nhận ca**, phiếu ghi rõ là không có người giao.
- Mỗi lúc chỉ có một phiếu chờ nhận.
- Phiếu thay đổi, cấu hình trong phiếu chỉ Super Admin xem được.

## Nhật ký thiết bị (từ v0.1.3)

Menu **Giám sát**, mục **Nhật ký thiết bị**. Nhật ký của tường lửa, router, switch, máy chủ về một chỗ, tìm được cả khi thiết bị đã khởi động lại hoặc mất kết nối. Cách bật trên từng thiết bị nằm ở [Cài đặt, vận hành](cai-dat-van-hanh.md#nhật-ký-tập-trung).

- **Tìm:** gõ các từ cần có, không phân biệt hoa thường, gõ nửa đầu của từ cũng ra. Dòng phải có đủ mọi từ. Cụm từ đặt trong ngoặc kép. Dấu trừ để bỏ bớt, ví dụ `login failure -winbox`.
- **Lọc** theo thiết bị, mức, thời gian. Chọn **Tự chọn** để nhập giờ bắt đầu, giờ kết thúc.
- **Biểu đồ** phía trên danh sách cho biết lúc nào nhiều dòng, phần cảnh báo, lỗi có màu riêng. Bấm một cột để xem riêng khoảng giờ đó. Khoảng quá dài thì không có biểu đồ.
- Mỗi trang 200 dòng, mới nhất ở trên. Bấm **Xem dòng cũ hơn** để đi tiếp.
- Mật khẩu xuất hiện trong nhật ký được ẩn khi hiện lên trang.
- **Nhờ AI giải thích** lấy 40 dòng mới nhất đang hiện, đưa qua bước xem bản đã che như mọi câu hỏi AI khác.
- Trang sự cố có nút **Nhật ký lúc đó**: từ 10 phút trước tới 10 phút sau khi sự cố bắt đầu. Trang thiết bị có nút **Nhật ký**: 24 giờ qua.
- **Nguồn gửi:** địa chỉ nào đang gửi, địa chỉ nào chưa biết của ai, thiết bị nào chưa gửi trong 24 giờ.
- Giờ của mỗi dòng là lúc EveSystem nhận được, không phải giờ trên thiết bị, nên đồng hồ thiết bị sai cũng không lệch.
- Nhật ký không sửa, không xoá được từ trang web.

## Kênh gửi cảnh báo

Mở **Cài đặt**, mục **Kênh gửi**. Khai báo cả chat lẫn email: một kênh lỗi thì kênh còn lại vẫn tới.

**Zalo Bot**

1. Mở Zalo trên điện thoại, tìm Official Account "Zalo Bot Manager", tạo bot, chép Bot Token.
2. Ở EveSystem chọn Zalo Bot, dán Bot Token, bấm "Lưu kênh chat".
3. Nhắn một tin bất kỳ cho bot vừa tạo, quay lại bấm "Tìm người nhận", chọn đúng tên.
4. Bấm "Gửi thử".

Gói miễn phí có 3.000 tin mỗi tháng, trang này hiện số tin đã dùng. **Telegram** làm tương tự, tạo bot bằng BotFather.

**Email Gmail**

1. Bật 2-Step Verification cho tài khoản Google, tạo App Password riêng cho EveSystem.
2. Nhập địa chỉ Gmail, App Password, người nhận, bấm "Lưu email", bấm "Gửi thử".
3. "Người nhận báo cáo tháng" là người quản lý nhận báo cáo, không nhận cảnh báo. Email chỉ đi khi bấm Gửi báo cáo ở trang Báo cáo.

**Báo khi EveSystem ngừng chạy**

VM tắt hoặc mất Internet thì EveSystem không tự gửi tin được. Healthchecks.io chờ tín hiệu mỗi 5 phút, quá 15 phút không thấy thì gửi email.

1. Tạo tài khoản ở healthchecks.io, thêm một check, đặt Period 5 phút, Grace Time 10 phút. Không đặt tên công ty vào tên check.
2. Chép ping URL vào EveSystem, bấm Lưu.
3. Sắp tắt VM lâu thì bấm Tạm dừng trước, xong việc bấm Bật lại. Nút này cần API key loại read-write của project trên Healthchecks.io.

Khoá, mật khẩu lưu có mã hoá, không hiện lại trên trang. Một kênh lỗi thì EveSystem tự thử lại, trang Hôm nay hiện lý do. Mất Internet lâu thì các tin bị giữ lại được gộp thành một tin khi có mạng.

## Theo dõi backup của Synology

Trang **Backup** cho biết job nào của Active Backup for Business đạt, job nào lỗi trong 7 ngày gần nhất. NAS tự gửi kết quả về EveSystem trong mạng nội bộ, không cần Internet.

1. Thêm NAS vào mục **Thiết bị**, loại **Lưu trữ**, ghi **IP quản trị**.
2. Mở **Backup**, bấm **Thêm nguồn**, chọn NAS rồi bấm **Lưu**.
3. EveSystem hiện một địa chỉ riêng cho NAS này. Sao chép ngay, địa chỉ chỉ hiện một lần. Trong đó có mã bí mật nên không gửi qua chat, email.
4. Trên DSM mở **Control Panel**, **Notification**, **Webhooks**, thêm loại **Custom**, dán địa chỉ, chọn **POST**.
5. Bấm gửi thử trên DSM. Trang **Backup** có giờ của tin gần nhất là đạt.

Danh sách job tự có sau lần chạy đầu tiên. Job lỗi, chỉ xong một phần hoặc quá 26 giờ không có kết quả thì có cảnh báo. Job chạy hằng tuần thì bấm vào tên job, đổi số giờ thành 170. Tin sáng có thêm một dòng tổng kết backup trong 24 giờ.

- **Từ chối một tin gửi từ IP khác**: NAS có nhiều IP thì ghi đúng IP đó vào ô **IP gửi tin**.
- **Tin chưa đọc được kết quả**: tin thử của DSM nằm ở đây là bình thường. Nếu là kết quả backup thật thì báo lại để bổ sung cách đọc. Ngôn ngữ thông báo của DSM phải là tiếng Anh.
- Quên địa chỉ hoặc nghi bị lộ: mở nguồn đó, bấm **Tạo địa chỉ mới**, dán lại vào DSM.

## Quy trình, kế hoạch định kỳ

1. Vào **Quy trình** để xem 5 mẫu có sẵn, sửa cho đúng công ty hoặc thêm mẫu mới. Bấm **Tạo việc từ mẫu này** khi cần làm ngay, ví dụ nhân viên nghỉ việc.
2. Vào **Kế hoạch**, bấm **Thêm kế hoạch**: chọn chu kỳ tuần, tháng, quý hoặc năm, ngày của lần tới, quy trình đi kèm.
3. Tới hạn thì việc tự xuất hiện trong **Công việc**, có sẵn các bước để đánh dấu.

- Hệ thống kiểm tra kế hoạch 10 phút một lần. Máy tắt qua ngày tới hạn thì khi bật lại vẫn tạo đủ các lần đã lỡ, không tạo trùng.
- Thời gian **Tạm dừng** không được tạo bù. Thiết bị **Ngừng dùng** thì kế hoạch của thiết bị đó không tạo việc.
- Kế hoạch có quy trình đã ngừng dùng thì không bật chạy lại được, phải chọn quy trình khác trước.
- Kế hoạch đặt vào ngày 29, 30, 31 sẽ lấy ngày cuối tháng khi tháng đó ngắn hơn.
- Còn bước bắt buộc chưa xong thì không chốt được việc.
- Đổi các bước của quy trình sẽ tạo bản mới. Việc đã tạo giữ nguyên các bước của bản cũ.

## Second Brain (từ v0.1.3)

Một chỗ để tra cứu mọi thứ đã ghi: thiết bị, địa điểm, việc, quy trình, kế hoạch, ngày hết hạn, trang tự viết, tài liệu tải lên.

- **Tìm**: gõ không dấu, gõ từ cùng nghĩa cũng ra, ví dụ `wifi` ra cả `Wi-Fi`. Cột **Loại trang** thu hẹp kết quả.
- **Trang tự sinh** của thiết bị, địa điểm lấy thẳng từ danh mục nên luôn đúng số liệu mới nhất. Muốn thêm kinh nghiệm riêng thì bấm **Viết ghi chú**.
- **Sơ đồ, dải IP, VLAN, cấu hình** cũng là trang tự sinh. Trang sơ đồ ghi từng đường nối, trang dải IP ghi VLAN cùng các địa chỉ đang dùng, trang cấu hình là bản sao lưu mới nhất đã ẩn mật khẩu, khoá. Đánh dấu **Không gửi cho AI** ở thiết bị, địa điểm thì trang cấu hình, sơ đồ của nó cũng không gửi.
- **Trang của anh**: viết bằng Markdown. Gõ `[[tên trang]]`, `[[tên thiết bị]]` để nối sang trang khác, đổi tên trang thì liên kết cũ vẫn đúng.
- Mỗi lần lưu là một bản mới. Mở **Lịch sử sửa** để xem, khôi phục. Khôi phục cũng là một bản mới nên không mất gì.
- Có sẵn 3 trang ghim: cách vẽ sơ đồ, quy ước cấu hình, quy ước IP với VLAN. Đây là bản nháp, sửa lại cho đúng cách làm thật.
- **Không lưu mật khẩu ở đây.** Trang có chỗ giống mật khẩu thì không lưu được, màn hình chỉ rõ dòng nào. Ghi chú cũ có mật khẩu thì hiện `[đã ẩn]`.
- **Tải tài liệu lên**: PDF, Word (.docx), Excel (.xlsx), .md, .txt, tối đa 20 MB. Phần chữ có mật khẩu thì ẩn đi, file gốc giữ nguyên. PDF là ảnh quét thì chỉ tìm được theo tên file, ghi chú.
- **Xoá** trang, tài liệu thì lấy lại được trong 30 ngày, ở mục **Trang, tài liệu đã xoá**.
- **Không gửi trang này cho AI**: trợ lý bỏ qua hẳn trang đó.
- **Xuất Markdown** cần mã MFA. File xuất ra còn tên máy, địa chỉ IP nên cất cẩn thận.

## Trợ lý AI (từ v0.1.3)

AI chỉ đọc bản đã che. AI không chạy lệnh, không đăng nhập thiết bị, không thấy mật khẩu. Các trang Hỏi AI chỉ trả lời bằng chữ, muốn trợ lý tra cứu nhiều bước, tạo việc, ghi chú thì dùng [Trò chuyện](#trò-chuyện-từ-v013).

### Kết nối Model AI

Vào **Trợ lý**, **Kết nối Model AI**. Trang có 13 cách kết nối, mỗi cách là một thẻ:

| Loại | Thẻ | Trả tiền |
| --- | --- | --- |
| Gói đăng ký | Claude Code, ChatGPT | Theo gói đang có |
| API key | Anthropic API, OpenAI, OpenRouter, Google Gemini, Groq, DeepSeek, Ollama Cloud, Muse | Theo lượng dùng |
| Cổng tương thích | OpenAI Compatible, Anthropic Compatible | Tuỳ cổng |
| Máy riêng | Ollama, [cách cài](cai-dat-van-hanh.md#cài-ollama) | Không, nội dung không ra khỏi mạng công ty |

1. Mở **Kết nối thêm nhà cung cấp**, bấm vào một ô.
2. Nhập key rồi bấm **Kiểm tra và lưu**, hoặc bấm nút đăng nhập với ChatGPT, Claude Code. EveSystem hỏi thử một câu ngắn, sai thì không lưu.
3. Kết nối xong, thẻ nằm cuối mục **Thứ tự dùng**. Bấm tên model để đổi model, chọn **Mức suy nghĩ** nếu cần.
4. Bấm **Thử một câu** ở cuối trang.

**Thứ tự dùng.** Thẻ trên cùng là **MAIN**, trả lời các cuộc trò chuyện. MAIN hết lượt hoặc lỗi khoá thì EveSystem tự chuyển sang Dự phòng 1, rồi Dự phòng 2. Kéo thẻ hoặc bấm mũi tên để đổi thứ tự. Một thẻ nhận nhiều key, dùng lần lượt từ trên xuống.

> **Lưu ý:** thẻ dự phòng là thẻ tính tiền thì lúc chuyển sang sẽ tốn tiền, trong trần của tháng. Không muốn vậy thì tắt key hoặc ngắt kết nối thẻ đó. Muốn nội dung không bao giờ ra Internet thì chỉ kết nối Ollama, tắt hoặc ngắt các thẻ khác.

**Model việc nền** dùng cho dịch, tóm tắt, giải thích lỗi, soạn nháp. Để **Tự động** thì EveSystem chọn một model nhẹ, một model vừa của MAIN, mỗi ngày xem lại một lần.

- Mọi thẻ đều gửi bản đã che, kể cả Ollama.
- Key chỉ nhập, không xem lại được. Trang chỉ hiện 4 ký tự cuối.
- **ChatGPT**: vào **Settings**, **Data controls** của ChatGPT, tắt mục cho phép dùng nội dung để cải tiến model. Đây không phải cách kết nối chính thức của OpenAI nên có thể bị chặn bất cứ lúc nào.
- **Claude Code**: phải [bật container](cai-dat-van-hanh.md#bật-claude-code) trước. Chỉ dùng cho chính người đăng ký gói.
- **DeepSeek**: máy chủ đặt tại Trung Quốc, phải đánh dấu **Tôi đã hiểu** mới lưu được key.

### Hỏi AI

| Việc | Dùng khi |
| --- | --- |
| Hỏi đáp | Tra thiết bị, quy trình, việc đã ghi, sự cố, tài liệu trong Second Brain |
| Giải thích lỗi | Dán đoạn nhật ký, thông báo lỗi |
| Dịch, tóm tắt thông báo | Thông báo tiếng Anh của hãng. Bản gốc hiện cạnh bản dịch, số hoặc mã bị lệch thì có cảnh báo |
| Gợi ý kịch bản | Chọn giúp một kịch bản đã duyệt, điền sẵn giá trị đọc được |
| Soạn nháp kịch bản | Viết nháp để sửa. Lưu xong vẫn phải duyệt bằng mã MFA |
| Tóm tắt việc đã làm | Gom việc đã ghi thành vài ý để đưa vào báo cáo |

Trang sự cố, phát hiện bảo mật, Second Brain có nút hỏi thẳng về trang đang xem.

Danh sách câu đã hỏi chỉ hiện với người hỏi. Super Admin xem được của mọi người.

1. Nhập câu hỏi, bấm **Che rồi cho xem trước**. Chưa có gì được gửi đi ở bước này.
2. Đọc **Bản sẽ gửi cho AI**. Chữ tô vàng là chỗ đã che. Còn tên riêng, thông tin nhạy cảm nào thì gõ vào **Che thêm**.
3. Bấm **Gửi bản đã che**. Còn chỗ giống mật khẩu thì nút Gửi bị khoá tới khi che hoặc sửa xong.
4. Câu trả lời hiện dần, nhãn được đổi lại thành tên thật. Đóng trang thì câu trả lời vẫn được lưu.

Câu trả lời của AI có thể sai. Đối chiếu lệnh, menu với tài liệu của hãng trước khi làm.

### Hạn mức, tắt AI

- Dùng gói đăng ký: trang **Kết nối Model AI** hiện giờ dùng lại được khi hết lượt, ChatGPT có thêm phần trăm đã dùng.
- Dùng API key: trần 20 USD mỗi tháng, tính chung mọi thẻ tính tiền, sửa được. Tới 80% thì gửi tin qua kênh cảnh báo, tới 100% thì ngừng gọi các thẻ tính tiền, gói đăng ký với Ollama vẫn chạy. Số tiền là ước tính theo bảng giá, chưa gồm thuế.
- **Tắt AI**: câu đang hỏi dừng lại, không có gì được gửi đi. Second Brain, các trang khác vẫn dùng bình thường.
- **Ngắt kết nối** trong nút ba chấm của thẻ: xoá key, mã đăng nhập khỏi EveSystem.

## Trò chuyện (từ v0.1.3)

Trợ lý tự tìm trong Second Brain, xem số liệu rồi trả lời kèm link trang đã đọc. Không thấy thì trợ lý nói là không có. Mở bằng mục **Trò chuyện** trong menu, hoặc nút **Hỏi trợ lý** ở đầu mọi trang. Mở từ trang nào thì hỏi được ngay về trang đó.

Từ v0.1.7, trang có ba cột: danh sách bên trái, cuộc đang mở ở giữa, thông tin bên phải. Kéo vạch giữa hai cột để đổi bề rộng, bấm nút ở hai đầu dòng tên để ẩn, hiện. Mỗi tài khoản chỉ thấy các cuộc trong danh sách của mình.

1. Gõ câu hỏi hoặc việc cần làm, nhấn Enter để gửi, Shift + Enter để xuống dòng. Tên, IP, mật khẩu trong câu được che trước khi gửi.
2. Trợ lý cần đọc trang nào lần đầu thì hiện thẻ **Xem bản đã che**. Đọc lại, còn chỗ cần giấu thì **Che thêm**, xong bấm **Cho gửi bản đã che**. Trang không đổi thì lần sau không hỏi lại. Bấm **Không gửi trang này** thì trợ lý trả lời bằng phần còn lại.
3. Mở **Đã gửi gì cho AI** dưới câu trả lời để xem đúng chữ đã gửi.

### Chọn model, thêm file, lệnh nhanh

- **Chọn model**: bấm tên model dưới ô nhập. **Theo thứ tự Models** là dùng thẻ MAIN, hết lượt thì chuyển thẻ kế tiếp. Chọn một model cụ thể thì cuộc này chỉ dùng model đó, model mất kết nối thì báo lỗi chứ không tự gửi sang hãng khác. Kéo **Mức suy nghĩ** ở cuối khung chọn, mức cao trả lời kỹ hơn, chậm hơn.
- **Vòng phần trăm** cạnh tên model là phần ngữ cảnh đã dùng. Gần đầy thì nên mở cuộc mới.
- Nút **+** trong ô nhập có các mục sau:

| Mục | Dùng để |
| --- | --- |
| Đính kèm file (Ctrl + U) | Gửi PDF, Word, Excel, TXT, MD, CSV, LOG, file cấu hình. EveSystem chỉ lấy phần chữ, hiện bản đã che, anh bấm **Đính kèm** thì mới đi theo câu hỏi. Tối đa 5 file mỗi câu, mỗi file 20.000 chữ |
| Gửi ảnh | Bôi kín rồi gửi ảnh chụp màn hình |
| Chọn ghi chú trong Second Brain | Hỏi thẳng về một trang |
| Lệnh nhanh | Gõ `/` ở đầu ô nhập: `/plan`, `/moi`, `/model`, `/ghi-chu`, `/file`, `/anh`, `/xuat`, `/dung` |
| Gợi ý câu tiếp theo | Model nhẹ đoán một câu, hiện mờ trong ô trống, nhấn Tab để dùng. Tắt sẵn, mỗi gợi ý là một lần gọi AI |
| Chỉ lập kế hoạch, không làm gì | Trợ lý chỉ đọc rồi viết các bước |

- Đang trả lời thì nút gửi thành nút **Dừng câu này**.
- **Sửa, hỏi lại** dưới câu đã hỏi: gửi lại câu đã sửa, câu trả lời cũ cùng các câu sau được thay.

### Tìm lại, sắp xếp các cuộc

- Ô **Tìm trong trò chuyện** tìm cả tên lẫn nội dung, gõ không dấu cũng ra. Trang **Second Brain** cũng tìm được, có nhóm **Cuộc trò chuyện** riêng.
- Nút ba chấm ở từng dòng: ghim, chuyển vào thư mục, đổi tên, xuất file `.md`, đánh dấu chưa đọc, lưu trữ, xoá.
- **Lưu trữ** cất cuộc đó ra khỏi danh sách, mở lại ở mục **Đã lưu trữ** cuối danh sách. **Xoá** thì cuộc đó rời danh sách, không mở lại được.
- Nhấn Alt + N để mở cuộc mới. Đang chọn thư mục nào thì cuộc mới nằm trong thư mục đó.

### Trợ lý được làm gì

| Mức | Gồm | Trợ lý làm thế nào |
| --- | --- | --- |
| Đọc | Second Brain, số liệu, trạng thái | Tự làm |
| Việc nhỏ | Tạo ghi chú, tạo việc, nhắc hạn | Làm ngay, có nút **Hoàn tác** |
| Sửa, xoá | Sửa, xoá ghi chú, chốt việc | Hiện thẻ, anh bấm **Đồng ý** từng lần |
| Lệnh chỉ xem | Kịch bản đã duyệt mức **Chỉ đọc** | Tự chạy khi phiên cấp quyền của anh đang mở cho đúng thiết bị đó. Chưa mở quyền thì chỉ điền sẵn |
| Lệnh thay đổi | Kịch bản đã duyệt mức **Có thay đổi** | Chỉ điền sẵn. Anh xem, duyệt ở trang **Chạy lệnh** |
| Không bao giờ | Gõ lệnh tự do, xem mật khẩu, tự duyệt, đổi quyền, tắt nhật ký | Bị từ chối, ghi vào Nhật ký kiểm toán |

- Cuộc nào trợ lý đã đọc sự cố, tài liệu tải lên, phát hiện, kết quả backup, hoặc anh đã dán đoạn dài, gửi ảnh, thì **việc nhỏ cũng phải hỏi trước**. Vì sao: những chỗ đó do người ngoài hoặc thiết bị viết ra, có thể chứa câu cài bẫy.
- **Kết quả chạy trên thiết bị** luôn hiện bản đã che cho anh xem trước khi gửi cho AI, lần chạy nào cũng hỏi. Bấm **Không gửi kết quả này** thì trợ lý không biết thiết bị trả lời gì, anh vẫn xem được ở trang Chạy lệnh.
- Muốn trợ lý tự chạy lệnh chỉ xem: vào **Chạy lệnh**, bấm **Cấp quyền**, chọn thiết bị, chọn mức **Chỉ đọc**, nhập mã MFA. Hết giờ, đăng xuất hoặc bấm **Dừng khẩn cấp** thì trợ lý không chạy được nữa.
- Mỗi câu hỏi trợ lý chạy tối đa 3 lần, mỗi lần tối đa 5 thiết bị. Domain Controller phải nhập mật khẩu mỗi lần nên trợ lý không tự chạy.
- **Hoàn tác** chỉ dùng được khi mục đó chưa ai sửa thêm. Chốt việc không hoàn tác được.
- Việc trợ lý làm ghi vào nhật ký là "tên của anh, qua trợ lý AI".

### Các cách dùng khác

- **Chỉ lập kế hoạch, không làm gì**: trợ lý chỉ đọc rồi viết các bước, rủi ro, cách quay lại.
- **Gửi ảnh**: chọn ảnh hoặc dán bằng Ctrl + V, kéo để **Bôi kín**, dùng **Cắt ảnh** nếu cần. EveSystem không tự che được chữ trong ảnh nên lần nào cũng phải tự xem lại, đánh dấu xác nhận. Ảnh gốc không rời máy anh, vị trí GPS bị bỏ.
- **Lưu thành ghi chú**: mở sẵn trang viết ghi chú với câu trả lời, sửa xong mới lưu. Ghi chú này, ghi chú do trợ lý tạo là **trang riêng** của tài khoản đó. Muốn cả nhóm thấy thì mở trang, bấm **Chia sẻ cho mọi người**.
- **Tạo việc**: mở trang Ghi nhanh việc với nội dung điền sẵn, xem lại rồi mới lưu.
- **Rút bài học**: hiện ở trang việc đã chốt, nhờ trợ lý viết ghi chú nguyên nhân, cách xử lý.
- Trang đánh dấu **Không gửi trang này cho AI** thì trợ lý không đọc. Khi có trang như vậy khớp câu hỏi, chỉ mình anh thấy tên trang.
- Cuộc 12 tháng không dùng thì tự rời danh sách. Ghim thì giữ lại.
- Mỗi câu trợ lý dùng tối đa 8 lượt. Dùng API key thì tính tiền chung trong trần tháng. Tắt AI thì chỉ Trò chuyện, Hỏi AI dừng.

### Robot Trợ lý Eve (từ v0.1.7)

Robot ở góc phải dưới có trên mọi trang, trừ trang Trò chuyện. Số màu vàng là số cảnh báo đang mở. Có cảnh báo chưa ai nhận thì mắt robot mở to, ăng-ten phát sóng. Bấm vào robot để mở hộp thoại, nhấn Esc để đóng.

| Nút | Làm gì |
| --- | --- |
| Cảnh báo | Các sự cố đang mở, bấm vào thì mở đúng chỗ lỗi |
| Báo cáo hôm nay | Sự cố, backup, việc của hôm nay, tuần này, tháng này |
| Backup | Job cần xem lại |
| Internet | Băng thông, thời gian trả lời, VPN của từng thiết bị cửa ngõ |
| Thêm việc | Ghi việc hạn hôm nay. Đang mở trang thiết bị thì việc gắn luôn với thiết bị đó. Có nút **Hoàn tác**, **Dời sang mai** |
| Kết nối nhanh | Thiết bị vừa mở gần đây, tìm theo tên, IP |
| Sắp hết hạn | Mục hết hạn trong 60 ngày tới |
| Liên hệ | Email, Fanpage, Zalo của nơi hỗ trợ |

- **Không cần AI, không cần Internet:** các nút trên, câu gõ quen thuộc như "báo cáo tuần này", "ssh fw-truso", "Thêm việc: thay quạt nguồn".
- **Câu khác** chuyển cho trợ lý AI, che tên, IP, mật khẩu như ở trang Trò chuyện. Robot biết đang mở trang nào nên hỏi "thiết bị này" là được. Câu nào cần xem hoặc đồng ý trước thì có nút mở trang Trò chuyện để trả lời.
- **Sang trang khác** nội dung vẫn còn tới khi đăng xuất. Nút dấu cộng ở đầu hộp thoại để bắt đầu cuộc mới, các câu đã hỏi AI vẫn còn trong Trò chuyện.
- **Tuỳ chọn:** Cài đặt, mục **Trợ lý Eve**. Mỗi tài khoản tự chọn nút, thứ tự, ẩn hoặc hiện robot. Nơi liên hệ dùng chung, chỉ Super Admin sửa.
- **Màn hình giám sát:** robot chỉ hiện khi có người động chuột hoặc có cảnh báo chưa ai nhận, bấm vào thì mở danh sách cảnh báo, không trò chuyện được.

## Chạy lệnh: thư viện kịch bản (từ v0.1.3)

### Kịch bản có sẵn

EveSystem đưa sẵn các kịch bản dưới đây vào thư viện, đều ở trạng thái **Chờ duyệt**. Mở từng kịch bản, đọc lệnh, bấm **Xem, duyệt** thì mới chạy được.

| Kịch bản | Mức | Hãng | Ghi chú |
| --- | --- | --- | --- |
| Kiểm tra sức khoẻ thiết bị | Chỉ đọc | Cả 8 | Đặt lịch mỗi sáng |
| Chẩn đoán mất mạng | Chỉ đọc | Cả 8 | Nhập IP không tới được |
| Chặn một IP | Có thay đổi | MikroTik, FortiGate | Tường lửa phải có sẵn luật chặn dùng nhóm `EVE-Chan` |
| Tắt một cổng, Bật một cổng | Có thay đổi | MikroTik, FortiGate, Cisco, Ruijie, Aruba CX | Cổng nối tới switch, router, tường lửa thì bị từ chối |
| Đổi mô tả cổng, Đặt mô tả cho cổng chưa có | Có thay đổi | Như trên, FortiGate chỉ đổi được | Tách hai kịch bản để hoàn tác về đúng chữ cũ |
| Gán VLAN cho cổng | Có thay đổi | Cisco, Ruijie, Aruba CX | Chỉ cổng access. Cổng trunk, uplink bị từ chối |
| Khởi động lại dịch vụ Linux | Có thay đổi | Linux | Không nhận dịch vụ mạng, SSH, tường lửa, Docker |
| Mở khoá tài khoản AD | Có thay đổi | Active Directory | Tài khoản quản trị bị từ chối. Đang khoá tới khi có hồ sơ thử trên DC của anh |

Chuẩn bị cho **Chặn một IP** trên MikroTik, làm một lần: Winbox, **IP**, **Firewall**, tab **Filter Rules**, thêm luật Chain `forward`, tab **Advanced** chọn Src. Address List `EVE-Chan`, tab **Action** chọn `drop`, kéo lên trên các luật cho phép. Muốn chặn cả đường vào chính router thì thêm một luật nữa với Chain `input`. Vì sao: EveSystem chỉ được thêm IP vào nhóm của mình, không được sửa luật tường lửa.

EveSystem biết cổng nào là uplink nhờ đường nối trong **Sơ đồ** cùng gợi ý LLDP. Chưa khai sơ đồ thì phần này không chặn được, anh tự kiểm tra tên cổng.

### Chạy một kịch bản

Thiết bị cần có tài khoản **Đọc cấu hình** đã chọn hãng. Kịch bản có thay đổi cần thêm tài khoản **Quản trị** qua SSH.

1. Mở kịch bản, bấm **Chọn thiết bị, chạy**. Đánh dấu thiết bị, nhập giá trị, bấm **Xem lệnh sẽ chạy**.
2. Đọc từng lệnh. Đây là đúng từng chữ sẽ gửi, không có lệnh nào khác.
3. Lệnh có thay đổi thì chọn phiếu thay đổi có sẵn hoặc ghi nhanh một phiếu mới ngay trên trang.
4. Chọn thời hạn quyền, nhập mã MFA hoặc dùng Face ID, bấm **Duyệt, chạy**.
5. Trang tự cập nhật từng bước. Xong thì mở phiếu thay đổi, bấm **Đã làm xong** rồi đóng phiếu.

Với lệnh có thay đổi, EveSystem luôn làm theo thứ tự: sao lưu cấu hình, chạy từng bước, đọc lại cấu hình. Sao lưu lỗi thì không chạy. Bước nào không đạt thì dừng ngay, đưa thiết bị về như cũ, không chạy tiếp sang thiết bị sau.

| Kết quả | Nghĩa là |
| --- | --- |
| Đạt | Mọi bước đạt |
| Đã về như cũ | Có bước không đạt, cấu hình đọc lại trùng bản trước khi chạy |
| Còn thay đổi | Chưa chắc thiết bị đã về như cũ. Lệnh hoàn tác soạn sẵn nằm ngay trên trang để anh chép |
| Không đạt | Có bước đọc không đạt, chưa đổi gì trên thiết bị |

- **Hoàn tác** một lần chạy đã đạt: mở lần chạy đó, bấm **Hoàn tác**, nhập mã MFA.
- MikroTik chạy trong Safe Mode nên tự về như cũ khi mất kết nối. Lệnh cắt luôn đường vào router thì router mất khoảng 16 phút mới tự về (đo trên RouterOS 7.24.8 ảo). EveSystem kiểm lại mỗi 3 phút, ghi vào lần chạy khi thấy đã về.
- Linux, FortiGate, switch không có cơ chế tự về. Mất kết nối giữa chừng thì phải vào bằng đường dự phòng, dùng lệnh hoàn tác soạn sẵn.

### Quyền chạy, dừng khẩn cấp

- Quyền gắn với đúng thiết bị, đúng mức, đúng lần đăng nhập đã nhập mã. Mặc định 30 phút, tối đa 8 giờ. Quá 2 giờ phải đánh dấu ô xác nhận.
- Quyền còn hạn thì lần chạy sau không hỏi mã nữa, nhưng lệnh có thay đổi vẫn phải xem, bấm duyệt từng lần.
- Hết giờ, đăng xuất, bấm **Thu hồi** hoặc **Dừng khẩn cấp** là mất quyền ngay.
- **Dừng khẩn cấp** hiện ở đầu mọi trang khi có quyền đang mở hoặc có lệnh đang chạy. Bấm một lần: ngắt kết nối tới thiết bị, thu hồi mọi quyền, tạm ngưng lịch chạy. Muốn chạy lịch lại thì vào **Chạy lệnh**, bấm **Bật lại lịch chạy**.
- Lệnh đã gửi tới thiết bị thì không rút lại được. Ví dụ dịch vụ Linux đang khởi động lại vẫn chạy nốt.

### Chạy theo lịch, lịch sử

- Mở kịch bản chỉ đọc, bấm **Đặt lịch**. Kịch bản có thay đổi không đặt lịch được.
- Lịch dùng tài khoản **Đọc cấu hình**. Tài khoản này trên thiết bị phải là loại chỉ đọc, xem bảng ở [Cài đặt, vận hành](cai-dat-van-hanh.md#tài-khoản-trên-thiết-bị-cho-phần-chạy-lệnh).
- VM tắt quá 30 phút so với giờ hẹn thì bỏ lần đó, đợi lần sau.
- **Lịch sử chạy** ghi ai duyệt, lúc nào, thiết bị, lệnh, câu trả lời đã che mật khẩu, có phải AI đề xuất. Không sửa, không xoá được.

### Hãng nào được chạy lệnh thay đổi

Trang **Chạy lệnh**, mục **Hãng được chạy lệnh thay đổi**. Bản này mở MikroTik, Linux vì đã thử chạy, thử hoàn tác. Hãng khác chỉ chạy lệnh đọc.

Muốn mở thêm một hãng: thử từng kịch bản trên một thiết bị phụ, thử hoàn tác, thử rút dây giữa chừng, rồi bấm **Ghi hồ sơ thử**, ghi model, firmware, ngày thử, kết quả. Hồ sơ **Không đạt** khoá hãng đó lại ngay.

> **Cảnh báo:** chưa thử trên thiết bị phụ thì đừng ghi **Đạt**. Lệnh mẫu của FortiGate, Cisco, Ruijie, Aruba viết theo tài liệu hãng, có thể khác với firmware của anh.

### Tự soạn kịch bản

1. Vào **Chạy lệnh**, bấm **Soạn kịch bản**. Ghi tên, dùng khi nào.
2. **Thêm ô nhập** cho giá trị thay đổi mỗi lần chạy. Ví dụ tên ô `ip`, kiểu **IP ngoài Internet**. Trong lệnh ghi `{ip}`.
3. Mỗi bước chọn hãng, ghi lệnh mỗi dòng một lệnh, chọn khi nào là đạt. Bước có thay đổi phải có **Lệnh hoàn tác** hoặc lý do không hoàn tác được. Mục **Lệnh mẫu theo từng hãng** ở cuối trang để tham khảo.
4. Bấm **Kiểm tra lệnh** để biết mức **Chỉ đọc** hay **Có thay đổi** trước khi lưu. Bấm **Lưu, chờ duyệt**.
5. Ở trang kịch bản, điền giá trị rồi bấm **Xem lệnh sau khi điền** để thấy đúng từng chữ sẽ gửi.
6. Bấm **Xem, duyệt**, đọc lại, nhập mã MFA.

- Chỉ lưu được lệnh nằm trong danh sách cho phép. Lệnh xoá trắng thiết bị, đổi tài khoản, tắt nhật ký, ghép nhiều lệnh bằng `;` hoặc `|` đều bị từ chối, màn hình ghi rõ lý do.
- Mỗi lần sửa thành một bản mới, phải duyệt lại. Bản đã duyệt không sửa được, kể cả sửa thẳng trong cơ sở dữ liệu.
- Kịch bản không xoá được, chỉ **Ngừng dùng**, để sau này đối chiếu với nhật ký.
- Điều kiện **Trả lời có chữ** tìm đúng cả từ: `active` không khớp `inactive`.
- Kịch bản có sẵn sửa được như kịch bản khác. Đã sửa thì bản cập nhật của EveSystem không ghi đè lên.
- Windows chỉ nhận lệnh đọc.

## Bảo mật: phát hiện, bản vá (từ v0.1.3)

EveSystem so ô **Hãng**, **Model**, **Firmware** trong danh mục với hai danh sách công khai: vòng đời sản phẩm của endoflife.date, lỗ hổng đang bị khai thác (KEV) của CISA. Danh sách tải mỗi ngày, so sánh làm trong VM, không gửi danh mục thiết bị đi đâu.

| Phát hiện | Mức | Cần làm |
| --- | --- | --- |
| Đã hết hỗ trợ | Cao, riêng RouterOS là Trung bình | Lên kế hoạch nâng nhánh |
| Hết hỗ trợ trong 90 ngày tới | Trung bình | Chuẩn bị trước |
| Có bản vá mới trong cùng nhánh | Thấp | Cập nhật trong giờ bảo trì |
| Sản phẩm có lỗ hổng đang bị khai thác | Cao | **Tự đối chiếu phiên bản**, vì danh sách của CISA không ghi phiên bản |

1. Vào **Bảo mật**, mở một mục để đọc vì sao nguy hiểm, bằng chứng, cách sửa.
2. Bấm **Tạo việc từ mục này** để đưa vào Sổ việc.
3. Sửa xong thì cập nhật ô **Firmware** của thiết bị. Lần kiểm tra sau không còn thấy lỗi thì mục chuyển sang **Chờ xác nhận**, anh xem lại rồi bấm **Xác nhận đã sửa**.
4. Không sửa ngay được thì chọn **Chấp nhận rủi ro**, ghi lý do, ngày xem lại. Tới ngày đó mục tự mở lại.

- Hạn mặc định: Nghiêm trọng làm ngay, Cao 7 ngày, Trung bình 30 ngày, Thấp 90 ngày. Đổi hạn được trong từng mục.
- Khung **Chưa xét được bản vá** liệt kê thiết bị thiếu firmware hoặc không có trong danh sách. Không có phát hiện chưa chắc là an toàn.
- EveSystem đọc firmware từ danh mục, chưa tự hỏi thiết bị. Ô này cũ thì kết quả sai theo.

### Phạm vi được quét

Vào **Bảo mật**, bấm **Phạm vi được quét**.

1. Tải văn bản đồng ý lên **Second Brain**.
2. Bấm **Thêm dải**: chỉ nhận IP nội bộ (10.x, 172.16 tới 172.31, 192.168), lớn nhất /20. Chọn văn bản, người ký, ngày hết hiệu lực, nhập mã MFA.
3. Thêm máy in, camera, máy chấm công, thiết bị cũ vào **Không bao giờ quét**. Bỏ ra khỏi danh sách này phải nhập mã MFA.
4. Đặt **Khung giờ**, nên ngoài giờ làm việc. Ví dụ: ngày bắt đầu thứ Bảy, từ 22:00 tới 05:00.
5. Muốn tự quét thì mở lại dải, chọn **Tự quét** Hằng tuần hoặc Hằng tháng. Lần quét chạy ở lần mở khung giờ đầu tiên của tuần, của tháng.

Thiếu một trong các điều kiện trên thì không quét. Văn bản hết hạn thì dải đó tự ngừng.

### Quét lỗ hổng

Bộ quét dùng nmap ở tốc độ thấp: mở kết nối tới từng máy, đọc phiên bản dịch vụ, kiểm tra cấu hình yếu. Không khai thác, không dò mật khẩu, không làm nghẽn dịch vụ.

1. Vào **Bảo mật**, bấm **Quét lỗ hổng**.
2. Bấm **Quét ngay** ở dải cần quét. Đang ngoài khung giờ thì lần quét xếp hàng, tới giờ mới chạy. Mỗi lúc chỉ một dải.
3. Theo dõi tiến độ trong trang của lần quét. Đóng trang thì vẫn quét tiếp. Dải /24 mất từ vài phút tới một giờ, tuỳ số máy.
4. Bấm **Dừng quét** khi mạng có dấu hiệu chậm, khoảng 15 giây sau là không còn gói tin nào được gửi.
5. Xem điểm yếu trong từng máy, bấm vào để đọc vì sao, cách sửa, nguồn tài liệu. Xử lý như mục phát hiện ở trên.

| Mức | Bộ quét tìm được |
| --- | --- |
| Nghiêm trọng | Thiếu bản vá MS17-010, Heartbleed, Redis, MongoDB, Docker API, VNC không cần mật khẩu, Cisco Smart Install đang mở |
| Cao | Telnet, SMBv1, FTP cho vào không cần mật khẩu, SSH phiên bản 1, SSLv2, SSLv3, Memcached không mật khẩu, rsh, rlogin |
| Trung bình | SMB không bắt buộc ký số, Remote Desktop không bắt buộc NLA, thuật toán SSH đã bị phá, chứng chỉ hết hạn, rsync cho xem thư mục |
| Thấp | FTP không mã hoá, TLS 1.0, TLS 1.1, thuật toán SSH cũ, máy chưa có trong danh mục |

- Hết khung giờ mà chưa xong thì tạm dừng, lần mở khung giờ sau chạy tiếp. Quá 8 ngày chưa xong thì tự dừng.
- Rút văn bản đồng ý, thêm IP loại trừ giữa chừng thì có tác dụng trong khoảng 15 giây.
- **Công tắc bộ quét** ở cuối trang dừng mọi lần quét, chặn cả lịch tự quét tới khi bật lại.
- Khung **Chưa quét được** liệt kê thiết bị không trả lời, nằm ngoài dải, chưa ghi IP quản trị. Không có điểm yếu ở những thiết bị này chưa chắc là an toàn.
- Sửa xong thì quét lại. Không còn thấy lỗi thì mục chuyển sang **Chờ xác nhận**, máy tắt hoặc xem chưa hết thì mục giữ nguyên.
- Bộ quét không biết máy thiếu những bản vá nào khác, vì đọc phiên bản từ xa hay sai với Linux. Máy chặn hết các cổng thường dùng thì bộ quét không thấy. MongoDB đời mới đổi giao thức nên phép kiểm tra MongoDB chỉ đúng với bản cũ.
- Kết quả từng lần quét giữ 12 tháng.

### Quét sâu bằng Greenbone

Quét sâu chạy quét thường trước, sau đó giao từng nhóm bốn máy vừa trả lời cho Greenbone kiểm tra thêm hàng nghìn lỗi đã công bố. Cần một VM riêng, cách dựng nằm trong tài liệu [Cài đặt, vận hành](cai-dat-van-hanh.md#dựng-vm-greenbone).

1. Vào **Bảo mật**, **Quét lỗ hổng**, bấm **Nối Greenbone**. Chép IP, cổng, vân tay, tài khoản, mật khẩu do bộ cài in ra, nhập mã MFA.
2. Trạng thái **Đã nối** kèm ngày của dữ liệu lỗ hổng là dùng được. **Đang nạp dữ liệu** thì chờ, lần đầu có thể mất vài giờ.
3. Sửa dải cần quét sâu, đổi **Kiểu quét** thành **Quét sâu**. Lịch tự quét, nút **Quét ngay** đều theo kiểu này.
4. Trang của lần quét có thêm thanh tiến độ **Quét sâu bằng Greenbone**.

- Máy thử mất khoảng 10 phút, máy mở nhiều trang web có thể lâu hơn nhiều. Nên đặt khung giờ dài, ví dụ 22:00 tới 05:00. Hết giờ giữa chừng thì nhóm máy đang quét phải làm lại từ đầu ở lần mở sau.
- Chỉ chạy phép kiểm tra mà hãng xếp loại thu thập thông tin. Phép thử tấn công, phá dữ liệu, làm treo dịch vụ, dò mật khẩu, thử tài khoản mặc định đều bị bỏ, nên có lỗi chỉ dò được bằng cách thử tấn công thì Greenbone không báo.
- Để đọc phiên bản dịch vụ, Greenbone có đăng nhập ẩn danh vào FTP, thử một lần tài khoản không tồn tại tên `OpenVASVT` qua SSH. Máy được quét ghi lại lượt này trong nhật ký.
- Mức lấy theo điểm CVSS: từ 9 là Nghiêm trọng, từ 7 là Cao, từ 4 là Trung bình, còn lại là Thấp. Chỉ lấy kết quả có độ chắc chắn từ 70%.
- Phần giải thích, cách sửa của Greenbone giữ nguyên tiếng Anh. Lỗi mà quét thường đã báo thì không ghi thêm mục thứ hai.
- Chỉ lần quét sâu sau mới chuyển lỗi do Greenbone tìm ra sang **Chờ xác nhận**.
- Greenbone hỏng giữa chừng thì kết quả quét thường vẫn giữ, trang ghi rõ mấy máy chưa quét sâu được.

### Kiểm tra cấu hình

Sau mỗi lần đọc cấu hình, EveSystem so bản vừa đọc với khuyến nghị của hãng. Chỉ đọc, không sửa gì trên thiết bị. Nạp file cấu hình bằng tay cũng được kiểm tra.

| Loại | Xem gì | Đã thử |
| --- | --- | --- |
| FortiGate | 21 mục: cổng quản trị mở ra Internet, trusted hosts, MFA, policy quá rộng, SNMP, nhật ký | Cấu hình mẫu |
| MikroTik | 16 mục: dịch vụ quản trị, tường lửa chiều input, DNS mở, SNMP, MAC server | RouterOS 7.24.8 ảo |
| Cisco IOS, Cisco Business | 14, 8 mục: Telnet, mật khẩu, SNMP, Smart Install, giới hạn VTY | Cấu hình mẫu |
| Aruba, Aruba CX, Ruijie | 8, 8, 9 mục: tương tự Cisco | Cấu hình mẫu |
| Linux | 7 mục: SSH, tường lửa, tự cập nhật, đồng bộ giờ, tài khoản UID 0 | Ubuntu, Debian |
| Windows Server | 10 mục: SMB 1, NLA, tường lửa, NTLM, LLMNR, WDigest, TLS cũ, Print Spooler trên DC | Chưa thử máy thật |
| VMware ESXi | 7 mục: SSH, SLP, Lockdown Mode, khoá khi đăng nhập sai, nhật ký, giờ | Máy giả lập vSphere |
| Synology, QNAP | 9, 10 câu tự trả lời | Không cần |

1. Vào **Bảo mật**, bấm **Kiểm tra cấu hình**. Bảng trên cùng xếp thiết bị nhiều mục chưa đạt lên đầu.
2. Mở một thiết bị: mỗi mục chưa đạt có mức, vì sao nguy hiểm, dòng cấu hình liên quan đã che mật khẩu, cách sửa, link tài liệu của hãng.
3. Bấm **Xử lý mục này** để tạo việc, đổi hạn hoặc chấp nhận rủi ro.
4. Sửa trên thiết bị xong thì bấm **Đọc lại rồi kiểm tra**. Mục đã hết chuyển sang **Chờ xác nhận**, anh xem lại rồi mới đóng.

- **Chưa kết luận được** nghĩa là cấu hình không đủ căn cứ, có kèm lý do. Không phải là đạt.
- Khung **Chưa kiểm tra được** liệt kê thiết bị mạng, máy chủ, NAS chưa có kết quả, kèm lý do.
- **NAS:** Synology, QNAP không có tài khoản quản trị chỉ đọc, EveSystem không giữ tài khoản toàn quyền của NAS. Vì vậy anh mở trang quản lý NAS, xem từng mục rồi trả lời ngay trên trang này, nên làm lại mỗi 6 tháng. Hồ sơ thiết bị phải ghi hãng là Synology hoặc QNAP.
- Cách sửa có phần làm mất đường vào thiết bị nếu làm sai thứ tự. Luôn lưu cấu hình trước, giữ sẵn một phiên đang mở.

### Active Directory

Vào **Bảo mật**, bấm **Active Directory**. EveSystem đọc từ DC: tài khoản lâu không đăng nhập, thành viên nhóm quản trị, trạng thái đồng bộ giữa các DC. Chỉ đọc.

> Mới thử với DC giả lập, chưa thử trên Windows Server thật.

**Khai báo một DC, làm một lần:** làm theo [Tài khoản Domain Controller](tai-khoan-dc.md), sau đó bấm **Khai báo** ở dòng của DC. Cột bên phải của trang có gợi ý tên tài khoản, nhóm, script tải về. Thử kết nối đạt thì EveSystem mới lưu.

**Kiểm tra:**

1. Mở trang của DC, bấm **Kiểm tra ngay**.
2. Chọn số ngày coi là lâu không dùng, nhập mật khẩu của tài khoản kiểm tra. Lần nào cũng phải nhập vì EveSystem không giữ.
3. Trang tự cập nhật khi xong, thường trong một phút.

| Phần | Lưu ý |
| --- | --- |
| Lâu không dùng | AD chỉ cập nhật ngày đăng nhập sau 9 tới 14 ngày nên số ngày là gần đúng. Tài khoản dịch vụ, tài khoản dự phòng có thể nằm trong danh sách, hỏi trước khi khoá |
| Nhóm quản trị | Tính cả người vào nhóm qua nhóm khác. Schema Admins, Enterprise Admins chỉ có ở domain gốc |
| Đồng bộ | Chỉ thấy phần DC này nhận về. Lỗi, hoặc quá 24 giờ chưa đạt lần nào thì báo. Muốn xem DC khác thì khai báo thêm |

- Mục cần xử lý vào danh sách **Bảo mật**, chỉ ghi số lượng. Tên người chỉ nằm ở trang của DC, giữ kết quả của lần mới nhất.
- **Mở khoá người dùng:** vào **Chạy lệnh**, kịch bản **Mở khoá tài khoản AD**, nhập tên đăng nhập, mật khẩu tài khoản mở khoá. Phải thử trên DC ảo, ghi hồ sơ thử **Đạt** cho Active Directory thì mới chạy được.
- Nhập sai mật khẩu nhiều lần thì domain khoá chính tài khoản `svc-eve`, theo chính sách khoá của domain.

## Báo cáo tháng

1. Vào **Báo cáo**, chọn tháng, địa điểm. Mặc định là tháng trước.
2. Ghi **Nhận xét của IT**, phần này nằm ở đầu bản PDF.
3. Bấm **Tải PDF cho quản lý** hoặc **Tải Excel chi tiết**. Mỗi lần tải đều ghi vào nhật ký kiểm toán.
4. Muốn gửi email: kiểm tra ô **Gửi tới**, **Tiêu đề**, bấm **Gửi báo cáo**, đọc lại rồi bấm **Đồng ý, gửi**. Email có PDF, Excel đính kèm, gửi rồi không thu hồi được.

- Việc thuộc tháng nào thì tính theo ngày làm, chưa làm thì theo hạn. Bấm vào con số để mở **Công việc** với đúng bộ lọc đó.
- Mục sắp hết hạn tính tới ngày lập báo cáo, không phải ngày cuối tháng.
- **Gián đoạn** là thời gian có ít nhất một tường lửa, router, switch, máy chủ, thiết bị lưu trữ mất kết nối. Nhiều thiết bị mất cùng lúc chỉ tính một lần, không tính giờ bảo trì.
- **Lần backup đạt** tính trên các kết quả NAS đã gửi. Đêm nào NAS không gửi gì thì không nằm trong tỷ lệ này, xem cột "Lần đạt cuối" của từng job.
- **Tóm tắt sự cố (từ v0.1.7):** báo cáo gom các bản tóm tắt đã lưu trong tháng, kèm số sự cố Khẩn cấp chưa viết tóm tắt.
- Bản Excel có 7 trang tính: tổng hợp, danh sách việc, thiết bị sửa nhiều, sự cố, tóm tắt sự cố, backup, sắp hết hạn. Nội dung, kết quả của từng việc đều nằm trong bản này, cân nhắc trước khi gửi ra ngoài phòng IT.
- Email lỗi thì trang báo ngay lý do, sửa xong bấm gửi lại. EveSystem không tự gửi lại báo cáo.
- Tin sáng đầu tiên của tháng nhắc gửi báo cáo tháng trước. Đã khai người nhận thì trang Hôm nay cũng nhắc trong 10 ngày đầu tháng, gửi xong thì hết nhắc.

### Mẫu báo cáo của công ty (từ v0.1.7)

Vào **Cài đặt**, **Mẫu báo cáo**, chỉ Super Admin mở được. Có hai mẫu: tóm tắt sự cố, báo cáo tháng. Chưa tải mẫu lên thì dùng mẫu Word có sẵn.

1. Bấm tải mẫu có sẵn về xem cách đặt ô, hoặc mở file mẫu của công ty bằng Word, Excel.
2. Gõ tên ô vào chỗ cần điền, dạng `{{ten}}`, `{{nguyen_nhan}}`. Danh sách đủ các ô nằm ngay trên trang.
3. Lưu dạng `.docx` hoặc `.xlsx`, tải lên. Ô viết sai tên thì trang chỉ ra ngay, chưa nhận file.

- **Bảng có nhiều dòng:** làm một dòng mẫu, gõ các ô cùng nhóm, ví dụ `{{su_co.stt}}`, `{{su_co.ten}}`. EveSystem tự thêm dòng theo số lượng. Không có gì thì dòng đó bỏ trống.
- Chữ, màu, logo, đầu trang của file giữ nguyên.
- **Không nhận:** file có macro, file nhúng, liên kết ra ngoài, file quá 5 MB, file cũ `.doc`, `.xls`.
- Trong Excel, trang tính có dòng tự thêm thì không được có công thức, Table, ô gộp nhiều hàng. Đặt các phần này ở trang tính khác.
- Tải mẫu mới thì thay mẫu cũ. Bấm bỏ mẫu thì quay về mẫu có sẵn.

## Menu

Từ v0.1.6 menu chia theo việc, bấm tên nhóm để mở, đóng. Nhóm đang mở được nhớ trên trình duyệt đang dùng.

| Nhóm | Mục |
| --- | --- |
| Giám sát | Tổng quan, Sự cố, Nhật ký thiết bị, Màn hình giám sát |
| Công việc | Hôm nay, Bàn giao ca, Công việc, Kế hoạch, Quy trình, Báo cáo, Ngày hết hạn |
| Hạ tầng | Thiết bị, Cổng switch, Sơ đồ mạng, Tủ rack, IP, VLAN, Phiên kết nối, Kho vật tư |
| Thay đổi, backup | Phiếu thay đổi, Nhật ký thay đổi, Backup thiết bị, Backup máy chủ |
| An toàn | Bảo mật, Chạy lệnh |
| Trợ lý | Trò chuyện, Second Brain, Kết nối Model AI, Kiểm tra trò chuyện |

Mục nào tài khoản không được dùng thì không hiện. **Cài đặt** nằm ở cuối danh sách. Góc trái dưới cùng có mã phiên bản, thông tin bản quyền, nút thu nhỏ menu. Thu nhỏ rồi thì bấm hình của nhóm để hiện các mục, nhấn Ctrl + B để thu nhỏ hoặc mở rộng.

### Mục nào đã đổi chỗ so với v0.1.5

| Trước đây | Từ v0.1.6 |
| --- | --- |
| Hôm nay là trang mở đầu | Tổng quan là trang mở đầu, Hôm nay nằm ở nhóm Công việc |
| Nhóm Vận hành: Tổng quan, Sự cố | Nhóm Giám sát |
| Nhóm Vận hành: Hôm nay, Công việc, Kế hoạch, Quy trình, Báo cáo | Nhóm Công việc |
| Hạ tầng, Ngày hết hạn | Nhóm Công việc |
| Hạ tầng, Nhật ký thiết bị | Nhóm Giám sát |
| Hạ tầng, Sơ đồ | Hạ tầng, tách thành Sơ đồ mạng, Tủ rack |
| Hạ tầng: Phiếu thay đổi, Nhật ký thay đổi, Backup thiết bị, Backup máy chủ | Nhóm Thay đổi, backup |
| Hạ tầng: Bảo mật, Chạy lệnh | Nhóm An toàn |
| Hạ tầng: Trò chuyện, Second Brain | Nhóm Trợ lý |

Địa chỉ của các trang cũ vẫn dùng được, dấu trang đã lưu không phải sửa.

### Tìm nhanh

Bấm Ctrl + K ở trang nào cũng được, hoặc bấm ô tìm ở trên cùng. Gõ không dấu cũng ra.

- Gõ tên thiết bị, IP, tên việc để mở ngay.
- Gõ tên trang hoặc thao tác, ví dụ `backup`, `them thiet bi`, `bao tri`.
- Gõ thao tác kèm tên thiết bị, ví dụ `ssh fw-truso`, `cong sw-core`, `so do sw-tang2`, `ghi viec nas`.
- Phím mũi tên để chọn, Enter để mở, Esc để đóng. Enter khi chưa chọn dòng nào thì mở trang kết quả đầy đủ.

## Tài khoản, Cài đặt

Tên, ảnh đại diện, nút đăng xuất nằm ở góc phải trên cùng. Bấm vào tên hoặc ảnh để mở menu tài khoản:

- **Sửa tên**: đổi tên hiển thị. Tên đăng nhập giữ nguyên, nhật ký kiểm toán ghi theo tên đăng nhập.
- **Thay ảnh**: chọn ảnh, xem trước rồi bấm **Lưu ảnh**. Ảnh được cắt vuông ở giữa, xoá vị trí GPS. Bấm **Xoá ảnh** thì hiện lại chữ cái đầu của tên.
- **Đổi mật khẩu**, **Tài khoản, bảo mật**: mở trang tương ứng.
- **Chế độ màu**, **Bảng màu**: bấm là đổi ngay, không phải lưu.

Trang **Cài đặt** có danh mục ở bên trái, tài khoản không dùng được mục nào thì mục đó không hiện:

| Mục | Nội dung |
| --- | --- |
| Giới thiệu | Phiên bản, ngày phát hành, bản quyền, giấy phép |
| Hiển thị | Chế độ màu (Sáng, Tối, Hệ thống theo Windows, Theo giờ Việt Nam), 6 bảng màu, cỡ chữ, độ dày của bảng, áp dụng cho mọi máy hay chỉ máy này |
| Trợ lý Eve | Ẩn, hiện robot, chọn nút nhanh, nơi liên hệ |
| Ngưỡng cảnh báo, Kênh gửi, Bảo trì | Khi nào báo, báo tới đâu, giờ nào không báo |
| Mật khẩu SNMP, Kết nối thiết bị | Bộ mật khẩu đọc số liệu, cách hỏi lại MFA khi mở phiên |
| Sao lưu | Trạng thái backup của EveSystem, nút **Backup ngay**, lệnh khôi phục |
| Nhật ký kiểm toán | Ai làm gì, lúc nào, từ địa chỉ nào. Lọc theo hành động, tải Excel. Nhật ký không sửa, không xoá được |
| Tài khoản, bảo mật | Tên, ảnh, mật khẩu, Face ID, vân tay, mã dự phòng |

## Phím, thao tác nhanh

- Mọi màn hình dùng được bằng bàn phím: phím Tab để chuyển ô, phím Enter để bấm nút.
- **Ctrl + K** tìm nhanh, **Ctrl + B** thu nhỏ menu.
- Xoá, thu hồi, ngắt kết nối đều hỏi lại một lần. Nút **Giữ lại** được chọn sẵn nên lỡ bấm Enter không mất gì.
- Trên điện thoại, thanh dưới có **Tổng quan**, **Sự cố**, **Ghi việc**, **Hôm nay**. Các trang khác nằm trong **Thêm**.
