# Lịch sử phiên bản

Mục đầu tiên là phiên bản mới nhất. Khi nhánh `main` có mục mới, GitHub tự gắn tag, tạo release bằng nội dung của mục đó.

## v0.1.8 - 26/12/2026

Tài khoản nhân viên, phân quyền theo vai trò, theo chi nhánh. Cảnh báo an ninh đọc từ nhật ký thiết bị. Sửa hết lỗi tìm được trong hai đợt kiểm thử với doanh nghiệp giả lập, giả lập tấn công. Xem mục "Từ v0.1.7 lên v0.1.8" trong hướng dẫn cài đặt trước khi cập nhật.

### Chức năng

- Tạo tài khoản nhân viên, gửi email kích hoạt có link dùng một lần, hết hạn sau 24 giờ. Lần đầu bắt đặt mật khẩu mới, cài MFA (F719)
- 4 vai trò có sẵn: Admin, IT Helpdesk, IT Support, Thực tập sinh. Mỗi chức năng 5 mức quyền, sửa được, thêm vai trò được
- Quyền riêng cho một người, cho một chi nhánh, đặt được ngày tự thu về, chép quyền từ người khác, xem thử menu
- 6 việc rủi ro đặt riêng: Không được, Phải xin duyệt, Tự làm. Duyệt một lần chỉ dùng cho đúng việc đó trong 30 phút
- Cảnh báo có người đăng nhập thiết bị từ máy lạ, dò mật khẩu thiết bị, nguồn lạ gửi nhật ký, nhật ký tăng vọt, cổng gần đầy băng thông, cổng nhiều gói lỗi. Tắt riêng từng loại được
- Ô Mức quan trọng cho từng thiết bị, máy ảo chạy phần mềm chính được báo Khẩn cấp như máy chủ (QA-60)
- Nhận ra Proxmox Backup Server, có vòng đời riêng (QA-62)

### Bảo mật

- Mỗi container có tài khoản cơ sở dữ liệu, khoá mã hoá riêng, chỉ mở được đúng loại dữ liệu của mình (SEC-25)
- Cơ sở dữ liệu tự chặn dữ liệu của chi nhánh không được giao (Row Level Security)
- Phiên đăng nhập gắn với địa chỉ, trình duyệt. Bị chép sang máy khác thì phải nhập lại mã (SEC-19)
- Đếm gộp lần đăng nhập sai từ nhiều địa chỉ (SEC-22)
- Quyền xoá, thu hồi tách khỏi quyền sửa (SEC-21)
- Kho nhật ký chỉ nhận từ các mạng đã khai, giới hạn số dòng mỗi nguồn (SEC-20, SEC-27)
- Câu hỏi AI trước đây cả nhóm cùng thấy, nay chỉ người hỏi, Super Admin thấy. Trần tiền AI vẫn tính chung cả công ty (SEC-35)
- Mọi container có giới hạn RAM, số tiến trình

### Sửa lỗi

- Hai người cùng sửa một việc thì người lưu sau được báo phần người trước vừa đổi, không ghi đè (QA-64)
- Chọn được người làm khi giao việc, lập kế hoạch (QA-61)
- Tài khoản không có quyền thì không thấy nút AI (QA-63)
- Gõ không dấu "mat mang" không còn bị che nhầm là mật khẩu (QA-65)
- Tên địa điểm, tên người gõ không dấu cũng được che trước khi gửi AI (QA-57)
- Thiết bị nay nhận ra là sản phẩm khác thì mục hết hỗ trợ của sản phẩm cũ không còn nằm ở Cần xử lý (QA-58)
- Ô Internet hiện độ trễ ra Internet, không phải tới gateway (QA-53). Vòng CPU của thiết bị mất kết nối không còn tô kín (QA-52)
- Hai tường lửa chạy HA cùng báo một đường VPN thì chỉ còn một cảnh báo (QA-54)

## v0.1.7 - 25/12/2026

Màn hình giám sát chạy liền 24/24, Internet, lưu lượng lạ, robot trợ giúp, kết nối Model AI mới, đánh giá hệ thống. Xem mục "Từ v0.1.6 lên v0.1.7" trong hướng dẫn cài đặt trước khi cập nhật.

