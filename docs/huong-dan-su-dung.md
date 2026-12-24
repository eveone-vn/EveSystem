# Hướng dẫn sử dụng EveSystem v0.1.0

Cài đặt, backup, khôi phục, xử lý lỗi xem ở [Cài đặt, vận hành](cai-dat-van-hanh.md).

## Đăng nhập

1. Mở `https://<IP hoặc tên miền của Eve>`. Lần đầu trình duyệt cảnh báo chứng chỉ, cách xử lý nằm trong [Cài đặt, vận hành](cai-dat-van-hanh.md#cảnh-báo-chứng-chỉ-trên-trình-duyệt).
2. Nhập tên đăng nhập, mật khẩu, mã 6 số từ ứng dụng xác thực trên điện thoại.
3. Lần đầu đăng nhập, màn hình hướng dẫn quét mã QR rồi hiện 8 mã dự phòng. Cất mã ở nơi an toàn, mỗi mã dùng được một lần khi không có điện thoại.

- Sai mật khẩu hoặc mã 5 lần từ cùng một máy thì khoá 15 phút.
- Tự đăng xuất sau 30 phút không thao tác, tối đa 12 giờ mỗi lần đăng nhập.
- Hết phiên khi đang gõ dở thì nội dung vẫn còn trên màn hình: bấm **Đăng nhập ở tab mới** rồi quay lại bấm lưu.
- Từ lần đăng nhập trước có từ 5 lần nhập sai hoặc có lần bị tạm khoá thì trang **Hôm nay** hiện cảnh báo kèm đường dẫn tới nhật ký.
- Đổi mật khẩu, tạo lại mã dự phòng trong **Cài đặt**. Đổi mật khẩu thì các máy khác bị đăng xuất.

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
- Thiết bị không xoá được, chỉ chuyển sang **Ngừng dùng** để giữ lịch sử.
- Không ghi mật khẩu thiết bị vào ô Ghi chú. Kho mật khẩu có từ v0.1.2.

### Kết nối thiết bị: Domain Controller (dự kiến, v0.1.3)

Chức năng này chưa có. Khi có, EveSystem kiểm tra Active Directory qua JEA bằng tài khoản riêng quyền vừa đủ, không dùng Domain Admins, hỏi mật khẩu mỗi lần. Gợi ý tạo tài khoản, phân quyền, cách thử, cách gỡ nằm trong [Tài khoản Domain Controller cho EveSystem](tai-khoan-dc.md). Trang đó là bản nháp, chưa làm trên DC thật.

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

### Loại thiết bị, số liệu đọc được

Chọn đúng **Loại thiết bị** để EveSystem biết phải hỏi gì. Chọn **Loại khác** thì chỉ có kết nối, thời gian chạy, cổng mạng.

| Loại | Số liệu | Bật ở đâu |
| --- | --- | --- |
| MikroTik | CPU, RAM, ổ đĩa, nhiệt độ, nguồn, quạt, từng cổng | Winbox: **IP**, **SNMP** |
| FortiGate | CPU, RAM, số phiên, VPN IPsec, đồng bộ HA, cảm biến, từng cổng | **System**, **SNMP**; cổng quản trị phải bật **SNMP** trong Administrative Access |
| Windows Server | CPU, RAM, ổ đĩa, card mạng, dịch vụ tự chạy đang dừng | Bộ cài agent, xem bên dưới |
| VMware ESXi | CPU, RAM, datastore, card mạng | Bật SNMP bằng `esxcli system snmp set` |
| Synology | CPU, RAM, nhiệt độ, volume, RAID, từng ổ đĩa, nguồn, quạt | **Control Panel**, **Terminal & SNMP**, thẻ **SNMP** |
| Linux | CPU, RAM, ổ đĩa, card mạng | Bộ cài agent, xem bên dưới |
| Cisco (IOS, IOS XE, NX-OS, CBS, SG) | CPU, RAM, nhiệt độ, nguồn, quạt, từng cổng kèm gói lỗi. CBS, SG không có RAM | IOS: lệnh `snmp-server`; CBS, SG: trang web, mục **SNMP** |
| Ruijie | CPU, RAM, nhiệt độ, nguồn, quạt, từng cổng | Trang web hoặc lệnh `snmp-server` |
| UniFi | Số máy đang kết nối Wi-Fi của Access Point, từng cổng | UniFi Network: **Settings**, tìm chữ **SNMP** |
| Aruba (Instant, AOS-S, AOS-CX) | CPU, RAM, số máy đang kết nối Wi-Fi, từng Access Point trong cụm, nguồn, quạt, từng cổng | Trang web, mục **SNMP** |
| Dell iDRAC 7 trở lên | Ổ cứng, SMART, RAID, pin card RAID, RAM, nguồn, quạt, nhiệt độ | **iDRAC Settings**, **Services**, **SNMP Agent** |

- Datastore VMFS của ESXi hiện bằng 8 ký tự đầu của mã, ví dụ "datastore 5c18205f", vì SNMP của ESXi không trả về tên. Xem mã trong vSphere Client, mục **Storage**, cột **Location**.
- Dell iDRAC là một thiết bị riêng, khai báo tách với hệ điều hành chạy trên máy chủ đó vì hai bên có IP khác nhau. Thời gian chạy là của máy chủ, không phải của iDRAC.
- Aruba Instant: khai báo IP của Virtual Controller. EveSystem đọc mọi Access Point trong cụm, mất một cái thì báo Cảnh báo.
- Switch UniFi chỉ có tình trạng kết nối, từng cổng. USW Flex, USW Ultra không có SNMP, chọn **Chỉ kiểm tra kết nối**.
- Aruba Instant On, camera, máy in, UPS: chọn **Loại khác**, có thời gian chạy, từng cổng nếu thiết bị có SNMP.
- Số liệu của các loại trên đã thử với thiết bị giả lập, agent Linux đã cài thử trên Ubuntu 24.04. **Chưa kiểm chứng trên thiết bị thật.** Thiết bị thật thiếu số liệu nào thì gửi tên hãng, model, firmware để bổ sung.

### Xem biểu đồ của một thiết bị

Mở trang thiết bị đang được giám sát:

- Phía trên là tình trạng hiện tại: còn kết nối hay không, CPU, RAM, thời gian chạy liên tục, ổ đĩa, phần cứng, cổng mạng.
- Bên dưới là biểu đồ. Chọn 1 giờ, 24 giờ, 7 ngày hoặc 90 ngày. Thiết bị có nhiều cổng, nhiều ổ đĩa thì chọn ngay trên biểu đồ.
- Bấm "Bảng số liệu" để xem con số của từng thời điểm.
- Chỗ đường biểu đồ bị ngắt là lúc không thu được số liệu.
- Dưới mỗi ổ đĩa, datastore, volume có **ngày dự báo đầy**, tính từ tốc độ tăng trong 28 ngày qua. Chưa đủ 7 ngày số liệu thì ghi rõ là chưa đủ. Một lần chép dữ liệu lớn hoặc dọn ổ đĩa gần như không làm lệch dự báo. Đây là ước tính để lên kế hoạch, không phải ngày chính xác.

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

Mở mục Tổng quan trên menu, điện thoại thì nằm ở thanh dưới. Có sẵn một trang gồm băng thông Internet, địa điểm, ổ đĩa gần đầy, CPU cao nhất, mục sắp hết hạn. Số liệu tự làm mới mỗi phút.

Sửa bố cục chỉ làm trên máy tính:

1. Bấm "Sửa bố cục".
2. Kéo tên biểu đồ để di chuyển, kéo góc dưới bên phải để đổi kích thước. Không kéo được thì dùng các nút trên từng biểu đồ.
3. Bấm nút có hình con mắt gạch chéo để ẩn. Biểu đồ đã ẩn nằm trong khung "Đang ẩn", hiện lại hoặc bỏ hẳn từ đó.
4. Bấm "Lưu bố cục". Chưa bấm thì bố cục cũ vẫn giữ nguyên.

"Thêm biểu đồ" cho chọn biểu đồ của từng thiết bị. "Thêm trang" tạo trang riêng, ví dụ một trang cho máy chủ. Mỗi tài khoản có bố cục riêng, tối đa 10 trang.

Trang này tự làm mới nhưng không giữ phiên đăng nhập: sau 30 phút không thao tác vẫn tự đăng xuất.

## Sự cố, cảnh báo

EveSystem xét số liệu mỗi 15 giây. Có vấn đề thì tạo một sự cố, hiện ở trang Hôm nay, trang Tổng quan, mục Sự cố trên menu.

| Mức | Khi nào |
| --- | --- |
| Khẩn cấp | Tường lửa, router, switch, máy chủ, thiết bị lưu trữ không trả lời đủ 90 giây; ổ đĩa từ 90%; ổ cứng hỏng, RAID suy giảm; cả địa điểm mất kết nối; không thu được số liệu |
| Cảnh báo | Wi-Fi, camera, máy in không trả lời đủ 5 phút; CPU, RAM trên 90% liên tục 10 phút; ổ đĩa từ 80% hoặc dự báo đầy trong 14 ngày; nguồn, quạt, HA cần kiểm tra; thiết bị khởi động lại ngoài giờ bảo trì; thiết bị còn kết nối nhưng 10 phút không đọc được số liệu |

- **Mất đường mạng của một địa điểm:** chỉ có một sự cố cho cả địa điểm, thiết bị phía sau không báo riêng. Muốn vậy phải đánh dấu "cửa ngõ" cho router hoặc tường lửa trong phần khai báo giám sát.
- **Đã nhận:** bấm khi bắt đầu xử lý để ngừng nhắc. Chưa ai nhận thì nhắc lại sau 30 phút, sau đó 2 giờ, rồi mỗi 4 giờ.
- **Tự hết:** thiết bị trả lời đều trong 1 phút thì sự cố tự đóng. Ổ đĩa phải xuống thấp hơn ngưỡng 2% mới đóng, để không báo đi báo lại quanh một con số.
- **Khởi động lại:** chỉ báo một tin, không nhắc lại, không cần bấm Đã nhận, tự đóng sau 1 giờ. Khởi động lại có kế hoạch thì đặt giờ bảo trì trước. Thiết bị chỉ có SNMP thì dịch vụ SNMP khởi động lại cũng có thể bị tính là khởi động lại. Thiết bị chạy liên tục trên 490 ngày thì lần khởi động lại đầu tiên không báo, vì bộ đếm của nhiều hãng tự quay về 0 ở ngày 497.
- **Ngoài giờ làm việc:** mức Khẩn cấp vẫn gửi ngay, mức Cảnh báo để tới tin sáng. Giờ làm việc đặt ở Cài đặt, mục Kênh gửi, mặc định 08:00 tới 17:30, thứ Hai tới thứ Bảy.
- **Tin sáng:** gửi khi bắt đầu giờ làm việc, gồm cảnh báo ngoài giờ, việc hôm nay, mục sắp hết hạn. Ngày nghỉ không gửi. Tin có tên việc, tên mục hết hạn nên không ghi mật khẩu, IP vào các tên đó.
- **Tự tạo việc:** sự cố Khẩn cấp kéo dài quá 15 phút thì có một việc trong Sổ việc. Trang của việc hiện giờ bắt đầu, giờ hết, thời gian gián đoạn.
- **Tài khoản EveSystem bị khoá:** mỗi lần khoá có một tin, tối đa 5 tin mỗi giờ.
- **Lịch sử:** lọc theo địa điểm, mức, thời gian, bấm "Xuất Excel" để tải về.

**Giờ bảo trì:** đặt ở Cài đặt, mục Bảo trì, hoặc nút "Đặt giờ bảo trì" ở trang thiết bị. Trong giờ này sự cố vẫn được ghi, không gửi tin, không tạo việc. Hết giờ mà chưa hoạt động lại thì gửi tin ngay. Xong sớm thì bấm Kết thúc. Tắt máy chủ ảo hoá thì chọn cả địa điểm vì máy ảo cũng mất kết nối theo.

Đổi ngưỡng ở **Cài đặt**, mục **Ngưỡng cảnh báo**. Một thiết bị vượt ngưỡng mà vẫn bình thường thì thêm ngưỡng riêng cho thiết bị đó, có ô ghi lý do để sau này xem lại.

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

## Second Brain (v0.1.3, đang phát triển)

Một chỗ để tra cứu mọi thứ đã ghi: thiết bị, địa điểm, việc, quy trình, kế hoạch, ngày hết hạn, trang tự viết, tài liệu tải lên.

- **Tìm**: gõ không dấu, gõ từ cùng nghĩa cũng ra, ví dụ `wifi` ra cả `Wi-Fi`. Cột **Loại trang** thu hẹp kết quả.
- **Trang tự sinh** của thiết bị, địa điểm lấy thẳng từ danh mục nên luôn đúng số liệu mới nhất. Muốn thêm kinh nghiệm riêng thì bấm **Viết ghi chú**.
- **Trang của anh**: viết bằng Markdown. Gõ `[[tên trang]]`, `[[tên thiết bị]]` để nối sang trang khác, đổi tên trang thì liên kết cũ vẫn đúng.
- Mỗi lần lưu là một bản mới. Mở **Lịch sử sửa** để xem, khôi phục. Khôi phục cũng là một bản mới nên không mất gì.
- Có sẵn 3 trang ghim: cách vẽ sơ đồ, quy ước cấu hình, quy ước IP với VLAN. Đây là bản nháp, sửa lại cho đúng cách làm thật.
- **Không lưu mật khẩu ở đây.** Trang có chỗ giống mật khẩu thì không lưu được, màn hình chỉ rõ dòng nào. Ghi chú cũ có mật khẩu thì hiện `[đã ẩn]`.
- **Tải tài liệu lên**: PDF, Word (.docx), Excel (.xlsx), .md, .txt, tối đa 20 MB. Phần chữ có mật khẩu thì ẩn đi, file gốc giữ nguyên. PDF là ảnh quét thì chỉ tìm được theo tên file, ghi chú.
- **Xoá** trang, tài liệu thì lấy lại được trong 30 ngày, ở mục **Trang, tài liệu đã xoá**.
- **Không gửi trang này cho AI**: trợ lý bỏ qua hẳn trang đó.
- **Xuất Markdown** cần mã MFA. File xuất ra còn tên máy, địa chỉ IP nên cất cẩn thận.

## Trợ lý AI (v0.1.3, đang phát triển)

AI chỉ đọc bản đã che. AI không chạy lệnh, không đăng nhập thiết bị, không thấy mật khẩu. Các trang Hỏi AI chỉ trả lời bằng chữ, muốn trợ lý tra cứu nhiều bước, tạo việc, ghi chú thì dùng [Trò chuyện](#trò-chuyện-v013-đang-phát-triển).

### Kết nối lần đầu

1. Trong ChatGPT, vào **Settings**, **Data controls**, tắt mục cho phép dùng nội dung để cải tiến model.
2. Trong EveSystem, vào **Trợ lý AI**, **Kết nối AI**, bấm **Kết nối ChatGPT**.
3. Bấm **Mở trang OpenAI**, đăng nhập rồi nhập mã ngắn đang hiện. Mã dùng được khoảng 15 phút.
4. Trang tự đổi sang **Đã kết nối**. Bấm **Thử một câu**.

> **Lưu ý:** Đây không phải cách kết nối chính thức của OpenAI nên có thể bị chặn bất cứ lúc nào. Khi đó trang báo rõ, các chức năng khác vẫn chạy. EveSystem không tự chuyển sang cách khác.

### Chọn hãng khác

Trang **Kết nối AI** có năm cách. Nhập key hoặc địa chỉ trước, sau đó chọn ở **Cách dùng AI**, chọn model, bấm **Lưu cách dùng**, bấm **Thử một câu**.

| Cách | Trả tiền | Nội dung đi đâu | Cần có |
| --- | --- | --- | --- |
| Gói ChatGPT | Theo gói đang có | OpenAI | Tài khoản ChatGPT |
| API key của OpenAI | Theo lượng dùng | OpenAI | Key lấy ở platform.openai.com |
| API key của Claude | Theo lượng dùng | Anthropic | Key lấy ở platform.claude.com. Gói Claude Pro, Max không dùng được ở đây |
| API key của DeepSeek | Theo lượng dùng, rẻ hơn | Máy chủ tại Trung Quốc | Key lấy ở platform.deepseek.com, đánh dấu xác nhận khi lưu |
| Ollama trong mạng nội bộ | Không | Không ra khỏi mạng công ty | Một máy đã [cài Ollama](cai-dat-van-hanh.md#cài-ollama) |

- Mọi cách đều gửi bản đã che, kể cả Ollama. Vì sao: anh đổi cách kết nối lúc nào cũng được mà không phải nhớ cách nào an toàn hơn.
- Xoá key hoặc địa chỉ đang dùng thì AI dừng, không tự đổi sang cách khác.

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

1. Nhập câu hỏi, bấm **Che rồi cho xem trước**. Chưa có gì được gửi đi ở bước này.
2. Đọc **Bản sẽ gửi cho AI**. Chữ tô vàng là chỗ đã che. Còn tên riêng, thông tin nhạy cảm nào thì gõ vào **Che thêm**.
3. Bấm **Gửi bản đã che**. Còn chỗ giống mật khẩu thì nút Gửi bị khoá tới khi che hoặc sửa xong.
4. Câu trả lời hiện dần, nhãn được đổi lại thành tên thật. Đóng trang thì câu trả lời vẫn được lưu.

Câu trả lời của AI có thể sai. Đối chiếu lệnh, menu với tài liệu của hãng trước khi làm.

### Hạn mức, tắt AI

- Dùng gói ChatGPT: trang **Kết nối AI** hiện phần trăm hạn mức đã dùng, giờ dùng lại được khi hết.
- Dùng API key: trần 20 USD mỗi tháng, tính chung cả ba hãng, sửa được. Tới 80% thì gửi tin qua kênh cảnh báo, tới 100% thì ngừng gọi AI. Số tiền là ước tính theo bảng giá, chưa gồm thuế.
- **Tắt AI**: câu đang hỏi dừng lại, không có gì được gửi đi. Second Brain, các trang khác vẫn dùng bình thường.
- **Ngắt kết nối**: xoá mã đăng nhập khỏi EveSystem.

## Trò chuyện (v0.1.3, đang phát triển)

Trợ lý tự tìm trong Second Brain, xem số liệu rồi trả lời kèm link trang đã đọc. Không thấy thì trợ lý nói là không có. Mở bằng mục **Trò chuyện** trong menu, hoặc nút **Hỏi trợ lý** ở đầu mọi trang. Mở từ trang nào thì hỏi được ngay về trang đó.

1. Gõ câu hỏi hoặc việc cần làm, bấm **Gửi** (hoặc Ctrl + Enter). Tên, IP, mật khẩu trong câu được che trước khi gửi.
2. Trợ lý cần đọc trang nào lần đầu thì hiện thẻ **Xem bản đã che**. Đọc lại, còn chỗ cần giấu thì **Che thêm**, xong bấm **Cho gửi bản đã che**. Trang không đổi thì lần sau không hỏi lại. Bấm **Không gửi trang này** thì trợ lý trả lời bằng phần còn lại.
3. Mở **Đã gửi gì cho AI** dưới câu trả lời để xem đúng chữ đã gửi.

### Trợ lý được làm gì

| Mức | Gồm | Trợ lý làm thế nào |
| --- | --- | --- |
| Đọc | Second Brain, số liệu, trạng thái | Tự làm |
| Việc nhỏ | Tạo ghi chú, tạo việc, nhắc hạn | Làm ngay, có nút **Hoàn tác** |
| Sửa, xoá | Sửa, xoá ghi chú, chốt việc | Hiện thẻ, anh bấm **Đồng ý** từng lần |
| Lệnh trên thiết bị | Kịch bản đã duyệt | Chỉ điền sẵn. Anh xem, duyệt ở trang **Chạy lệnh** |
| Không bao giờ | Gõ lệnh tự do, xem mật khẩu, tự duyệt, đổi quyền, tắt nhật ký | Bị từ chối, ghi vào Nhật ký kiểm toán |

- Cuộc nào trợ lý đã đọc sự cố, tài liệu tải lên, phát hiện, kết quả backup, hoặc anh đã dán đoạn dài, gửi ảnh, thì **việc nhỏ cũng phải hỏi trước**. Vì sao: những chỗ đó do người ngoài hoặc thiết bị viết ra, có thể chứa câu cài bẫy.
- **Hoàn tác** chỉ dùng được khi mục đó chưa ai sửa thêm. Chốt việc không hoàn tác được.
- Việc trợ lý làm ghi vào nhật ký là "tên của anh, qua trợ lý AI".

### Các cách dùng khác

- **Chỉ lập kế hoạch, không làm gì**: trợ lý chỉ đọc rồi viết các bước, rủi ro, cách quay lại.
- **Gửi ảnh**: chọn ảnh hoặc dán bằng Ctrl + V, kéo để **Bôi kín**, dùng **Cắt ảnh** nếu cần. EveSystem không tự che được chữ trong ảnh nên lần nào cũng phải tự xem lại, đánh dấu xác nhận. Ảnh gốc không rời máy anh, vị trí GPS bị bỏ.
- **Lưu thành ghi chú**: mở sẵn trang viết ghi chú với câu trả lời, sửa xong mới lưu.
- **Rút bài học**: hiện ở trang việc đã chốt, nhờ trợ lý viết ghi chú nguyên nhân, cách xử lý.
- Trang đánh dấu **Không gửi trang này cho AI** thì trợ lý không đọc. Khi có trang như vậy khớp câu hỏi, chỉ mình anh thấy tên trang.
- Cuộc trò chuyện tự xoá sau 12 tháng không dùng. Bấm **Ghim cuộc này** để giữ.
- Mỗi câu trợ lý dùng tối đa 8 lượt. Dùng API key thì tính tiền chung trong trần tháng. Tắt AI thì chỉ Trò chuyện, Hỏi AI dừng.

## Chạy lệnh: thư viện kịch bản (v0.1.3, đang phát triển)

Bản này soạn, duyệt, xem thử được. **Chưa gửi lệnh tới thiết bị nào.**

1. Vào **Chạy lệnh**, bấm **Soạn kịch bản**. Ghi tên, dùng khi nào.
2. **Thêm ô nhập** cho giá trị thay đổi mỗi lần chạy. Ví dụ tên ô `ip`, kiểu **IP ngoài Internet**. Trong lệnh ghi `{ip}`.
3. Mỗi bước chọn hãng, ghi lệnh mỗi dòng một lệnh, chọn khi nào là đạt. Bước có thay đổi phải có **Lệnh hoàn tác** hoặc lý do không hoàn tác được. Mục **Lệnh mẫu theo từng hãng** ở cuối trang để tham khảo.
4. Bấm **Kiểm tra lệnh** để biết mức **Chỉ đọc** hay **Có thay đổi** trước khi lưu. Bấm **Lưu, chờ duyệt**.
5. Ở trang kịch bản, điền giá trị rồi bấm **Xem lệnh sau khi điền** để thấy đúng từng chữ sẽ gửi.
6. Bấm **Xem, duyệt**, đọc lại, nhập mã MFA.

- Chỉ lưu được lệnh nằm trong danh sách cho phép. Lệnh xoá trắng thiết bị, đổi tài khoản, tắt nhật ký, ghép nhiều lệnh bằng `;` hoặc `|` đều bị từ chối, màn hình ghi rõ lý do.
- Mỗi lần sửa thành một bản mới, phải duyệt lại. Bản đã duyệt không sửa được, kể cả sửa thẳng trong cơ sở dữ liệu.
- Kịch bản không xoá được, chỉ **Ngừng dùng**, để sau này đối chiếu với nhật ký.
- Windows chỉ nhận lệnh đọc.
- Lệnh mẫu của FortiGate, Cisco, Ruijie, Aruba, Windows viết theo tài liệu của hãng, chưa chạy trên thiết bị thật.

## Bảo mật: phát hiện, bản vá (v0.1.3, đang phát triển)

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

## Báo cáo tháng

1. Vào **Báo cáo**, chọn tháng, địa điểm. Mặc định là tháng trước.
2. Ghi **Nhận xét của IT**, phần này nằm ở đầu bản PDF.
3. Bấm **Tải PDF cho quản lý** hoặc **Tải Excel chi tiết**. Mỗi lần tải đều ghi vào nhật ký kiểm toán.
4. Muốn gửi email: kiểm tra ô **Gửi tới**, **Tiêu đề**, bấm **Gửi báo cáo**, đọc lại rồi bấm **Đồng ý, gửi**. Email có PDF, Excel đính kèm, gửi rồi không thu hồi được.

- Việc thuộc tháng nào thì tính theo ngày làm, chưa làm thì theo hạn. Bấm vào con số để mở **Công việc** với đúng bộ lọc đó.
- Mục sắp hết hạn tính tới ngày lập báo cáo, không phải ngày cuối tháng.
- **Gián đoạn** là thời gian có ít nhất một tường lửa, router, switch, máy chủ, thiết bị lưu trữ mất kết nối. Nhiều thiết bị mất cùng lúc chỉ tính một lần, không tính giờ bảo trì.
- **Lần backup đạt** tính trên các kết quả NAS đã gửi. Đêm nào NAS không gửi gì thì không nằm trong tỷ lệ này, xem cột "Lần đạt cuối" của từng job.
- Bản Excel có 6 trang tính: tổng hợp, danh sách việc, thiết bị sửa nhiều, sự cố, backup, sắp hết hạn. Nội dung, kết quả của từng việc đều nằm trong bản này, cân nhắc trước khi gửi ra ngoài phòng IT.
- Email lỗi thì trang báo ngay lý do, sửa xong bấm gửi lại. EveSystem không tự gửi lại báo cáo.
- Tin sáng đầu tiên của tháng nhắc gửi báo cáo tháng trước. Đã khai người nhận thì trang Hôm nay cũng nhắc trong 10 ngày đầu tháng, gửi xong thì hết nhắc.

## Cài đặt

- **Backup**: trạng thái lần backup gần nhất, nút **Backup ngay**, lệnh khôi phục.
- **Bảo mật đăng nhập**: đổi mật khẩu, tạo lại mã dự phòng.
- **Giao diện**: chọn nền sáng, tối, cỡ chữ lớn. Lựa chọn chỉ áp dụng cho trình duyệt đang dùng.
- **Nhật ký kiểm toán**: ai làm gì, lúc nào, từ địa chỉ nào. Lọc theo hành động, tải Excel. Nhật ký không sửa, không xoá được.

## Phím, thao tác nhanh

- Mọi màn hình dùng được bằng bàn phím: phím Tab để chuyển ô, phím Enter để bấm nút.
- Trên điện thoại, thanh dưới có **Hôm nay**, **Công việc**, **Ghi việc**. Các trang khác nằm trong **Thêm**.
