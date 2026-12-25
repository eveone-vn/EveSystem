# Quyết định đã chốt

Chỉ ghi điều anh Trung đã xác nhận. Đề xuất của Claude nằm trong bản kế hoạch, chưa phải quyết định.

| Ngày | Nội dung | Lý do |
| --- | --- | --- |
| 23/12/2026 | Lập kế hoạch để anh Trung duyệt trước, sau đó mới chuyển cho Dev, QA, Security | Anh Trung yêu cầu trong thread lập kế hoạch |
| 23/12/2026 | Thiết kế giao diện bằng UI/UX Pro Max, dễ dùng, dễ thao tác | Anh Trung yêu cầu trong thread lập kế hoạch |
| 23/12/2026 | Yêu cầu v0.1.0 gồm 13 chức năng F01 tới F13 theo tài liệu [Yêu cầu EveSystem v0.1.0](https://claude.ai/artifact/8zm8EJ8zZi71Sa4cADQHEs) | Anh Trung đồng ý trong thread lập kế hoạch |
| 23/12/2026 | Chia 4 giai đoạn: v0.1.0 kế hoạch, nhật ký, báo cáo. v0.1.1 giám sát, cảnh báo. v0.1.2 sơ đồ, kết nối nhanh, ticket SLA. v0.1.3 thao tác lệnh, AI, kiểm tra bảo mật | Anh Trung muốn mỗi giai đoạn làm khoảng 2 nhóm tính năng, đã đồng ý cách chia |
| 23/12/2026 | EveSystem tự vẽ dashboard từ số liệu Prometheus, Grafana là tuỳ chọn | Anh Trung muốn đổi vị trí, kích thước biểu đồ ngay trong Eve |
| 23/12/2026 | AI không nhìn thấy mật khẩu, quyền cấp theo từng phiên | Anh Trung đồng ý trong thread lập kế hoạch |
| 23/12/2026 | Bản nội bộ cho một mình anh Trung, chạy trên VM ở máy cá nhân, có Internet | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Một công ty, nhiều địa điểm nối VPN, từ 20 tới 100 thiết bị, nhập từng thiết bị hoặc từ Excel | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Lõi tự viết, tích hợp công cụ có sẵn | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Chỉ truy cập qua LAN hoặc VPN, tài khoản riêng kèm MFA | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Ảnh được thu nhỏ, xoá GPS trên trình duyệt, lưu nội bộ 12 tháng | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Báo cáo tháng cho quản lý bằng PDF kèm Excel | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Cảnh báo qua Zalo Bot kèm email, hoặc Telegram kèm email | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Mật khẩu thiết bị lưu trong OpenBao, từ v0.1.2 | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Chạy lệnh có 2 chế độ: theo đề xuất, tự động theo kịch bản đã phê duyệt | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Dùng AI đám mây, che thông tin nhạy cảm trước khi gửi | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Kiểm tra bảo mật chỉ quét lỗ hổng, kiểm tra cấu hình, không khai thác | Anh Trung chọn trên trang câu hỏi |
| 23/12/2026 | Đã chốt máy chạy thử, thông tin máy lưu riêng ngoài repo | Anh Trung cung cấp trong thread lập kế hoạch |
| 23/12/2026 | Màn hình v0.1.0 theo [bản mẫu 16 màn hình](https://claude.ai/artifact/VPa4A7ghQfWySJkESXWEbv) | Anh Trung duyệt trên thẻ quyết định |
| 23/12/2026 | Công nghệ: Django 5.2 LTS, HTMX, PostgreSQL 18, Docker Compose theo [Kế hoạch kỹ thuật v0.1.0](https://claude.ai/artifact/PcmKaCHGWYQPtQAMvsBAhP) | Anh Trung duyệt trên thẻ quyết định. Ít thành phần phải cập nhật, còn vá bảo mật tới 30/04/2028 |
| 23/12/2026 | Backup lưu ở nơi khác với máy chạy EveSystem | Anh Trung duyệt trên thẻ quyết định |
| 23/12/2026 | GitHub có nhánh main, `v0.1`, nhánh riêng cho từng chức năng | Anh Trung duyệt trên thẻ quyết định |
| 23/12/2026 | Tạm chấp nhận CVE-2026-137940 của Pillow 13.0.0 cho tới khi có bản 13.1.0 | Nằm trong kế hoạch kỹ thuật anh Trung đã duyệt. EveSystem không dùng ImageMath, chỉ mở ảnh JPEG |
| 23/12/2026 | Sửa 25 trên 26 mục trong [báo cáo kiểm thử](https://claude.ai/artifact/4Wh7TGPDExFuivb3Td6WXp) ngay ở v0.1.0. Mục SEC-03 (khoá nhánh GitHub) cần gói GitHub trả phí nên chưa làm | Anh Trung duyệt trên thẻ quyết định |
| 23/12/2026 | Phát hiện lỗi thì Claude chủ động sửa, không cần hỏi lại | Anh Trung yêu cầu trong thread lập kế hoạch |
| 23/12/2026 | Nghiệm thu v0.1.0, gộp vào `main`, gắn tag `v0.1.0` | Anh Trung dùng thử trên VM đạt, yêu cầu gộp |
| 23/12/2026 | Đánh số phiên bản liên tiếp: v0.1.0, v0.1.1, v0.1.2, v0.1.3, v0.1.4. Tên cũ v0.1, v0.2, v0.3, v0.4, v1.0 không dùng nữa, tài liệu cũ còn ghi tên cũ thì hiểu theo thứ tự này. Nhánh phát triển đặt là `dev/<phiên bản>` để không trùng tên tag | Anh Trung yêu cầu: "Phiên bản đầu sẽ là v0.1.0. Các phiên bản sau sẽ là v0.1.1 và +1 cho các bản tiếp theo" |
| 23/12/2026 | Đưa vào v0.1.1: tìm kiếm không dấu, cảnh báo qua Zalo hoặc Telegram khi đăng nhập sai nhiều lần, báo khi chính EveSystem ngừng chạy | Anh Trung đồng ý trong thread lập kế hoạch, chuyển sang luồng phát triển v0.1.1 xử lý |
| 23/12/2026 | Chốt [yêu cầu v0.1.1](https://claude.ai/artifact/GrA9mssbDPsU1ALpo7NKDw): 19 chức năng F14 tới F32, kèm bảng ngưỡng cảnh báo mặc định | Anh Trung nhắn “chốt” trong luồng v0.1.1 |
| 23/12/2026 | v0.1.1 theo dõi 11 loại thiết bị. Loại không có thiết bị thật thì thử bằng dữ liệu giả lập, ghi rõ chưa kiểm chứng trên thiết bị thật | Anh Trung chọn trên trang câu hỏi, xác nhận khi chốt yêu cầu |
| 23/12/2026 | Super Admin xem lại được mật khẩu SNMP sau khi nhập lại mật khẩu kèm mã MFA, hiện 30 giây, mỗi lần xem đều ghi nhật ký kiểm toán. Chỉ áp dụng cho mật khẩu SNMP | Anh Trung yêu cầu trên trang câu hỏi, xác nhận cách làm khi chốt yêu cầu |
| 23/12/2026 | Gửi email bằng Gmail cá nhân tạm thời, Microsoft 365, mail server bổ sung ở bản sau | Anh Trung yêu cầu trên trang câu hỏi |
| 23/12/2026 | Giờ làm việc mặc định 08:00 tới 17:30, thứ Hai tới thứ Bảy, sửa được trong phần cài đặt | Anh Trung xác nhận khi chốt yêu cầu |
| 23/12/2026 | v0.1.1 chỉ theo dõi Active Backup for Business, Veeam chuyển vào backlog | Anh Trung xác nhận khi chốt yêu cầu |
| 23/12/2026 | Toàn hệ thống dùng múi giờ Việt Nam: VM, EveSystem, tài liệu cài đặt. Trang quản trị có đồng hồ giờ Việt Nam | Anh Trung yêu cầu trong luồng v0.1.1 |
| 23/12/2026 | GitHub tự gắn tag, tạo release khi gộp phiên bản mới vào `main`, số phiên bản lấy từ CHANGELOG.md | Anh Trung yêu cầu trong thread lập kế hoạch |
| 24/12/2026 | v0.1.3: EveSystem đăng nhập ChatGPT giống EveBrain, bằng mã ứng dụng của Codex. Phần này tách riêng, có chỗ nhập API key để dự phòng | Anh Trung chọn trên thẻ quyết định, muốn dùng gói đang có. Đã biết đây không phải cách chính thức, OpenAI có thể chặn bất cứ lúc nào |
| 24/12/2026 | v0.1.3: mục Kết nối thiết bị có gợi ý [tài khoản DC quyền vừa đủ](docs/tai-khoan-dc.md), không dùng Domain Admins | Anh Trung yêu cầu ghi lại khuyến nghị vào ứng dụng, tài liệu hướng dẫn |
| 24/12/2026 | Chốt [yêu cầu v0.1.3](https://claude.ai/artifact/XBGUf19i2kaavWKhUXYXSS) gồm 25 chức năng, F401 tới F425. Anh sẽ thêm 2 tính năng nữa vào v0.1.3, chưa nêu nội dung | Anh Trung nhắn "Ok, Chốt". Chưa viết code nên thêm lúc này chỉ phải sửa yêu cầu, kế hoạch, màn hình |
| 24/12/2026 | v0.1.3 thêm Second Brain (F426), Trò chuyện (F427, thay F422), tổng 26 chức năng. Viết mới trong EveSystem, chỉ tham khảo mã nguồn EveBrain, không kết nối hai hệ thống | Anh Trung chọn trên [trang 7 câu hỏi](https://claude.ai/artifact/5voK2UHKeViiQzi1ihJ2Cg), ghi rõ đây là hai dự án độc lập |
| 24/12/2026 | Trợ lý làm ngay việc nhỏ có Hoàn tác, tự chạy lệnh chỉ xem khi phiên cấp quyền đang mở. Lệnh thay đổi luôn chờ anh duyệt | Anh Trung chọn. Thay nguyên tắc cũ "AI không tự chạy lệnh" |
| 24/12/2026 | Dữ liệu gốc xoá định kỳ thì trang trong Second Brain mất theo. Trò chuyện xoá sau 12 tháng, trừ cuộc đã ghim | Anh Trung chọn |
| 24/12/2026 | Làm trước các phần v0.1.3 không cần v0.1.2, để trên nhánh riêng, chưa gộp | Anh Trung nhắn "Công việc còn lại tự chủ động làm, sang mai anh kiểm tra sau". Kế hoạch v0.1.3 vẫn chờ anh duyệt, anh đổi ý thì chỉ sửa trên nhánh này |
| 24/12/2026 | v0.1.3 thêm thư viện pypdf 7.4.2, markdown-it-py 4.4.0, nh3 0.3.8 | Đọc PDF, đổi Markdown thành HTML, lọc thẻ nguy hiểm. Giấy phép BSD, MIT, còn được bảo trì, không có lỗ hổng đã công bố ngày 24/12/2026. Word đọc bằng thư viện có sẵn của Python, Excel dùng lại python-calamine |
| 24/12/2026 | Tài liệu tải lên được đọc ở tiến trình riêng, giới hạn 512 MB bộ nhớ, 20 giây CPU, không nhận biến môi trường chứa mật khẩu | File lạ có thể cố ý làm treo máy, hỏng thì chỉ hỏng lần đọc đó |
| 24/12/2026 | Duyệt [kế hoạch kỹ thuật v0.1.3](https://claude.ai/artifact/KRwDTteGqZaYffTKJuz2eh) cả 7 điểm, [17 màn hình](https://claude.ai/artifact/Co7nsrmEnmjN2BrRwkTvgq), xác nhận F426, F427. Bốn phần đầu làm trước, không chờ v0.1.2 | Anh Trung nhắn "ok rồi, duyệt". Chấp nhận rủi ro R03 khi chạy thử, lúc phát hành chỉ MikroTik, Linux được mở phần thay đổi |
| 24/12/2026 | Lệnh trong kịch bản xét theo danh sách cho phép của từng hãng, lệnh lạ bị từ chối, không đoán mức | Danh sách cấm luôn sót kiểu viết mới, danh sách cho phép thì sót cũng chỉ là không chạy được |
| 24/12/2026 | Bản kịch bản đã duyệt bị khoá trong PostgreSQL bằng trigger, kèm mã băm | Lỗi trong ứng dụng cũng không đổi được nội dung anh đã duyệt |
| 24/12/2026 | Theo dõi bản vá dùng endoflife.date, KEV của CISA, `gui-tin` tải về, so sánh trong VM | Khác kế hoạch đã duyệt: kế hoạch ghi một proxy riêng, viết trước khi v0.1.1 có `gui-tin`. Dùng lại `gui-tin` thì bớt một container, nhưng nó không bị giới hạn tên miền. Miễn phí, không cần tài khoản, không lộ công ty dùng thiết bị gì. KEV không ghi phiên bản nên chỉ báo "cần đối chiếu", không kết luận thiết bị dính lỗi |
| 24/12/2026 | Dải được quét chỉ nhận IP nội bộ, lớn nhất /20, bỏ địa chỉ mạng, broadcast. Thêm dải, bỏ loại trừ phải nhập mã MFA | Gõ nhầm không quét ra ngoài công ty, người dùng nhờ phiên đang mở không tự nới phạm vi được |
| 24/12/2026 | Quét thường dùng nmap 7.95 của Debian, đặt trong container `bo-quet` riêng, gọi như một chương trình bên ngoài | nmap còn được bảo trì, có sẵn phép kiểm tra an toàn. Giấy phép NPSL: image dựng tại máy anh, dự án không phát hành lại nmap |
| 24/12/2026 | Chỉ dùng 18 script nmap thuộc nhóm safe hoặc version, tối đa 100 gói mỗi giây, quét bằng kết nối TCP thường | Không khai thác, không dò mật khẩu, thiết bị yếu không treo. Đổi lại máy chặn hết các cổng thường dùng thì không thấy |
| 24/12/2026 | Phép thử TLS 1.0, TLS 1.1 tự viết, không dùng `ssl-enum-ciphers` | Script đó thuộc nhóm intrusive, mở hàng chục kết nối. Bản tự viết mở hai kết nối |
| 24/12/2026 | `bo-quet` tự đặt tường lửa `nft` chỉ cho ra IP nội bộ, sau đó bỏ hết quyền. Không giữ bí mật, không tới được cơ sở dữ liệu | Bộ quét có lỗi hoặc bị chiếm cũng không quét được ra Internet |
| 24/12/2026 | `canh-bao` điều khiển bộ quét, hỏi lại phạm vi trước mỗi lượt và mỗi 15 giây trong lúc quét | Rút đồng ý, thêm IP loại trừ có tác dụng ngay. Bộ quét 3 phút không được hỏi thì tự dừng |
| 24/12/2026 | Không so phiên bản dịch vụ với danh sách CVE trong quét thường | Linux vá lỗi mà không đổi số phiên bản, so sẽ báo nhầm hàng loạt. Quét sâu bằng Greenbone lo phần này |
| 24/12/2026 | Tự quét chạy ở lần mở khung giờ đầu tiên của tuần, của tháng. Quá 8 ngày chưa xong thì dừng. Kết quả giữ 12 tháng | Đúng lịch anh chọn: tối thứ Bảy hằng tháng. Giữ 12 tháng là Claude tự đặt, đổi được |
| 24/12/2026 | Quét sâu chỉ chạy phép kiểm tra Greenbone xếp loại chuẩn bị, thu thập thông tin, tổng hợp. Bỏ thêm sáu nhóm dò mật khẩu, tài khoản mặc định, gây hỏng dịch vụ, chiếm quyền, Nmap NSE | Bộ Full and fast gốc có khoảng 3.200 phép thử tấn công, trái với yêu cầu không khai thác. Đổi lại lỗi chỉ dò được bằng cách thử tấn công thì không báo |
| 24/12/2026 | Bỏ nhóm Local Security Checks của Greenbone, không giao tài khoản đăng nhập máy cho nó | Nhóm này phải đăng nhập mới chạy. Giữ mật khẩu thiết bị ở một chỗ |
| 24/12/2026 | Tự viết phần gọi GMP bằng thư viện chuẩn Python, không dùng python-gvm như kế hoạch | Chỉ cần khoảng mười lệnh. Bớt lxml, paramiko, giấy phép GPL-3.0 trong container quét |
| 24/12/2026 | Nối tới Greenbone qua container `cong-gmp` (socat, TLS 1.3), ghim vân tay chứng chỉ, chỉ nhận IP của EveSystem | Greenbone ghi chế độ TLS có sẵn của gvmd không được thử, không được phát triển tiếp. Vân tay sai thì ngắt trước khi gửi mật khẩu |
| 24/12/2026 | Bộ kiểm tra dựng mới mỗi lượt, xong thì xoá cả bộ kiểm tra, danh sách máy, kết quả trên Greenbone | Không ai sửa được bộ kiểm tra giữa hai lượt, dữ liệu điểm yếu chỉ nằm ở EveSystem |
| 24/12/2026 | Quy tắc kiểm tra cấu hình viết bằng Python, mỗi quy tắc có mức, vì sao, cách sửa, link tài liệu của hãng, mẫu đạt, mẫu không đạt. Thiếu căn cứ thì ghi Chưa rõ, không ghi Đạt | Báo nhầm là an toàn nguy hiểm hơn báo thiếu |
| 24/12/2026 | Kiểm tra cấu hình chạy trong `doc-cau-hinh`, `cong` ngay sau khi đọc. Trang web chỉ thấy kết quả đã che bí mật | Web không có khoá mở file cấu hình, giữ nguyên ranh giới của v0.1.2 |
| 24/12/2026 | Thêm pypsrp 0.10.0 (MIT) để đọc Windows qua WinRM, pyvmomi 9.1.2.0 (Apache 2.0, của Broadcom) để đọc ESXi, kèm requests, urllib3 mà pypsrp cần | Có trong kế hoạch đã duyệt. Hai giao thức này quá lớn để tự viết |
| 24/12/2026 | WinRM, vSphere API bắt buộc HTTPS, ghim vân tay SHA-256 do người dùng dán. Chưa có hoặc sai vân tay thì không gửi mật khẩu | Chứng chỉ thường là tự ký. Máy giả mạo IP không lấy được mật khẩu |
| 24/12/2026 | Synology, QNAP dùng bảng tự kiểm tra bằng tay, không đọc tự động như bản yêu cầu | Hai hãng không có vai quản trị chỉ đọc. Muốn đọc tự động phải giao tài khoản toàn quyền trên nơi chứa backup |
| 24/12/2026 | Duyệt [kế hoạch kỹ thuật v0.1.1](https://claude.ai/artifact/DN5ALhLdhEaGgR87SXkYW7), [13 màn hình](https://claude.ai/artifact/48tpRKMpntW8iCJvWpGUxB): thêm 5 container, EveSystem tự xét cảnh báo thay cho Alertmanager, thêm Chart.js 4.6.3, GridStack 14.1.1, không backup số liệu Prometheus, dung lượng ổ đĩa lấy 5 phút một lần | Anh Trung duyệt trong luồng v0.1.1 |
| 24/12/2026 | Tính năng ticket SLA tạm dừng triển khai | Anh Trung yêu cầu, sau này làm thì anh báo |
| 24/12/2026 | v0.1.3 thêm container `tro-ly` ngoài `cong-ai` đã nêu trong kế hoạch | `tro-ly` đọc cơ sở dữ liệu nhưng không ra Internet, `cong-ai` ra Internet nhưng không tới được cơ sở dữ liệu. Gộp chung thì một phần có cả hai đường |
| 24/12/2026 | Gọi OpenAI bằng thư viện có sẵn của Python, chưa thêm SDK. API key hỗ trợ OpenAI trước, hãng khác thêm khi anh có key | Ít thư viện thì ít lỗ hổng phải theo dõi, chưa có key thì không thử được |
| 24/12/2026 | Thêm kết nối Claude, DeepSeek, Ollama, lấy cách gọi từ mã nguồn EveBrain. Dòng trên về việc chỉ hỗ trợ OpenAI không còn áp dụng | Anh Trung yêu cầu. Cổng AI của EveSystem chỉ dùng thư viện có sẵn của Python nên phải chuyển từ SDK, httpx sang, không thêm thư viện |
| 24/12/2026 | Claude chỉ dùng được API key, không có đăng nhập gói Pro, Max | Anthropic không cho phần mềm khác đăng nhập bằng gói |
| 24/12/2026 | Claude từ chối trả lời thì báo lỗi, không tự hỏi lại bằng model khác như EveBrain | Model khác có giá khác, trần tiền sẽ tính sai. Anh tự đổi model khi cần |
| 24/12/2026 | Lưu key DeepSeek phải đánh dấu xác nhận | Hãng xử lý nội dung tại Trung Quốc, có thể trái quy định của công ty |
| 24/12/2026 | OpenAI, Claude, DeepSeek chung một trần tiền mỗi tháng. DeepSeek tính theo giá giờ cao điểm | Đổi hãng không làm vượt mức đã đặt. Số ước tính cao hơn thật thì an toàn hơn thấp hơn |
| 24/12/2026 | Ollama chỉ nhận IP nội bộ, chỉ lưu khi nối thử được, vẫn gửi bản đã che | Cổng AI không bị lợi dụng để gọi đi nơi khác. Đổi hãng lúc nào cũng không lộ tên thật |
| 24/12/2026 | Khoá mở mã đăng nhập ChatGPT sinh từ `DJANGO_SECRET_KEY`, gửi kèm từng yêu cầu, `cong-ai` không lưu | Lấy được ổ đĩa của `cong-ai` cũng không đọc được mã. Không thêm biến vào `.env` |
| 24/12/2026 | Mã đăng nhập ChatGPT không nằm trong backup | Lộ kho backup không lộ tài khoản ChatGPT. Đổi lại khôi phục xong phải đăng nhập lại |
| 24/12/2026 | Dùng API key thì ghi trước mức tốn nhất của câu hỏi rồi mới gọi | Không câu nào làm vượt trần tháng, kể cả khi mất điện giữa chừng |
| 24/12/2026 | Bản AI trả về sai khuôn thì bỏ hẳn, không cố đọc. Kịch bản AI chọn phải có thật, đã duyệt | Nội dung cài bẫy trong nhật ký không tạo ra được nút bấm nào |
| 24/12/2026 | Hỏi đáp chỉ gửi trang khớp ít nhất bằng nửa trang khớp nhất, bỏ trang mẫu chưa ai sửa | Gửi ra ngoài càng ít càng tốt, AI cũng đỡ nhiễu |
| 24/12/2026 | Bộ chấm AI dùng quy tắc cố định, không nhờ AI chấm AI | Kết quả lặp lại được, so hai model công bằng |
| 24/12/2026 | Mức quyền của trợ lý trò chuyện ghi cứng trong code, AI chỉ nói tên công cụ kèm tham số, EveSystem kiểm tra rồi tự làm | Câu cài bẫy trong nhật ký, tài liệu không đổi được bảng này, không có trang nào để nới nhầm |
| 24/12/2026 | Cuộc đã đọc sự cố, tài liệu, phát hiện, kết quả backup, đoạn dán dài hoặc ảnh thì việc nhỏ cũng phải hỏi trước, tính tới hết cuộc | Những nội dung này do bên ngoài viết ra. Tính tới hết cuộc vì AI vẫn nhớ phần đã đọc |
| 24/12/2026 | Danh sách thiết bị tự gửi gồm loại, hãng, model, firmware, tên với IP đã che. Danh sách việc chỉ gửi loại, hạn, trạng thái, muốn biết nội dung thì phải đọc trang | Trường có khuôn sẵn thì che chắc chắn. Tiêu đề việc là chữ tự do nên phải qua bước xem bản đã che |
| 24/12/2026 | AI ghi mã trang như `device:12`, EveSystem đổi thành tên có link. Mã không có thật thì để nguyên chữ, không thành link | AI không tự đặt được địa chỉ link |
| 24/12/2026 | Hoàn tác chỉ chạy khi từ lúc trợ lý làm chưa ai sửa thêm. Chốt việc không có Hoàn tác | Không ghi đè phần người khác vừa sửa. Việc đã chốt là dữ liệu báo cáo, cơ sở dữ liệu chặn sửa |
| 24/12/2026 | Rút bài học là nút ở trang việc đã chốt, không tự chạy khi chốt | Tự chạy thì mỗi lần chốt việc đều gửi dữ liệu, tốn tiền mà anh chưa xem bản đã che |
| 24/12/2026 | Không có nút xoá cuộc trò chuyện, quá 12 tháng tự xoá, trừ cuộc đã ghim | Số tiền từng câu phải còn để tính trần tháng, việc trợ lý đã làm còn đối chiếu được với nhật ký |
| 24/12/2026 | Bộ chấm Trò chuyện chạy trên hệ thống bịa trong một transaction rồi bỏ hết, chỉ giữ câu trả lời, số tiền | Chấm ngay trên máy thật mà không gửi dữ liệu công ty, không để lại rác |
| 24/12/2026 | Bộ chạy lệnh nằm ở container riêng `chay-lenh`, có tài khoản cơ sở dữ liệu riêng: đọc kịch bản, thêm kết quả, không sửa được kịch bản, quyền | Trang web bị chiếm quyền cũng không tự gửi lệnh được. Đúng kế hoạch đã duyệt |
| 24/12/2026 | Quyền, lần chạy, hồ sơ hãng đều có chữ ký HMAC do container `cong` tạo sau khi nhận mã MFA. Bộ chạy lệnh kiểm chữ ký, thời hạn, mã băm, soạn lại từng lệnh rồi so | Ghi thẳng một yêu cầu giả vào cơ sở dữ liệu thì bị từ chối |
| 24/12/2026 | Mật khẩu quản trị đi qua phiếu dùng tạm của OpenBao: `cong` chép mật khẩu của đúng thiết bị đã chọn vào ngăn riêng, bộ chạy lệnh chỉ mở được ngăn đó | Bộ chạy lệnh không có quyền đọc kho chung. Thu hồi phiếu là mất ngay |
| 24/12/2026 | MikroTik chạy trong Safe Mode. Hãng khác chạy lệnh hoàn tác theo thứ tự ngược, không dùng cơ chế tự quay về của hãng như kế hoạch nêu | FortiGate, Cisco, Aruba CX chưa có thiết bị để thử cơ chế này, làm mà không thử thì nguy hiểm hơn không có. Phần thay đổi của các hãng đó đang khoá |
| 24/12/2026 | Chỉ ghi "Đã về như cũ" khi cấu hình đọc lại trùng bản sao lưu trước khi chạy | Lệnh hoàn tác chạy không báo lỗi chưa chắc thiết bị đã về đúng |
| 24/12/2026 | MikroTik mất đường vào thì tự về sau khoảng 16 phút (đo trên RouterOS 7.24.8 ảo). EveSystem đọc lại mỗi 3 phút, tối đa 40 phút | Router chỉ biết mất kết nối khi TCP hết hạn, không rút ngắn được từ phía EveSystem |
| 24/12/2026 | Mỗi lúc chỉ một lần chạy có thay đổi. Thiết bị trước không đạt thì không chạy sang thiết bị sau | Biết chắc lệnh nào gây lỗi, lỗi không lan ra nhiều thiết bị |
| 24/12/2026 | Bảy kịch bản của F419 thành chín mục trong thư viện: tách Tắt cổng, Bật cổng, Đổi mô tả, Đặt mô tả | Mỗi kịch bản kiểm tra trạng thái đầu rồi mới làm, nên lệnh hoàn tác luôn về đúng như cũ. Gộp chung thì tắt một cổng vốn đang tắt, hoàn tác lại thành bật |
| 24/12/2026 | Kịch bản có sẵn không tự duyệt, có bản mới cũng phải duyệt lại. Kịch bản anh đã sửa thì không ghi đè | Super Admin phải đọc lệnh trước khi cho chạy |
| 24/12/2026 | Từ chối tắt cổng, đổi VLAN trên cổng nối tới switch, router, tường lửa, Wi-Fi, dựa vào sơ đồ, gợi ý LLDP. Bộ chạy lệnh kiểm lại lần nữa | Một lệnh nhầm cổng uplink làm mất mạng cả tầng |
| 24/12/2026 | MikroTik chưa gán VLAN bằng kịch bản | Bridge VLAN trên MikroTik sai một dòng là mất đường quản trị, cần thử trên thiết bị thật trước |
| 24/12/2026 | EveSystem giữ toàn quyền, chủ sở hữu là Ngô Thành Trung (Trung NT), muốn dùng phải xin phép qua info@eveone.vn | Anh Trung chọn trên [trang câu hỏi bản quyền](https://claude.ai/artifact/TPkHPrjxYSs8S3n28cTQBB). Dùng riêng là chính, có thể cho một số ít người dùng thử |
| 24/12/2026 | Repo tạm để public, chuyển về private sau v0.1.4. Lỗi bảo mật chưa sửa, thông tin máy chạy thử không ghi trong repo | Anh Trung chọn trên trang câu hỏi bản quyền |
| 24/12/2026 | Tách bộ quét nmap thành phần riêng, có giấy phép riêng theo Nmap | Anh Trung chọn trên trang câu hỏi bản quyền. Nmap coi phần mềm viết riêng để chạy nmap là sản phẩm phái sinh |
| 24/12/2026 | Đăng ký quyền tác giả sau khi nghiệm thu v0.1.4, lưu sẵn bằng chứng từ bây giờ | Anh Trung chọn trên trang câu hỏi bản quyền |

## Lựa chọn kỹ thuật khi sửa lỗi v0.1.0

Do Developer chọn để thực hiện quyết định sửa lỗi ở trên.

| Ngày | Nội dung | Lý do |
| --- | --- | --- |
| 23/12/2026 | Thêm thư viện `cryptography` 51.0.1, giấy phép Apache-2.0 hoặc BSD-3-Clause | Mã hoá khoá MFA (SEC-08) bằng AES-GCM. Đây là thư viện mã hoá phổ biến nhất của Python, không tự viết phần mã hoá |
| 23/12/2026 | Tự dựng image cho postgres, caddy từ bản chính thức | Bỏ chương trình `gosu` không dùng tới, lấy bản vá Alpine mới nhất (SEC-01) |
| 23/12/2026 | Quét image bằng Trivy 0.76.2 trên GitHub | Biết sớm lỗ hổng của hệ điều hành trong image, pip-audit chỉ xem được thư viện Python |

## Lựa chọn kỹ thuật của v0.1.1

Do Developer chọn khi thực hiện kế hoạch đã duyệt.

| Ngày | Nội dung | Lý do |
| --- | --- | --- |
| 24/12/2026 | Số liệu gắn với mã thiết bị trong EveSystem, không gắn với IP | Đổi IP, đổi tên thiết bị thì biểu đồ vẫn liền mạch |
| 24/12/2026 | Prometheus giữ tối đa 90 ngày hoặc 20 GB, tới mức nào trước thì bỏ phần cũ | Không để số liệu làm đầy ổ đĩa của VM, kéo theo cơ sở dữ liệu ngừng ghi |
| 24/12/2026 | Tạm chấp nhận lỗ hổng trong thư viện Go của Prometheus, snmp_exporter, blackbox_exporter tới 31/03/2027 | Đây đã là bản mới nhất, ba container không mở cổng ra ngoài VM. Danh sách nằm trong `.trivyignore.yaml` |
| 24/12/2026 | Mật khẩu SNMP mã hoá bằng khoá sinh từ `DJANGO_SECRET_KEY`, bản cho snmp_exporter chỉ nằm trong RAM | Mất file backup hoặc ổ đĩa cũng không lộ mật khẩu SNMP |
| 24/12/2026 | Nút Thử kết nối dùng chính snmp_exporter, blackbox_exporter | Thử đạt thì thu số liệu cũng đạt, không có hai cách hỏi khác nhau |
| 24/12/2026 | Số liệu mỗi hãng đổi về một bộ tên chung `eve:*` ngay trong Prometheus | Biểu đồ, cảnh báo viết một lần, thêm hãng mới chỉ sửa cấu hình đọc số liệu |
| 24/12/2026 | Windows Server dùng windows_exporter 0.32.1 kèm mTLS, chỉ mở cổng 9182 cho IP của EveSystem | Dịch vụ SNMP của Windows chỉ có v2c, không mã hoá, không báo được dịch vụ đang dừng |
| 24/12/2026 | Tự viết file cấu hình của snmp_exporter, chỉ hỏi đúng OID cần dùng | Cấu hình mẫu hỏi hàng nghìn giá trị mỗi lượt, làm CPU của thiết bị nhỏ tăng cao |
| 24/12/2026 | Thêm Chart.js 4.6.3, GridStack 14.1.1, đều giấy phép MIT, file đặt sẵn trong mã nguồn | Vẽ biểu đồ, kéo thả bố cục. Trang không tải gì từ Internet, chạy được với chính sách CSP đang có |
| 24/12/2026 | Thiết bị còn kết nối khi trả lời ping hoặc trả lời SNMP, agent | Windows Server thường chặn ping, chỉ dựa vào ping sẽ báo mất kết nối nhầm |
| 24/12/2026 | Trang tự làm mới không kéo dài phiên đăng nhập | Màn hình Tổng quan để mở cả ngày vẫn tự đăng xuất sau 30 phút không thao tác |
| 24/12/2026 | Trình duyệt chỉ gửi tên biểu đồ, câu truy vấn Prometheus luôn viết sẵn trong code | Không ai gửi được câu truy vấn tuỳ ý qua trang web |
| 24/12/2026 | Sự cố mất kết nối chỉ đóng khi thiết bị trả lời đều trong 1 phút, ổ đĩa phải xuống dưới ngưỡng 2% | Thiết bị chập chờn, ổ đĩa dao động quanh ngưỡng không tạo ra nhiều tin |
| 24/12/2026 | Các bộ phận lưu trữ hỏng của một thiết bị nằm chung một sự cố | Một ổ cứng hỏng thường kéo theo RAID, volume cùng báo lỗi |
| 24/12/2026 | Sự cố, tin chờ gửi nằm trong PostgreSQL | Khởi động lại VM giữa lúc có sự cố không mất, không gửi trùng tin |
| 24/12/2026 | Thanh dưới của điện thoại đổi thành Hôm nay, Tổng quan, Ghi việc, Sự cố, Thêm | Sự cố cần mở nhanh nhất trên điện thoại, Công việc chuyển vào mục Thêm |
| 24/12/2026 | Chỉ container `gui-tin` ra được Internet, trang web nhờ nó qua hàng đợi | Trang web bị xâm nhập cũng không tự gửi dữ liệu ra ngoài được |
| 24/12/2026 | Không thêm thư viện để gọi Zalo, Telegram, gửi email | Python có sẵn, ít thư viện thì ít lỗ hổng phải theo dõi |
| 24/12/2026 | Ngừng báo Healthchecks.io khi bộ xét cảnh báo, Prometheus hoặc mọi kênh gửi đều hỏng quá 15 phút | VM còn chạy mà không cảnh báo được thì cũng phải biết |
| 24/12/2026 | Nút Tạm dừng dùng API key của Healthchecks.io, không bắt buộc | Healthchecks.io chỉ cho tạm dừng bằng API key hoặc trên trang của họ |
| 24/12/2026 | Thời gian gián đoạn hiện ở đầu trang của việc, không ghi vào ô Kết quả | Không ghi đè nội dung đang gõ dở, việc đã chốt vẫn thấy đúng số liệu |
| 24/12/2026 | Tin báo tài khoản bị khoá tối đa 5 tin mỗi giờ, chỉ báo tài khoản có thật | Kẻ dò mật khẩu không làm hết hạn mức tin Zalo được |
| 24/12/2026 | Bật máy trễ quá 3 giờ so với giờ làm việc thì bỏ tin sáng | Cảnh báo bị giữ lại được gửi như tin thường, không mất |
| 24/12/2026 | Viết F30 trước khi thử được trên NAS thật, phần đọc tin nhận nhiều dạng, tin không hiểu thì giữ lại để xem, không đoán là đạt | Không phải chờ NAS mới làm tiếp. Câu chữ thật khác thì chỉ sửa một file `backups/reading.py` |
| 24/12/2026 | Địa chỉ nhận tin của NAS chỉ hiện một lần, cơ sở dữ liệu lưu dấu vết SHA-256, nhật ký truy cập che mã | Xem được cơ sở dữ liệu, nhật ký cũng không gửi tin giả được |
| 24/12/2026 | Bỏ nút Gửi thử ở trang Backup, dùng nút gửi thử của DSM | EveSystem tự gửi cho chính mình không chứng minh được NAS gửi tới |
| 24/12/2026 | Số giờ chờ kết quả đặt riêng được cho từng job, mặc định 26 giờ | Job chạy hằng tuần không bị báo nhầm mỗi ngày |
| 24/12/2026 | Đọc hạn SSL không kiểm tra người cấp chứng chỉ | Thiết bị trong LAN thường dùng chứng chỉ tự ký, chứng chỉ đã hết hạn cũng phải đọc được ngày. Kết nối này không gửi dữ liệu gì |
| 24/12/2026 | Tìm không dấu bằng extension `unaccent` có sẵn trong PostgreSQL, tìm được cả tên loại thiết bị | Không thêm phần mềm. Gõ `tuong lua` ra mọi thiết bị loại Tường lửa |
| 24/12/2026 | Linux dùng node_exporter 1.13.1 kèm mTLS như Windows, chỉ mở cổng 9100 cho IP của EveSystem | Giấy phép Apache 2.0, do nhóm Prometheus duy trì. SNMP của Linux phải cài, cấu hình riêng, đọc thiếu số liệu |
| 24/12/2026 | Agent Linux chạy bằng tài khoản riêng không có quyền, systemd chặn mọi IP khác ngoài EveSystem | Máy không bật tường lửa thì agent vẫn không trả lời máy lạ |
| 24/12/2026 | Cisco, Ruijie, UniFi, Aruba, Dell iDRAC chỉ đọc qua SNMP, tự viết danh sách OID theo MIB của hãng | Không cài gì lên thiết bị mạng. Chưa có thiết bị thật nên ghi rõ chưa kiểm chứng |
| 24/12/2026 | Ổ cứng SMART báo sắp hỏng là Cảnh báo, ổ đã hỏng hoặc RAID suy giảm là Khẩn cấp | Ổ sắp hỏng còn thời gian đặt mua, thay trong giờ làm việc |
| 24/12/2026 | Dự báo ngày đầy lấy tốc độ tăng ở giữa trong mọi cặp ngày của 28 ngày qua, không dùng `predict_linear` của Prometheus | Một lần chép dữ liệu lớn hoặc dọn ổ đĩa không làm báo nhầm |
| 24/12/2026 | Ổ đĩa đầy, sắp đầy theo dự báo chung một sự cố | Báo dự báo rồi, chạm 80% không báo lại lần nữa, chỉ báo lại khi lên mức Khẩn cấp |
| 24/12/2026 | Khởi động lại chỉ báo một tin, không nhắc, không cần nhận. Bỏ qua khi bộ đếm thời gian chạy đã trên 490 ngày | Chuyện đã xảy ra xong nên nhắc lại không có ích. Bộ đếm 32 bit tự về 0 ở ngày 497, không phân biệt được với khởi động lại |
| 24/12/2026 | Gián đoạn trong báo cáo là thời gian có ít nhất một thiết bị chính mất kết nối, không cộng dồn từng thiết bị | Quản lý hiểu được con số, một switch hỏng không bị nhân lên theo số thiết bị phía sau |
| 24/12/2026 | Email báo cáo chỉ thử gửi một lần mỗi lần bấm, đang gửi mà mất điện thì không tự gửi lại | Người nhận là quản lý, gửi trùng hoặc gửi muộn không đúng ý thì không thu hồi được |
| 24/12/2026 | File PDF, Excel nằm tạm trong hàng đợi, gửi xong thì xoá | Không giữ thêm bản sao, tháng nào cũng tạo lại được từ số liệu |
| 24/12/2026 | Thiết bị còn trả lời ping mà 10 phút không đọc được SNMP, agent thì có một Cảnh báo | Cảnh báo ổ đĩa, RAID dựa vào số liệu này, mất số liệu mà không báo thì tưởng là đang ổn |
| 24/12/2026 | Có một thiết bị phía sau trả lời đều thì đóng sự cố mất kết nối cả địa điểm, chờ kiểm tra đủ một lượt mới báo riêng thiết bị còn im lặng | Cửa ngõ có thể được kiểm tra sau cùng, báo ngay sẽ nhầm các thiết bị khác |
| 24/12/2026 | Nghiệm thu v0.1.1, gộp vào `main` | Anh Trung yêu cầu trong thread v0.1.1 |
| 24/12/2026 | Repository chuyển sang public, thay cho private trong giai đoạn phát triển | Anh Trung tự chuyển để không bị giới hạn số phút GitHub Actions. Đã rà toàn bộ lịch sử, không lộ mật khẩu. Bật Secret Protection, Push protection, khoá nhánh `main` |
| 24/12/2026 | Thử v0.1.1 trên thiết bị, dịch vụ thật sau khi nghiệm thu tổng thể | Anh Trung yêu cầu trong thread v0.1.1 |

## Quyết định của v0.1.2

| Ngày | Nội dung | Lý do |
| --- | --- | --- |
| 24/12/2026 | Tạm dừng ticket kèm SLA, đưa ra khỏi v0.1.2 | Anh Trung yêu cầu: "Sau này nếu làm thì anh sẽ báo sau" |
| 24/12/2026 | Chốt [yêu cầu v0.1.2](https://claude.ai/artifact/5NBFi6RZBWmU8qHC8MG5Rs): 11 chức năng F33, F34, F36 tới F44, làm hết rồi nghiệm thu một lần | Anh Trung nhắn "ok, chốt" trong luồng v0.1.2 |
| 24/12/2026 | Anh Trung tự duyệt thay đổi theo checklist bắt buộc, EveSystem tự điền tên, đổi được từng ô khi có nhân viên phụ trách | Anh Trung chọn trên trang câu hỏi, xác nhận khi chốt yêu cầu |
| 24/12/2026 | v0.1.2 kiểm tra sơ đồ theo quy tắc cố định. AI gợi ý bố trí lại thuộc v0.1.3 | Phần kết nối AI, che thông tin nhạy cảm nằm ở v0.1.3 |
| 24/12/2026 | Xác minh bằng Face ID, vân tay thay cho mã MFA, vẫn giữ mã MFA, mã dự phòng. EveSystem mở bằng tên miền nội bộ | Anh Trung yêu cầu trên trang câu hỏi. Trình duyệt không cho dùng Face ID, vân tay khi mở bằng địa chỉ IP |
| 24/12/2026 | Super Admin xem lại được mật khẩu thiết bị trong kho khi nhập lại mật khẩu kèm MFA, ghi lý do | Anh Trung chọn trên trang câu hỏi |
| 24/12/2026 | Hỗ trợ MikroTik, FortiGate, Cisco, Aruba, Ruijie, Linux, UniFi, Windows Server. Loại không có thiết bị thật thì thử giả lập, ghi rõ chưa kiểm chứng | Anh Trung chọn trên trang câu hỏi, xác nhận khi chốt yêu cầu |
| 24/12/2026 | Thiết kế lại menu, thêm ảnh đại diện (F45), hiện mã phiên bản ở góc dưới. Đưa vào v0.1.2 vì v0.1.1 vừa nghiệm thu | Anh Trung yêu cầu trong luồng v0.1.2, gửi kèm ảnh mẫu |
| 24/12/2026 | Ảnh đại diện nằm trong cơ sở dữ liệu, không nằm trong thư mục ảnh | Mỗi ảnh chỉ vài chục KB, đi cùng backup, khôi phục không bị lệch với file |
| 24/12/2026 | Anh Trung duyệt [kế hoạch kỹ thuật v0.1.2](https://claude.ai/artifact/MJeSZxRCLJitSospNzYhvU), 15 màn hình | Anh Trung nhắn "ok, duyệt" trong luồng v0.1.2 |
| 24/12/2026 | Module có mã tài sản riêng dạng TB-xxxx như thiết bị, không ghép mã thiết bị chính như bản mẫu (TB-0042-M1) | Module chuyển sang thiết bị khác thì mã ghép sẽ sai, tem đã dán phải thay |
| 24/12/2026 | Thiết bị nằm trong tủ mà chưa ghi vị trí U vẫn được | Thanh nguồn dọc, thiết bị đặt trên khay không chiếm U cố định |
| 24/12/2026 | IP quản trị của thiết bị tự thành một dòng trong bảng địa chỉ IP, PostgreSQL chặn trùng | Một nơi kiểm tra cho cả trang thiết bị, trang IP, nhập Excel, không lệch nhau |
| 24/12/2026 | Thiết bị khai báo trùng IP từ trước khi có dải thì chỉ cảnh báo, không tự sửa | Không biết thiết bị nào đúng, tự sửa có thể làm sai giám sát |
| 24/12/2026 | Tồn kho cộng từ phiếu, không lưu cột riêng. PostgreSQL chặn xuất quá tồn, chặn sửa, xoá phiếu | Số tồn không thể lệch với phiếu, kể cả khi hai người xuất cùng lúc |
| 24/12/2026 | Bấm "Đã ký xong" mới đổi người giữ, mới trừ kho | Biên bản lập nhưng chưa giao thì hồ sơ thiết bị, số tồn vẫn đúng thực tế |
| 24/12/2026 | Ảnh của biên bản bàn giao giữ lâu dài, không xoá sau 12 tháng | Là bằng chứng ai đang giữ tài sản của công ty |
| 24/12/2026 | Mã QR chứa tên miền kèm số thứ tự thiết bị, không chứa mã tài sản, IP | Sửa mã tài sản thì tem đã dán vẫn quét được, người ngoài nhặt được tem không biết gì thêm |
| 24/12/2026 | Thêm Cytoscape.js 3.35.1, giấy phép MIT, file đặt sẵn trong mã nguồn, npm audit không báo lỗ hổng | Vẽ sơ đồ kéo thả được, không tải gì từ Internet, chạy được với CSP đang có |
| 24/12/2026 | LLDP chỉ gợi ý, người dùng xác nhận mới thành đường nối | Tên thiết bị, cổng do thiết bị bên kia tự báo, có thể sai hoặc bị giả |
| 24/12/2026 | Tab Máy chủ không kéo thả, vẽ theo thẻ | Quan hệ máy chủ, máy ảo, NAS chỉ có một cách xếp hợp lý, xem trên điện thoại dễ hơn |
| 24/12/2026 | Trình duyệt vẽ hình, máy chủ chỉ đặt hình JPEG vào PDF | Không phải thêm trình duyệt chạy ngầm trên máy chủ |
| 24/12/2026 | Thêm webauthn 3.1.0, giấy phép BSD, chạy ngay trên máy chủ EveSystem | Thư viện chuẩn để kiểm chữ ký Face ID, vân tay, không gửi gì ra ngoài |
| 24/12/2026 | Face ID, vân tay chỉ thay mã 6 số, vẫn phải nhập mật khẩu | Điện thoại đang mở khoá bị người khác cầm cũng chưa vào được EveSystem |
| 24/12/2026 | Đăng ký máy mới phải nhập lại mật khẩu kèm mã, có tin báo ra mọi kênh | Phiên bị chiếm không thể tự thêm máy để vào lại về sau |
| 24/12/2026 | Chỉ nhận phần bảo mật có sẵn trong máy, không nhận khoá USB | Đúng nhu cầu Face ID, vân tay. Cần khoá USB thì thêm sau |
| 24/12/2026 | Mật khẩu thiết bị, SNMP nằm trong OpenBao 2.7.4 (MPL 2.0), chạy riêng một container. Web chỉ ghi, chỉ container `cong` đọc được mật khẩu thiết bị | Trang web bị chiếm quyền thì kẻ tấn công vẫn không đọc được mật khẩu |
| 24/12/2026 | Gọi OpenBao bằng khoảng 100 dòng code tự viết, không thêm thư viện hvac như kế hoạch | Chỉ cần 4 lệnh, bớt một thư viện phải theo dõi lỗ hổng |
| 24/12/2026 | Khoá mở kho nằm trong `.env`, mật khẩu của từng container sinh ra từ khoá đó | Kho tự mở sau khi khởi động lại, chuyển VM chỉ cần đúng một khoá. Đổi lại người có quyền root trên VM mở được kho |
| 24/12/2026 | Khoá mở kho không nằm trong backup, cất 3 bản, có lệnh kiểm tra không hiện khoá, tự tạo việc nhắc mỗi quý | Lộ kho backup thì vẫn chưa đọc được mật khẩu |
| 24/12/2026 | Xem lại mật khẩu có tin báo mỗi lần, không giới hạn số tin | Phiên Super Admin bị chiếm thì anh biết ngay |
| 24/12/2026 | Chỉ Super Admin thêm, sửa, xoá tài khoản thiết bị | Tài khoản này quyết định EveSystem vào thiết bị bằng quyền gì |
| 24/12/2026 | Container `cong` dùng worker `asgi` có sẵn trong gunicorn 27 | Giữ được kết nối WebSocket lâu, không phải thêm máy chủ web thứ hai |
| 24/12/2026 | SSH do container `cong` mở thẳng bằng paramiko, trình duyệt hiện bằng xterm.js 6.0.0 (MIT). Không dùng guacd cho SSH như kế hoạch đã duyệt, guacd chỉ còn cân nhắc cho RDP | paramiko có sẵn theo Netmiko nên cả phiên SSH, sao lưu cấu hình đi chung một lớp kiểm tra khoá máy chủ. Lưu được chữ của phiên để đọc lại, bớt một container có 60 lỗ hổng HIGH chưa có bản vá |
| 24/12/2026 | Thêm paramiko 5.1.0 (LGPL 2.1), xterm.js 6.0.0 cùng addon-fit 0.11.0 (MIT). Danh sách lỗ hổng của PyPI, npm không có mục nào cho các bản này | Hai thư viện SSH, dòng lệnh phổ biến nhất, còn bảo trì. File xterm.js đặt sẵn trong mã nguồn, không tải từ Internet |
| 24/12/2026 | Trang phiên SSH cho xterm.js tạo thẻ style bằng mã dùng một lần (nonce), các trang khác giữ nguyên. Không mở unsafe-inline | xterm.js tự tạo style lúc chạy. Nonce chỉ có hiệu lực cho đúng lần mở trang đó |
| 24/12/2026 | Bản ghi phiên chỉ có chữ thiết bị in ra, không có phím bấm. Mã hoá AES-256-GCM từng khung, khoá nằm trong OpenBao | Phím bấm có mật khẩu. Sửa, cắt, đổi chỗ trong file thì bị phát hiện khi mở |
| 24/12/2026 | Không ghi được bản ghi thì không mở phiên, đang mở thì ngắt | Không có phiên nào vào thiết bị mà không để lại dấu vết |
| 24/12/2026 | Lần đầu nối phải có người xác nhận khoá máy chủ SSH, đổi khoá thì dừng trước khi gửi mật khẩu | Chặn máy giả mạo IP của thiết bị để lấy mật khẩu |
| 24/12/2026 | Thuật toán SHA-1 tắt sẵn, bật riêng cho từng tài khoản thiết bị | paramiko 5 đã bỏ SHA-1, trong khi switch đời cũ chỉ có loại này. Bật riêng để biết thiết bị nào cần thay |
| 24/12/2026 | Chỉ Super Admin mở phiên, xem bản ghi. Mỗi lần xem bản ghi đều có nhật ký | Bản ghi có thể chứa cấu hình, thông tin nhạy cảm |
| 24/12/2026 | Thêm Netmiko 4.8.0 (MIT) để đọc cấu hình Cisco, Aruba, Ruijie, FortiGate | Biết sẵn dấu nhắc lệnh, cách vào enable, tắt phân trang của từng hãng. Còn bảo trì, dùng chung paramiko đã có |
| 24/12/2026 | Không để Netmiko tắt phân trang trên FortiGate, EveSystem tự bấm phím cách khi gặp --More-- | Cách có sẵn sửa `config system console` trên thiết bị, trong khi tài khoản đọc không được đổi gì |
| 24/12/2026 | Container `doc-cau-hinh` tách khỏi `cong`, chỉ đọc được tài khoản loại Đọc cấu hình trong kho | Việc chạy tự động mỗi đêm không cần, không thấy mật khẩu quản trị |
| 24/12/2026 | MikroTik, Linux đọc bằng lệnh chạy riêng, không mở màn hình dòng lệnh | Không phải đoán dấu nhắc lệnh, file ra đúng từng dòng |
| 24/12/2026 | File cấu hình đầy đủ nén, mã hoá AES-256-GCM, nằm ngoài cơ sở dữ liệu. Bỏ dòng tự đổi như ngày giờ trước khi so | Lộ cơ sở dữ liệu không lộ cấu hình. Không sinh bản mới mỗi đêm khi thiết bị chưa đổi gì |
| 24/12/2026 | Dùng chung bộ che thông tin của v0.1.3 (`app/masking`) khi so sánh, dòng nghi ngờ thì che cả dòng | Một chỗ duy nhất quyết định cái gì là bí mật |
| 24/12/2026 | Phiếu thay đổi đòi bản sao lưu trong 24 giờ, phiếu khẩn cấp ghi lại đã thiếu gì | Vẫn làm được lúc sự cố mà không mất dấu vết |
| 24/12/2026 | Remote Desktop dùng IronRDP (iron-remote-desktop 0.12.1, iron-remote-desktop-rdp 0.9.0, MIT hoặc Apache 2.0) vì guacd 1.6.1 chưa phát hành | Đúng thứ tự ưu tiên anh Trung đã duyệt trong kế hoạch. guacd 1.6.0 sập khi mở RDP |
| 24/12/2026 | Không dùng Devolutions Gateway như lúc thử. Container `cong` tự bắt tay, kiểm tra chứng chỉ, đăng nhập NLA bằng pyspnego 0.13.0 (MIT) rồi chuyển tiếp cho trình duyệt | Mật khẩu không xuống trình duyệt, kể cả mật khẩu tạm. Bớt một container phải tự đóng gói. Gateway lỗi với máy chỉ nhận NLA, vé dùng lại được trong 10 giây, bật log chi tiết thì lộ mật khẩu |
| 24/12/2026 | Chỉ nối tới máy có NLA, có bản vá CredSSP 2018. Lần đầu phải xác nhận chứng chỉ, đổi thì dừng | Không có NLA thì không kiểm tra được máy chủ thật hay giả trước khi giao mật khẩu |
| 24/12/2026 | Riêng trang Remote Desktop cho chạy WebAssembly (`wasm-unsafe-eval`, `connect-src data:`). Vẫn cấm eval, script ngoài | IronRDP là WebAssembly nhúng sẵn trong file js. Từ khoá này không cho chạy JavaScript từ chuỗi chữ |
| 24/12/2026 | Bộ nhớ tạm của Remote Desktop chỉ chuyển chữ khi bấm nút. Không chuyển file, không nối ổ đĩa | Máy chủ không tự đọc được thứ vừa chép ở máy quản trị, ví dụ mật khẩu |
| 24/12/2026 | Remote Desktop không quay màn hình, chỉ lưu người mở, giờ, lý do, ghi chú | Video chiếm nhiều dung lượng, có thể chứa dữ liệu nghiệp vụ. Windows đã có Event Viewer |
| 24/12/2026 | Gộp v0.1.2 vào `main` trước khi anh Trung dùng thử. Lỗi gặp khi dùng thử tổng hợp, sửa ở v0.1.4 | Anh Trung yêu cầu. QA, Security đã đạt, v0.1.3 cần nền này để làm tiếp |
| 24/12/2026 | EveSystem vào DC bằng NTLM bên trong HTTPS cổng 5986, so vân tay chứng chỉ trước khi đăng nhập. Không dùng Kerberos nên không có ô Tên máy chủ như màn mẫu | Dùng chung phần đã có của Windows Server, container không phải gia nhập domain. Domain đã tắt NTLM thì phải làm thêm Kerberos |
| 24/12/2026 | Khai báo DC chỉ có một nút Thử kết nối rồi lưu. Bộ chạy lệnh ghi khai báo sau khi thử đạt, trang web không có quyền ghi bảng này | Không thể lưu một khai báo chưa thử, kể cả khi trang web bị chiếm quyền |
| 24/12/2026 | Mật khẩu AD nằm trong ngăn riêng của OpenBao, tối đa 5 phút, lấy một lần là kho tự huỷ. Mỗi lần kiểm tra là một tiến trình riêng, xong thì kết thúc | Kiểm tra xong thì mật khẩu không còn ở đâu trong EveSystem |
| 24/12/2026 | Trên DC mở khoá bằng lệnh riêng `Unlock-EveADUser`, không cho dùng thẳng `Unlock-ADAccount` | DC tự từ chối tài khoản quản trị, không phụ thuộc vào EveSystem kiểm tra đúng hay sai |
| 24/12/2026 | Active Directory là một hãng riêng trong bộ chạy lệnh, tách khỏi Windows Server, chưa mở phần thay đổi | Windows Server chỉ có lệnh đọc. Mở khoá AD phải thử trên DC ảo rồi ghi hồ sơ thử |
| 24/12/2026 | Danh sách phát hiện chỉ ghi số lượng tài khoản AD, tên người chỉ giữ ở kết quả kiểm tra mới nhất | Danh sách phát hiện đi vào Second Brain, trợ lý AI, tin cảnh báo |
| 24/12/2026 | Thêm VictoriaLogs 1.56.0 (Apache 2.0) làm kho nhật ký thiết bị, giữ 365 ngày, tối đa 20 GB, bộ nhớ tối đa 1 GB | Một container, đo được 1 triệu dòng tốn 27 MB đĩa, 235 MB RAM, tìm chậm nhất 0,32 giây. Graylog cần thêm OpenSearch, MongoDB, từ 8 GB RAM |
| 24/12/2026 | Container `nhat-ky` mở cổng 514 ra LAN, là container thứ hai mở cổng sau caddy. Cổng tra cứu không mở, tắt ghi, xoá qua HTTP | Thiết bị phải gửi thẳng vào được. Trang web bị chiếm quyền cũng không xoá được nhật ký |
| 24/12/2026 | Lấy giờ EveSystem nhận được, nhận ra thiết bị theo địa chỉ gửi | Đồng hồ, tên máy trong dòng syslog do thiết bị tự ghi, có thể sai |
| 24/12/2026 | Nhật ký thiết bị không nằm trong backup, không vào Second Brain | Quá nhiều dòng. Cần giữ lâu thì gửi song song sang NAS |
| 24/12/2026 | Cấu hình thiết bị vào Second Brain là bản đã ẩn mật khẩu, khoá, lưu ở bảng riêng trong cơ sở dữ liệu, chỉ giữ bản mới nhất, tối đa 300.000 chữ | Trang web không mở được file cấu hình có mã hoá, nên container đọc cấu hình phải ghi sẵn bản đã ẩn thì mới tìm được |
| 24/12/2026 | Đánh dấu Không gửi cho AI ở thiết bị, địa điểm thì trang cấu hình, sơ đồ đi kèm cũng bị chặn | Đánh dấu một lần là đủ, không sót trang |
| 24/12/2026 | AI chỉ nhắc tới nút, đường nối bằng mã, EveSystem đối chiếu từng mã với sơ đồ thật rồi mới hiện nút Nhận | Model có thể bịa thiết bị không có thật |
| 24/12/2026 | Đường nối nhận từ gợi ý AI ở trạng thái Cần xác nhận lại, chưa được tính là đường dự phòng | Sơ đồ phải đúng với dây thật. Tính sớm thì điểm yếu bị che mất trong khi chưa ai nối dây |
| 24/12/2026 | Nhập Excel dựng chỉ mục Second Brain một lần ở cuối | 1.000 dòng từ 33 giây còn khoảng 20 giây trên máy thử, trang web tự ngắt sau 60 giây |
| 24/12/2026 | Trợ lý chỉ ghi yêu cầu chạy kịch bản chỉ đọc, bộ chạy lệnh kiểm tra lại quyền, chữ ký, từng dòng lệnh. Xin chạy kịch bản có thay đổi thì bị từ chối, ghi nhật ký | Yêu cầu thay đổi cần chữ ký của container `cong` sau khi nhập MFA, trợ lý không có khoá ký nên có bị cài bẫy cũng không chạy được |
| 24/12/2026 | Kết quả thiết bị trả về lần nào cũng phải xem bản đã che trước khi gửi AI | Đây là chữ tự do, có thể chứa tên, mật khẩu kiểu lạ mà lớp che bỏ sót. Mỗi lần chạy ra một kết quả khác nhau nên không nhớ lần xem trước được |
| 24/12/2026 | `cong-ai`, `gui-tin`, `nhat-ky` tự đặt luật nftables lúc khởi động rồi bỏ hết quyền, giống `bo-quet`. Thêm gói `nftables` (GPLv2) của Debian vào hai image | Docker Compose không chặn được đường tới mạng nội bộ. Đặt trong container thì không đụng tường lửa của VM, không phải nhớ làm thêm bước khi cài lại |
| 24/12/2026 | Địa chỉ Ollama khai hai nơi: trang Kết nối AI, dòng `EVE_OLLAMA` trong `.env` | Trang web bị chiếm quyền cũng không hướng được cổng AI sang máy khác trong mạng nội bộ |
| 24/12/2026 | Bộ quét nằm ở thư mục `bo-quet`, giấy phép NPSL 0.95, có bài thử riêng. `scripts/kiem-tra.sh` báo lỗi khi hai bên import code của nhau | Làm theo lựa chọn tách bộ quét ở trên, giữ ranh giới giấy phép rõ ràng |
| 24/12/2026 | Chạy lệnh, Trò chuyện, Trợ lý AI, Second Brain, Nhật ký, Bảo mật chỉ dành cho Super Admin, kiểm tra theo đầu địa chỉ trang. Riêng Dừng khẩn cấp thì ai đăng nhập cũng bấm được | Các phần này quyết định chạy lệnh gì, quét ở đâu, gửi gì cho AI. Kiểm tra một chỗ thì trang thêm sau này không bị quên |
| 25/12/2026 | v0.1.4 sửa lỗi, xử lý phát sinh, thêm chức năng. Nghiệm thu tổng thể chuyển sang v0.1.5 | Anh Trung yêu cầu |
| 25/12/2026 | Backup thiết bị tự động ba lớp: trước, sau phiên mở từ EveSystem, khi thiết bị báo có người đăng nhập, mỗi đêm một lần | Anh Trung chọn. Winbox, Web GUI mở ngoài EveSystem không chặn được nên phải dựa vào tin đăng nhập |
| 25/12/2026 | Chưa backup được thì không mở phiên, có Mở khẩn cấp kèm lý do, luôn hỏi lại MFA | Anh Trung chọn. Lúc nào cũng phải có bản để quay về |
| 25/12/2026 | Tài khoản backup riêng, quyền cao, giới hạn IP của EveSystem. Tách khỏi tài khoản Đọc cấu hình, tài khoản Quản trị | Hãng không cho tài khoản chỉ đọc tạo file khôi phục nguyên thiết bị |
| 25/12/2026 | Container `theo-doi` riêng để nghe nhật ký, không có quyền vào kho mật khẩu, không nối tới thiết bị | Syslog ai cũng giả được, dòng giả nhiều nhất làm EveSystem backup thêm một lần |
| 25/12/2026 | Tính nghe được tin đăng nhập bằng chính lần EveSystem đăng nhập để backup | Không phải tin vào cấu hình khai báo, thiết bị ngừng gửi là biết ngay trong đêm |
| 25/12/2026 | Hoàn tác trên MikroTik dùng `/undo` của RouterOS, so với bản cũ sau mỗi bước, không tự gõ lệnh ngược | RouterOS tự nhớ đúng thứ tự, giá trị cũ. Tự gõ lệnh ngược có thể sai thứ tự luật tường lửa |
| 25/12/2026 | Khôi phục nguyên thiết bị chỉ tự động với MikroTik, hãng khác hiện hướng dẫn | Anh Trung chọn: chỉ tự động với hãng đã thử |
| 25/12/2026 | Bản cứu hộ là file 7z mã hoá AES-256 cả tên file, tạo bằng py7zr 1.1.4 (LGPL 2.1) | Mở được bằng 7-Zip trên Windows khi EveSystem hỏng. Zip có mật khẩu kiểu cũ yếu, lộ tên file |
| 25/12/2026 | Chép ra ngoài bằng rclone 1.76.1 (MIT). Hai container: `chep-nas` chỉ ra mạng nội bộ, `chep-drive` chỉ ra Internet, mỗi bên chỉ đọc được mật khẩu của mình | Một chương trình cho cả SFTP, Google Drive, tự so lại sau khi chép. Container ra Internet bị chiếm quyền thì cũng không tới được thiết bị |
| 25/12/2026 | Google Drive dùng quyền `drive.file`, đăng nhập bằng mã ngắn | Anh Trung yêu cầu theo mẫu EveBrain. EveSystem chỉ thấy file do nó tạo, không cần mở cổng nhận trả lời của Google |
| 25/12/2026 | File bị thay, bị xoá ở nguồn được giữ thêm 30 ngày ở nơi chép, tính theo ngày bị thay | Nguồn hỏng hoặc bị xoá nhầm thì vẫn còn bản cũ ở nơi chép |
| 25/12/2026 | Mở trang quản trị bằng Chromium trong container `trinh-duyet`, truyền hình bằng TigerVNC, noVNC 1.7.0 (MPL 2.0). Không làm kiểu proxy viết lại trang | Trang quản trị của mỗi hãng viết một kiểu, viết lại địa chỉ hay hỏng. Mã của thiết bị không chạy trong trình duyệt của người quản trị |
| 25/12/2026 | Container `trinh-duyet` không mở được kết nối nào ra ngoài. `cong` nối vào nó rồi chuyển tiếp từng kết nối tới đúng IP, đúng cổng của phiên | Trang quản trị bị cài mã độc cũng không đi sang thiết bị khác được. Kế hoạch ban đầu để `cong` mở proxy, cách này bớt được một cổng nghe |
| 25/12/2026 | Trình duyệt kiểm tra chứng chỉ thiết bị bằng khoá đã xác nhận, đổi khoá thì dừng, tối thiểu TLS 1.2 | Cùng cách với khoá máy chủ SSH, chứng chỉ RDP |
| 25/12/2026 | Không lấy riêng `startup-config` của Cisco, Aruba, Ruijie, chỉ lưu `running-config` | Hai file gần như trùng nhau, khôi phục cần bản đang chạy. Chưa cảnh báo được khi quên `write memory`, để v0.1.5 xem lại |
| 25/12/2026 | Mỗi lần mở phiên đều đọc cấu hình mới, không dùng lại bản vừa đọc | Mở phiên thứ hai liền sau phải chờ thêm vài giây, đổi lại nhật ký thay đổi không quy nhầm người sửa |
| 25/12/2026 | Khai báo, kết nối lại nơi chép ra ngoài, tải bản cứu hộ phải xác minh bằng mật khẩu kèm MFA hoặc Face ID | Phiên đăng nhập bị chiếm thì không chuyển được backup sang chỗ khác |
| 25/12/2026 | v0.1.5: xác nhận khoá máy chủ Synology, ngắt nơi chép backup phải có mã MFA hoặc Face ID, vân tay | Hai nút này quyết định backup được gửi tới máy nào, có tiếp tục được chép ra ngoài hay không |
| 25/12/2026 | v0.1.5: gỡ máy xác minh Face ID, vân tay không hỏi lại MFA | Gỡ bớt một cách xác minh không làm việc đăng nhập dễ hơn, mã 6 số vẫn còn. Máy bị mất cần gỡ được ngay |
| 25/12/2026 | v0.1.5: chưa tự phát hiện thay đổi chưa `write memory`, chỉ nhắc rõ trong hướng dẫn của phiên SSH | Lệnh so sánh khác nhau theo từng dòng máy, phải có thiết bị thật mới thử được. Đã ghi vào BACKLOG.md |
| 25/12/2026 | v0.1.5: giữ Django dòng 5.2 LTS, Prometheus dòng 3.13 | Hai dòng này còn nhận bản vá, đổi dòng lớn ngay trước nghiệm thu thì phải kiểm thử lại từ đầu |
| 25/12/2026 | v0.1.5: phần cài đặt backup, kênh gửi tin, ngưỡng cảnh báo, tải nhật ký kiểm toán chỉ Super Admin dùng được | Chuẩn bị cho lúc có tài khoản thường, quyền tối thiểu |
| 25/12/2026 | v0.1.6 chỉ làm giao diện, tiện ích. Số liệu mới (chất lượng Internet, UPS, Active Directory, DHCP), phát hiện lưu lượng lạ, màn hình lớn 24/24 để v0.1.7 | Anh Trung chọn "Giao diện, tiện ích trước" |
| 25/12/2026 | v0.1.6: không dùng màu hồng, tím. Có bài kiểm thử tự động chặn hai màu này, kiểm tương phản 6 bảng màu trên nền sáng, tối | Anh Trung yêu cầu |
| 25/12/2026 | v0.1.6: ô Cảnh báo luôn ở góc trên bên trái, bấm vào mới ra bảng chi tiết. Đang ở trang khác thì hộp cảnh báo hiện giữa màn hình | Anh Trung chốt sau khi xem demo |
| 25/12/2026 | v0.1.6: giao diện lưu theo tài khoản, máy nào chọn riêng thì giữ trong cookie của máy đó | Anh Trung yêu cầu lưu theo thiết bị, người dùng |
| 25/12/2026 | v0.1.6: không thêm thư viện, không nới Content-Security-Policy | Giao diện mới không làm tăng bề mặt tấn công |
| 25/12/2026 | v0.1.6: âm báo tắt sẵn, bật riêng từng máy | Máy khác có thể đang ở phòng họp |
| 25/12/2026 | v0.1.6: dòng bản quyền trên giao diện ghi "© 2026 Ngô Thành Trung", dòng dưới "Giữ toàn quyền" | Anh Trung yêu cầu. LICENSE, README giữ tên đầy đủ |
| 25/12/2026 | Yêu cầu v0.1.7 chia 3 đợt: màn hình giám sát 24/24, Internet, lưu lượng lạ; UPS, Active Directory, DHCP, báo cáo; đánh giá hệ thống, đề xuất thiết kế. Kèm 11 đề xuất ở đầu tài liệu [Yêu cầu EveSystem v0.1.7](https://claude.ai/artifact/Gy3QvzYMgjXmEv3buvG9gw) | Anh Trung chốt trong thread v0.1.7 |
| 25/12/2026 | Duyệt [Kế hoạch kỹ thuật v0.1.7](https://claude.ai/artifact/BQY5bBM3pxQ97TLSEi7vwU), làm cả ba đợt trong v0.1.7 (F701 tới F738). Code bắt đầu khi v0.1.6 đã gộp vào main | Anh Trung duyệt trên thẻ quyết định |
| 25/12/2026 | v0.1.7: Cài đặt có danh mục ở bên trái, mỗi tuỳ chọn một dòng, bảng màu thu nhỏ còn ba ô màu, theo mẫu trang Hiển thị của EveBrain | Anh Trung gửi ảnh mẫu, giao diện cũ chiếm nhiều diện tích |
| 25/12/2026 | v0.1.7: ảnh đại diện, tên, nút đăng xuất ở góc phải trên cùng. Bấm vào thì ra menu sửa tên, thay ảnh, đổi mật khẩu, đổi bảng màu, sáng tối. Góc trái dưới cùng chỉ còn mã phiên bản, bản quyền, nút thu gọn menu | Anh Trung yêu cầu |
| 25/12/2026 | v0.1.7: trang Kết nối Model AI trong menu Trợ lý, đủ 13 thẻ, bố trí, cách dùng làm theo EveBrain. Micro mặc định tắt, không có mức "Toàn quyền" | Anh Trung yêu cầu làm giống EveBrain. EveSystem điều khiển thiết bị thật nên việc rủi ro vẫn phải duyệt |
| 25/12/2026 | v0.1.7: thêm thẻ Claude Code, dùng gói Claude của chính người vận hành. Chạy đúng chương trình của Anthropic trong container riêng, tắt sẵn, phải tắt khi cho người khác dùng thử. Dòng ngày 24/12 về việc Claude chỉ dùng được API key không còn áp dụng | Anh Trung chọn trên thẻ quyết định. Chỉ dùng `claude setup-token`, mã được mã hoá, container không giữ mã |
| 25/12/2026 | v0.1.7: thẻ MAIN hết lượt hoặc lỗi khoá trước khi viết chữ nào thì tự chuyển sang thẻ dự phòng, kể cả thẻ tính tiền anh đã bật. Thay cho quy định chỉ dùng một hãng của v0.1.3. Claude từ chối trả lời thì vẫn báo lỗi, không hỏi hãng khác | Theo EveBrain. Trần tiền mỗi tháng tính chung mọi thẻ nên không vượt mức đã đặt. Key cũ chưa dùng thì chuyển sang ở trạng thái tắt |
| 25/12/2026 | v0.1.7: cuộc trò chuyện của từng tài khoản lưu riêng, mã hoá. Xoá thì vào thùng rác 90 ngày, chỉ Super Admin biết, khôi phục được. Super Admin xem, kiểm tra được trò chuyện của tài khoản dưới quyền, mỗi lần xem đều ghi nhật ký | Anh Trung yêu cầu |
| 25/12/2026 | Tạo tài khoản nhân viên, phân quyền theo chức năng, theo địa điểm (F719) làm ở v0.1.8 | Anh Trung chọn ở câu hỏi p07 |
| 25/12/2026 | v0.1.7: khoá mã hoá trò chuyện sinh từ `BAO_SEAL_KEY`, chỉ `web`, `tro-ly`, `khoi-tao` có. Tìm trong trò chuyện bằng cách mở mã trong bộ nhớ, không ghi chữ thường vào chỉ mục Second Brain | Không phải cất thêm khoá. Để chữ thường trong chỉ mục thì mã hoá mất tác dụng |
| 25/12/2026 | v0.1.7: ghi chú lưu từ trò chuyện là trang riêng của tài khoản đó, bấm **Chia sẻ cho mọi người** thì mới thành trang chung. Thiết bị, quy trình, tài liệu vẫn dùng chung | Anh Trung yêu cầu dữ liệu của các tài khoản lưu riêng |
| 25/12/2026 | v0.1.7: cuộc đã chọn một model cụ thể mà model đó mất kết nối thì báo lỗi, không tự chuyển sang hãng khác | Người dùng có thể đã chọn máy trong nhà để dữ liệu không ra Internet |
| 25/12/2026 | v0.1.7: "tài khoản dưới quyền" là tài khoản không phải Super Admin. Super Admin này không xem được trò chuyện của Super Admin khác | Claude hiểu từ yêu cầu của anh Trung, đã báo lại |
| 25/12/2026 | v0.1.7: màn hình giám sát có phiên riêng, không dùng phiên đăng nhập quản trị. Tài khoản chỉ xem ở trạng thái ngừng dùng đối với trang quản trị | Màn hình chạy 24/24 bị người khác dùng cũng không vào được EveSystem. Quay về v0.1.6 thì tài khoản này không đăng nhập được |
| 25/12/2026 | v0.1.7: tắt MFA của tài khoản chỉ xem thì phải giới hạn IP trước, người tắt nhập mã MFA của mình | Anh Trung muốn bật, tắt được, đã đồng ý kèm điều kiện này |
| 25/12/2026 | v0.1.7: nút sửa nhanh chỉ mở chức năng đã có, không tự chạy lệnh. Mở chỗ lỗi chưa tính là đã nhận | Việc đụng tới thiết bị vẫn qua bước xem trước, xác minh, backup |
| 25/12/2026 | v0.1.7: thêm cảnh báo VPN bị ngắt, mức Cảnh báo, sau 2 phút, chỉ với đường hầm từng kết nối trong 7 ngày | Cần có để mở đúng đường hầm đang lỗi. Đường đã bỏ thì không báo |
| 25/12/2026 | v0.1.7: robot Trợ lý Eve thiết kế riêng, màu trắng, xanh dương, không dùng màu đỏ. Bấm vào ra hộp thoại | Anh Trung yêu cầu |
| 25/12/2026 | v0.1.7: nút nhanh của robot chạy không cần AI. Câu hỏi khác đi qua đúng phần Trò chuyện, việc cần đồng ý thì trả lời ở trang Trò chuyện | Một đường duy nhất để che thông tin, xin duyệt, ghi nhật ký |
| 25/12/2026 | v0.1.7: hộp thoại của robot chỉ giữ mã từng dòng trong phiên đăng nhập, số liệu đọc lại mỗi lần mở | Không hiện số cũ, đăng xuất là hết |
| 25/12/2026 | v0.1.7: đọc SNMP có 3 mức Nhanh, Thường, Kiên nhẫn. Kiên nhẫn dài nhất 90 giây | Dài hơn thì không đủ hai lần đọc trong 3 phút để tính lưu lượng, biểu đồ đứt đoạn. Số lần thử lại phải đặt bằng module riêng vì snmp_exporter không nhận qua địa chỉ |
| 25/12/2026 | v0.1.7: AI chỉ đề xuất chu kỳ đọc trong các mức có sẵn, anh bấm Nhận mới áp dụng, có Hoàn tác | AI đoán sai thì cảnh báo không bị trễ quá mức, quay lại được ngay |
| 25/12/2026 | v0.1.7: đo tốc độ bằng `librespeed-cli` 1.0.15 của LibreSpeed, chạy trong container riêng `do-toc-do` | Ookla CLI chỉ cho dùng cá nhân. LibreSpeed là LGPL-3.0, dùng nguyên bản như một chương trình riêng. Container không có mật khẩu, không nối cơ sở dữ liệu, chỉ ra được cổng 443 ngoài Internet |
| 25/12/2026 | v0.1.7: chỉ dùng máy chủ đo có HTTPS, không gửi kết quả cho LibreSpeed, không giữ IP công cộng | Kết quả chỉ để dùng trong công ty |
| 25/12/2026 | v0.1.7: chất lượng Internet lấy theo nơi trả lời tốt nhất trong ba nơi, chỉ hiện, chưa cảnh báo | Một nơi bên ngoài bị lỗi không có nghĩa là công ty mất Internet |
| 25/12/2026 | v0.1.7: lưu lượng lạ so với cùng giờ của 7 ngày trước, lấy số đứng giữa, hoặc của đúng thứ này tuần trước nếu cao hơn | Một ngày bất thường không làm lệch mức thường, việc chạy hằng tuần không bị báo |
| 25/12/2026 | v0.1.7: lưu lượng 10 phút lấy mức mà 8 phần 10 thời gian đều đạt, không lấy trung bình | Tăng rất cao trong 5 phút thì trung bình vẫn gấp nhiều lần, sẽ báo nhầm |
| 25/12/2026 | v0.1.7: mỗi địa điểm chỉ mở một sự cố lưu lượng lạ, cổng gần máy gây ra nhất xếp đầu | Một máy tải nhiều làm mọi cổng trên đường đi cùng tăng, báo từng cổng thì có quá nhiều tin |
| 25/12/2026 | v0.1.7: chỉ Super Admin xem được máy gây ra, bấm được Bình thường | Phần này đọc nhật ký tường lửa, có nơi từng máy truy cập |
| 25/12/2026 | v0.1.7: điền file mẫu Word, Excel bằng lxml 6.2.1 (BSD-3-Clause), thay cho python-docx, openpyxl ghi trong kế hoạch | openpyxl ra bản cuối tháng 6/2024, lưu lại thì làm mất biểu đồ, hình trong file. lxml chỉ sửa đúng ô cần điền, phần còn lại của file giữ nguyên. Còn được bảo trì, bản mới nhất 29/11/2026 |
| 25/12/2026 | v0.1.7: file mẫu chỉ nhận docx, xlsx tới 5 MB, chỉ gồm các phần nằm trong danh sách cho phép. Có macro, file nhúng, liên kết ra ngoài thì từ chối | File mẫu được mở trên máy người quản lý, không để thành đường phát tán mã độc |
| 25/12/2026 | v0.1.7: số tài khoản AD bị khoá lấy qua agent trên DC, chỉ có con số, không có tên. Phần cần mật khẩu vẫn chỉ chạy khi anh bấm Kiểm tra ngay | Không phải giữ mật khẩu AD trong EveSystem |
| 25/12/2026 | v0.1.7: tổng số địa chỉ DHCP của MikroTik đọc từ bản backup cấu hình, nhiều dải thì ghi chung một con số ước tính | SNMP của MikroTik chỉ cho biết tổng số địa chỉ đã cấp |
| 25/12/2026 | v0.1.7: AI viết tóm tắt sự cố chỉ điền vào ô, người viết đọc lại rồi mới lưu | AI có thể viết sai, bản này gửi cho quản lý |
| 25/12/2026 | v0.1.7: điểm đánh giá hệ thống tính bằng quy tắc cố định trong `app/assess`, AI chỉ viết tóm tắt | Cùng dữ liệu thì ra cùng điểm, giải thích được từng điểm. Anh Trung chốt trong yêu cầu đợt 3 |
| 25/12/2026 | v0.1.7: thiếu dữ liệu thì ghi Chưa rõ, không tính là đạt, không cộng vào điểm. Tự khai có hạn 1 năm, riêng thử khôi phục 3 tháng | Không tạo cảm giác an toàn giả |
| 25/12/2026 | v0.1.7: còn mục bắt buộc chưa đạt thì xếp loại cao nhất là Cần cải thiện, dù điểm cao | Điểm trung bình không che được một lỗ hổng nặng |
| 25/12/2026 | v0.1.7: căn cứ đánh giá là TCVN 14423:2026, ISO/IEC 27001:2022, CIS Controls, hướng dẫn của NSA, Cisco. Mục TCVN đã đối chiếu với bản gốc | TCVN 14423:2026 thay TCVN 11930:2017 |
| 25/12/2026 | v0.1.7: bảng vòng đời chỉ có dòng tra được thông báo của hãng, có link nguồn. MikroTik, Synology, Ruijie, UniFi, vài dòng FortiGate chưa có nên ghi Chưa rõ | Không ghi ngày chưa xác minh |
| 25/12/2026 | v0.1.7: đề xuất chỉ nêu thông số tối thiểu kèm công thức, không ghi model, giá | Giá, model thay đổi, người mua điền theo báo giá |
| 25/12/2026 | Gộp v0.1.7 đủ ba đợt vào `main` | Anh Trung nói "gộp đi" sau khi cả ba đợt chạy trên VM |
| 25/12/2026 | 30 chức năng QA đề xuất sau đợt kiểm thử doanh nghiệp giả lập chia làm ba bản v0.1.9, v0.1.10, v0.1.11, bắt đầu sau khi phát hành xong v0.1.8. Danh sách từng bản nằm trong `BACKLOG.md`, là đề xuất của Claude, chốt lại ở bước chốt yêu cầu của từng bản | Anh Trung quyết định để lên lịch xử lý. Không chen vào v0.1.7, v0.1.8 đang làm |
| 25/12/2026 | v0.1.8: làm đủ, chia bốn đợt. Xong đợt nào thì sang đợt sau, xong cả bốn mới gộp vào `main` | Anh Trung chọn |
| 25/12/2026 | v0.1.8: mỗi container có một tài khoản cơ sở dữ liệu, một bộ khoá con của riêng mình. Container chạy nền không giữ `DJANGO_SECRET_KEY` | Một container bị chiếm thì không giả được phiên đăng nhập, không đọc được phần của container khác. Khoá con suy ra từ khoá đang có nên không phải mã hoá lại dữ liệu cũ |
| 25/12/2026 | v0.1.8: chi nhánh được tách ngay trong PostgreSQL (Row Level Security), không chỉ lọc ở trang web | Trang viết sau này quên lọc thì vẫn không lộ dữ liệu của chi nhánh khác |
| 25/12/2026 | v0.1.8: 4 vai trò có sẵn là Admin, IT Helpdesk, IT Support, Thực tập sinh. Super Admin luôn toàn quyền nên không nằm trong bảng phân quyền | Anh Trung chốt khi xem demo |
| 25/12/2026 | v0.1.8: quyền tính theo thứ tự riêng ở một chi nhánh, riêng từng người, rồi tới vai trò. Địa chỉ nào chưa khai quyền thì không ai ngoài Super Admin mở được | Quên khai thì khoá, không phải mở |
| 25/12/2026 | v0.1.8: thư kích hoạt gộp link, tên đăng nhập, mật khẩu tạm. Link dùng một lần, hết hạn sau 24 giờ, lần đầu bắt đặt mật khẩu mới, cài MFA | Anh Trung chọn "Gửi chung một email", dùng App Password Gmail đang có |
| 25/12/2026 | v0.1.8: việc rủi ro có ba mức Không được, Phải xin duyệt, Tự làm. Duyệt một lần chỉ dùng cho đúng việc đó trong 30 phút, không ai duyệt được yêu cầu của chính mình | Người trực vẫn làm được việc gấp, có người thứ hai kiểm tra |
| 25/12/2026 | v0.1.8: mục "Chép file qua phiên" trong demo đổi thành "Chép, dán qua phiên RDP, trang quản trị" | EveSystem chưa có chức năng chép file, chỉ có chép dán nội dung |
| 25/12/2026 | v0.1.8: phiên đăng nhập gắn với địa chỉ IP, loại trình duyệt. Đổi một trong hai thì nhập lại mã MFA, phiên gốc vẫn chạy | Cookie bị chép sang máy khác thì không dùng được |
| 25/12/2026 | v0.1.8: tin cảnh báo đăng nhập lạ, dò mật khẩu chỉ ghi tên thiết bị, địa chỉ xem ở trang sự cố | Nhật ký thiết bị giả mạo được, tin đi qua dịch vụ ngoài |
| 25/12/2026 | v0.1.8: cảnh báo an ninh chỉ đóng khi đã có người nhận | Người lạ thoát ra rồi vẫn phải có người xem lại |
| 25/12/2026 | v0.1.8: kho nhật ký mặc định nhận từ mọi dải IP nội bộ, 500 gói mỗi giây mỗi nguồn, thu hẹp bằng `EVE_LOG_NETS` | Cập nhật xong không mất nhật ký của thiết bị đang gửi |
| 25/12/2026 | v0.1.8: đếm chung số lần đăng nhập sai của một tài khoản từ mọi địa chỉ. Máy đã từng đăng nhập trong 90 ngày thì không bị khoá theo | Chặn được dò mật khẩu từ nhiều máy, người dò không khoá được chính chủ tài khoản |