### Chức năng

- Màn hình giám sát: hai màn hình độc lập, khung cố định không thanh cuộn, kéo thẻ để sắp xếp. Tài khoản riêng chỉ mở được trang này, bật tắt MFA được
- Màn hình tự báo khi mất liên lạc, dịch hình chống lưu ảnh, giảm sáng ban đêm, hiện tên người đang trực
- Bấm cảnh báo mở đúng chỗ lỗi, có dải hướng dẫn, nút sửa nhanh. Thêm cảnh báo VPN bị ngắt
- Trang Internet: mất gói, độ trễ, dao động, speed test hai lượt mỗi ngày
- Lưu lượng lạ so với mức thường cùng giờ, tìm máy gây ra
- Chu kỳ đọc riêng cho từng thiết bị, Trợ lý AI đề xuất được, có Hoàn tác
- Robot Trợ lý Eve: hộp thoại hỏi nhanh, mở cảnh báo, báo cáo, chức năng thường dùng
- Trang Kết nối Model AI với 13 thẻ, có Claude Code chạy trong container riêng
- Trò chuyện ba cột, chọn model, thư mục, lịch sử lưu trong Second Brain riêng từng tài khoản
- Menu tài khoản ở góc trên bên phải, trang Cài đặt gọn, trang Giới thiệu
- Giám sát UPS, dải DHCP, Active Directory: số liệu ở trang thiết bị, cảnh báo, khối trên màn hình giám sát
- Tóm tắt sự cố điền sẵn nội dung, có nút nhờ AI viết, tải file Word
- Mẫu báo cáo Word, Excel của công ty cho tóm tắt sự cố, báo cáo tháng
- Báo cáo tháng gom các bản tóm tắt sự cố
- Đánh giá hệ thống theo 31 tiêu chí, mỗi tiêu chí có bằng chứng, căn cứ. Phần thiếu dữ liệu ghi Chưa rõ
- Đề xuất thiết bị nên thêm, nên thay theo ba phương án, sơ đồ đề xuất so với hiện tại, lộ trình 30 ngày, 3 tháng, 12 tháng tạo việc bằng một nút
- Tải đề xuất mua sắm Word, Excel, PDF. Tự chấm lại hằng tháng, có đường điểm theo thời gian

### Bảo mật

- Nội dung trò chuyện được mã hoá trước khi ghi. Cuộc đã xoá nằm trong thùng rác 90 ngày, Super Admin xem, khôi phục được, mỗi lần xem đều ghi nhật ký
- Nhật ký giả mạo có địa chỉ sai không còn làm hỏng trang sự cố (SEC-28)
- Xem tên cuộc, ảnh trong thùng rác đều để lại dấu vết (SEC-29)
- Thời gian từ chối đăng nhập màn hình giám sát không còn làm lộ tên tài khoản (SEC-30)

## v0.1.6 - 25/12/2026

Thiết kế lại toàn bộ giao diện, thêm các tiện ích cho người trực. Không cần khai báo lại gì sau khi cập nhật, địa chỉ các trang cũ vẫn dùng được.

### Giao diện

- 6 bảng màu lấy theo màu của hạ tầng thật, mỗi bảng có nền sáng, nền tối, tự đổi theo giờ Việt Nam. Lưu theo tài khoản hoặc riêng từng máy
- Menu chia 6 nhóm theo việc, thu nhỏ được. Mỗi loại thiết bị, mỗi chức năng có icon riêng
- Trang Tổng quan mới là trang mở đầu: 7 ô tóm tắt, việc cần xử lý, đường kết nối, tải, dung lượng, backup 7 ngày. Có 6 bố cục mẫu
- Số liệu cũ quá 3 phút chuyển vàng, quá 10 phút chuyển đỏ, không còn hiện màu xanh
- Danh sách thiết bị có CPU, RAM, đường biểu đồ 24 giờ. Sơ đồ, tủ rack, biểu đồ vẽ lại
- Ô số liệu tóm tắt ở đầu các trang IP, Bảo mật, Backup, Kho, Ngày hết hạn, Active Directory
- Email có bản định dạng, PDF báo cáo kiểu mới. Trang trống có hướng dẫn việc cần làm

