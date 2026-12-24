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
| 23/12/2026 | Máy chạy thử: VMware Workstation Pro, Ubuntu 24.04.5, 2 core, 16 GB RAM, 100 GB SSD. Chỉ bật khi làm ứng dụng, bật 24/24 khi chạy thử trên hệ thống thật | Anh Trung cung cấp trong thread lập kế hoạch |
| 23/12/2026 | Màn hình v0.1.0 theo [bản mẫu 16 màn hình](https://claude.ai/artifact/VPa4A7ghQfWySJkESXWEbv) | Anh Trung duyệt trên thẻ quyết định |
| 23/12/2026 | Công nghệ: Django 5.2 LTS, HTMX, PostgreSQL 18, Docker Compose theo [Kế hoạch kỹ thuật v0.1.0](https://claude.ai/artifact/PcmKaCHGWYQPtQAMvsBAhP) | Anh Trung duyệt trên thẻ quyết định. Ít thành phần phải cập nhật, còn vá bảo mật tới 30/04/2028 |
| 23/12/2026 | Backup lưu ở ổ đĩa khác của máy cá nhân, chuyển sang Synology khi chạy thử trên hệ thống thật | Anh Trung duyệt trên thẻ quyết định |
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