### Chức năng

- Bảng cảnh báo: đang thấy gì, ảnh hưởng tới đâu, cấu hình nào vừa đổi, ba bước nên làm
- Hộp cảnh báo tự hiện ở mọi trang, tự đóng khi có người nhận. Âm báo cho mức Khẩn cấp, bật riêng từng máy
- Bấm cảnh báo thì mở đúng trang, đúng dòng đang lỗi
- Ctrl + K tìm thiết bị, IP, việc, mở trang, mở thao tác
- Bàn giao ca: tự gom việc trong ca, người nhận xác nhận
- Trang Cổng switch: mặt trước, cổng nào đang nối, có lỗi
- Biểu đồ số dòng nhật ký theo thời gian
- Hỏi lại một lần trước khi xoá, thu hồi, ngắt kết nối

### Sửa lỗi

- Tài khoản thường không còn thấy nút, đường dẫn bấm vào chỉ báo thiếu quyền (QA-48)

## v0.1.5 - 25/12/2026

Nghiệm thu tổng thể: tối ưu, kiểm thử lại toàn bộ chức năng, kiểm thử bảo mật theo OWASP Top 10. Không thêm chức năng mới.

### Tối ưu

- Đo 145 trang với 400 thiết bị, hơn 4.000 việc, 61.000 dòng nhật ký: tổng thời gian dựng trang giảm 20%, trang chậm nhất còn 132 ms
- Trang in tem QR nhanh hơn 16 lần, trang Backup từ 163 truy vấn còn 15, trang lịch chạy lệnh từ 159 còn 11, hai trang sơ đồ giảm hơn một nửa
- Bỏ mã không còn dùng

### Bảo mật

- Xác nhận khoá máy chủ Synology, ngắt nơi chép backup ra ngoài phải nhập mã MFA hoặc dùng Face ID, vân tay
- Tài khoản không phải Super Admin không mở được phần cài đặt backup, kênh gửi tin, ngưỡng cảnh báo, không tải được nhật ký kiểm toán, chỉ xem được dòng nhật ký của chính mình
- Chữ ký hồ sơ thử lệnh bị hỏng không còn làm bộ chạy lệnh lặp lỗi
- Nâng psycopg lên 3.3.11

### Sửa lỗi

- Hướng dẫn trong phiên SSH tới switch Cisco, Aruba, Ruijie nhắc lưu cấu hình (`write memory`) sau khi huỷ hẹn giờ khởi động lại
- Trang lịch sử quét trên điện thoại không còn tràn ngang
- Bài kiểm thử gửi tin không còn phụ thuộc giờ chạy

## v0.1.4 - 25/12/2026

Backup thiết bị tự động trước mọi thay đổi, nhật ký thay đổi, hoàn tác, bản cứu hộ, sửa lỗi tồn từ các bản trước.

### Chức năng

- Backup thiết bị trước, sau mỗi phiên SSH, Remote Desktop, trang quản trị, kịch bản lệnh. Chưa backup được thì không cho vào, trừ khi mở khẩn cấp có lý do
- Nghe nhật ký thiết bị: có người vào thẳng bằng Winbox, Web GUI, SSH thì backup ngay, sửa xong thì backup lại. Mỗi đêm đọc lại mọi thiết bị
- Trang Backup thiết bị: tình trạng từng thiết bị, ghim, tải bằng MFA, file khôi phục nguyên thiết bị của MikroTik, FortiGate
- Nhật ký thay đổi: ai sửa, sửa bằng gì, từ đâu, sửa dòng nào, vì sao. Sửa thẳng trên thiết bị thì nhắn hỏi lý do
- MikroTik: hoàn tác lần sửa mới nhất, khôi phục nguyên thiết bị, Safe Mode tự bật trong phiên SSH. Hãng khác có hướng dẫn từng bước
- Bản cứu hộ: file 7z có mật khẩu, mở được khi EveSystem hỏng, tự chép sang Synology, Google Drive cùng backup hằng ngày
- Mở trang quản trị (Web GUI) của thiết bị ngay trong EveSystem, trình duyệt chạy trong vùng riêng, chỉ tới đúng thiết bị đó

### Sửa lỗi

- Khai báo giám sát, bộ mật khẩu SNMP, đổi IP của thiết bị đang có mật khẩu chỉ dành cho Super Admin
- Lần cài đầu tiên Prometheus không còn báo chưa đọc được chứng chỉ (QA-27)
- Bản giữ trước khi khôi phục, trước khi cập nhật được giữ 90 ngày
- Cài bằng tài khoản `root` vẫn chạy đủ container (QA-36)
- Khai nơi chép ra ngoài, tải bản cứu hộ phải xác minh bằng MFA. Chỉ Super Admin chuyển thiết bị sang Ngừng dùng

### Kiểm thử

- QA, Security tìm được 5 lỗi mới, 3 lỗi mức Medium, 2 lỗi mức Low, đã sửa, kiểm tra lại đạt. Kiểm thử độc lập hai vòng tìm được 8 lỗi, 1 lỗi mức Medium, 7 lỗi mức Low, đã sửa, kiểm tra lại đạt. Thử nâng cấp từ v0.1.3 rồi quay về, dữ liệu còn nguyên
- Đã thử trên MikroTik ảo RouterOS 7.24.8, hệ thống giả lập. Chưa kiểm chứng với FortiGate, Cisco, Aruba, Ruijie, Synology, Google Drive thật

### Cập nhật từ v0.1.3

- Chạy `scripts/khoa-kho.sh tao` trước khi dựng, xem mục "Từ v0.1.3 lên v0.1.4" trong docs/cai-dat-van-hanh.md
- Khai tài khoản Backup cho thiết bị mạng ngay sau khi cập nhật. Chưa khai thì mở phiên phải qua Mở khẩn cấp

## v0.1.3 - 24/12/2026

Chạy lệnh theo kịch bản, trợ lý AI, kiểm tra bảo mật, Second Brain.

### Chức năng

- Thư viện kịch bản lệnh: soạn, duyệt bằng MFA hoặc Face ID, mười kịch bản có sẵn, chặn lệnh nguy hiểm
- Chạy lệnh trên thiết bị: cấp quyền có thời hạn, xem đúng lệnh rồi mới duyệt, sao lưu trước, đọc lại sau, hoàn tác, dừng khẩn cấp, chạy theo lịch với kịch bản chỉ đọc, lịch sử không sửa được
- Trợ lý AI: ChatGPT, API key của OpenAI, Claude, DeepSeek, Ollama trong mạng nội bộ. Xem bản đã che trước khi gửi, có trần tiền, nút tắt
- Trò chuyện: hỏi trên dữ liệu của EveSystem, nhờ làm việc nhỏ có Hoàn tác, tự chạy lệnh chỉ xem khi phiên cấp quyền đang mở
- Second Brain: tự gom thiết bị, sơ đồ, IP, VLAN, cấu hình, công việc, tài liệu tải lên, xuất Markdown
- Kiểm tra bảo mật mạng nội bộ: phạm vi có văn bản đồng ý, quét thường bằng nmap, quét sâu bằng Greenbone, 108 quy tắc cấu hình, bản vá, Active Directory
- Nhật ký tập trung nhận syslog, tìm trong 1 triệu dòng dưới 1 giây

### Kiểm thử

- QA, Security (OWASP Top 10): 1 lỗi Medium, 1 lỗi Low, đã sửa hết, không có lỗi Critical, High
- Đã thử trên hệ thống giả lập, MikroTik ảo, Linux ảo. Chưa kiểm chứng với FortiGate, Cisco, Aruba, Ruijie, Windows Server, ESXi, hãng AI thật

### Cập nhật từ v0.1.2

- Chạy `scripts/khoa-kho.sh tao` trước khi dựng, xem mục "Từ v0.1.2 lên v0.1.3" trong docs/cai-dat-van-hanh.md
- Cổng 514 mở thêm để nhận nhật ký thiết bị, kiểm tra trước trên VM không có chương trình khác đang giữ

## v0.1.2 - 24/12/2026

Sơ đồ, kết nối nhanh, kho mật khẩu.

### Chức năng

- 5 loại sơ đồ mạng, gồm tủ rack, đường nối khai tay hoặc LLDP gợi ý, tải PNG, PDF
- Quản lý dải IP, VLAN, IP trống, so IP đã khai với bảng ARP
- Vật tư, phiếu nhập xuất, kiểm kê, biên bản bàn giao PDF, tem QR
- Mở SSH, Remote Desktop ngay trong trình duyệt, tự ngắt, bản ghi phiên SSH được mã hoá, ghi chú vào Sổ việc
- Kho mật khẩu OpenBao, mật khẩu thiết bị không xuống trình duyệt khi kết nối
- Sao lưu cấu hình mỗi đêm, trước và sau thay đổi, so sánh có che bí mật, phiếu thay đổi 5 bước
- Face ID, vân tay, Windows Hello thay mã 6 số
- Menu mới, ảnh đại diện, mã phiên bản ở góc dưới

### Kiểm thử

- QA, Security (OWASP Top 10): 4 lỗi mức Low, đã sửa hết, không có lỗi Critical, High, Medium
- Còn SEC-10, QA-27 (Low) của v0.1.1
- Đã thử trên hệ thống giả lập. Chưa kiểm chứng với Windows Server, FortiGate, Cisco, Aruba, Ruijie, UniFi, điện thoại thật

### Cập nhật từ v0.1.1

- Có thêm kho mật khẩu: chạy `scripts/khoa-kho.sh tao` trước khi dựng, cất bản sao khoá ở ngoài VM. Mất khoá này thì không mở lại được kho
- Backup trước, làm theo mục "Cập nhật phiên bản" trong docs/cai-dat-van-hanh.md

## v0.1.1 - 24/12/2026

Giám sát, cảnh báo.

### Chức năng

- Thu số liệu bằng Prometheus, chỉ đọc: MikroTik, FortiGate, Cisco, Ruijie, UniFi, Aruba, Dell iDRAC, ESXi, Synology, Windows Server, Linux
- Biểu đồ trên trang thiết bị, trang Tổng quan kéo thả được, dự báo ngày đầy ổ đĩa
- Phát hiện sự cố, gộp tin, nhắc lại, giờ bảo trì, tin sáng, tự tạo việc khi sự cố kéo dài
- Gửi cảnh báo qua Zalo Bot hoặc Telegram, kèm email, báo khi chính EveSystem ngừng chạy
- Theo dõi kết quả backup của Active Backup for Business, tự đọc hạn chứng chỉ SSL
- Gửi báo cáo tháng qua email, tìm kiếm không dấu, đồng hồ giờ Việt Nam

### Kiểm thử

- QA, Security (OWASP Top 10): đã xử lý 9/12 mục, không còn lỗi Critical, High, Medium
- Còn SEC-10, QA-27, QA-28 (Low)
- Đã thử trên hệ thống giả lập. Chưa kiểm chứng với thiết bị thật, Zalo, Gmail, Healthchecks.io, webhook của Synology

### Cập nhật từ v0.1.0

- Thêm 5 container, cả hệ thống dùng khoảng 1,4 GB RAM trên VM chạy thử. Backup trước, làm theo mục "Cập nhật phiên bản" trong docs/cai-dat-van-hanh.md

## v0.1.0 - 23/12/2026

Phiên bản đầu tiên của EveSystem.

### Chức năng

- Đăng nhập MFA, nhật ký kiểm toán
- Địa điểm, danh mục thiết bị, nhắc ngày hết hạn, nhập xuất Excel
- Kế hoạch định kỳ, sổ việc, ảnh đính kèm, tra cứu
- SOP, checklist, quy trình nhân viên vào, nghỉ việc
- Báo cáo tháng PDF, Excel
- Backup, khôi phục dữ liệu

### Kiểm thử

- QA, Security (OWASP Top 10): đã xử lý 25/26 mục, không còn lỗi Critical, High, Medium
- Còn SEC-03 (Low): khoá bảo vệ nhánh, chờ nâng gói GitHub
