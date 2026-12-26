# Trạng thái dự án EveSystem

Cập nhật: 26/12/2026

- Phiên bản mới nhất trên `main`: v0.1.8 ngày 26/12/2026, [tag v0.1.8](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.8). VM đang chạy v0.1.8 (092c6f3).
- Phiên bản trước: [tag v0.1.7](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.7), [tag v0.1.6](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.6), [tag v0.1.5](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.5), [tag v0.1.4](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.4), [tag v0.1.3](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.3), [tag v0.1.2](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.2), [tag v0.1.1](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.1)
- Giai đoạn hiện tại: v0.1.8 đã gộp vào `main`, chạy trên VM từ 09:52 ngày 26/12/2026, chờ anh Trung nghiệm thu tổng thể.
- Nơi theo dõi chính: [Bảng tiến độ EveSystem](https://claude.ai/artifact/NK4hQdJcV4nsMdLtjVuFUZ)

## Đã xong

- Nghiên cứu, đánh giá ý tưởng (BA).
- Anh Trung đã trả lời đủ 17 câu trên [trang câu hỏi làm rõ](https://claude.ai/artifact/1dmjZZDMtuTps3QnbRx8bX).
- Anh Trung đã chốt [Yêu cầu EveSystem v0.1.0](https://claude.ai/artifact/8zm8EJ8zZi71Sa4cADQHEs).
- Developer đã xong [Kế hoạch kỹ thuật v0.1.0](https://claude.ai/artifact/PcmKaCHGWYQPtQAMvsBAhP).
- Developer đã xong [bản mẫu 16 màn hình](https://claude.ai/artifact/VPa4A7ghQfWySJkESXWEbv).
- Anh Trung đã duyệt màn hình, công nghệ, nơi lưu backup, nhánh GitHub.
- Phần 1 trên 8 phần code: khung ứng dụng, Docker Compose, backup có mã hoá, kiểm tra tự động trên GitHub.
- Phần 2 trên 8: đăng nhập có MFA, mã dự phòng, tạm khoá, đổi mật khẩu, nhật ký kiểm toán kèm tải Excel (F01, F12).
- Phần 3 trên 8: địa điểm, thiết bị, bộ lọc, nhập Excel có xem trước (F02, F03, F04). Bộ lọc địa điểm cho báo cáo thuộc phần 7.
- Phần 4 trên 8: sổ việc, ghi nhanh, ghi bổ sung, ảnh, tra cứu, lịch sử việc của thiết bị (F05, F09, F10).
- Phần 5 trên 8: quy trình theo từng bản, 5 mẫu có sẵn, checklist trong việc, kế hoạch định kỳ tự tạo việc (F06, F07).
- Phần 6 trên 8: ngày hết hạn, gia hạn, trang Hôm nay (F08).
- Phần 7 trên 8: báo cáo tháng có lọc địa điểm, tải PDF, Excel (F11).
- Phần 8 trên 8: khôi phục, thử khôi phục, trạng thái backup, chọn giao diện, tài liệu hướng dẫn (F13).
- EveSystem đã chạy trên VM bằng bản đủ 8 phần, tự chạy lại sau khi khởi động lại VM, nhật ký ghi đúng IP khi VMware dùng NAT.
- QA, Security đã kiểm thử bản a80968f, xem [Báo cáo kiểm thử EveSystem v0.1.0](https://claude.ai/artifact/4Wh7TGPDExFuivb3Td6WXp).
- Developer đã sửa 25 trên 26 mục, QA cùng Security đã kiểm tra lại từng mục, đều đạt.
- VM đã cập nhật lên bản 950f303, kho backup nằm ở ổ đĩa khác, tự gắn lại sau khi khởi động VM.
- Anh Trung đã đăng nhập lại bằng MFA ở bản mới, thử khôi phục ở bản mới đạt. Phần đối chiếu ảnh chưa thử được vì VM chưa có dữ liệu.
- Bảng tiến độ có biểu đồ phần trăm, mỗi phiên bản là một tab, có mục tạm hoãn, không làm.
- Anh Trung đã gắn tag `v0.1.0`, trỏ vào bản đã nghiệm thu (5e39ca9).
- Thêm thông tin bản quyền: [LICENSE](LICENSE), [SECURITY.md](SECURITY.md), [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
- Từ v0.1.1, GitHub tự gắn tag khi gộp vào `main`, số phiên bản lấy từ mục đầu tiên của CHANGELOG.md.

## Đang chờ anh Trung

- v0.1.7: [Kế hoạch kỹ thuật](https://claude.ai/artifact/BQY5bBM3pxQ97TLSEi7vwU) đã duyệt 25/12/2026. Mẫu Word, Excel, số liệu UPS còn cần file mẫu báo cáo của công ty, model UPS.
- v0.1.1 không còn việc chờ anh.
- v0.1.2: cất khoá mở kho mật khẩu ở ngoài VM trước khi nhập mật khẩu thiết bị, dùng thử khi tiện.
- v0.1.3: dùng thử khi tiện, đăng nhập ChatGPT để chấm model thật.
- v0.1.4: dùng thử khi tiện, khai tài khoản Backup khi thêm thiết bị mạng, đặt mật khẩu cứu hộ, nối Synology, Google Drive.

## v0.1.1 Giám sát, cảnh báo

- Giai đoạn: đã nghiệm thu ngày 24/12/2026. Anh Trung duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/DN5ALhLdhEaGgR87SXkYW7), [13 màn hình](https://claude.ai/artifact/48tpRKMpntW8iCJvWpGUxB) ngày 24/12/2026.
- VM đang chạy v0.1.1 đủ 10 phần, đã có các bản sửa lỗi của QA, Security.
- QA, Security xong ngày 24/12/2026 trên hệ thống giả lập, xem [Báo cáo kiểm thử EveSystem v0.1.1](https://claude.ai/artifact/RJjpzQ7H56MmebUJoVkT8X). 19 trên 19 chức năng đạt, không còn lỗi Critical, High, Medium.
- Phần 1 trên 10: khung thu số liệu, container Prometheus, snmp_exporter, blackbox_exporter, `canh-bao` (F16).
- Phần 2 trên 10: khai báo giám sát, mật khẩu SNMP có mã hoá, nút Thử kết nối (F14, F15).
- Phần 3 trên 10: đọc số liệu MikroTik, FortiGate, Windows Server, ESXi, Synology (F17). Đã thử với thiết bị giả lập, chưa thử trên thiết bị thật.
- Phần 4 trên 10: biểu đồ trên trang thiết bị, trang Tổng quan có kéo thả (F18, F19).
- Phần 5 trên 10: phát hiện sự cố, gộp tin, nhắc lại, ngưỡng riêng từng thiết bị (F21, F22).
- Phần 6 trên 10: gửi tin qua Zalo Bot, Telegram, Gmail, báo khi chính EveSystem ngừng chạy (F23, F27). Đã thử với máy chủ giả lập, chưa thử với Zalo, Gmail, Healthchecks.io thật.
- Phần 7 trên 10: tin sáng, giờ bảo trì, tự tạo việc từ sự cố, cảnh báo khi tài khoản bị khoá (F24, F25, F26, F29).
- Phần 8 trên 10: theo dõi kết quả backup của Active Backup for Business, tìm không dấu, tự đọc ngày hết hạn SSL (F30, F32). Đã thử với tin giả lập, chưa thử với NAS thật.
- Phần 9 trên 10: đọc số liệu Cisco, Ruijie, UniFi, Aruba, Dell iDRAC, bộ cài agent cho Linux (F17). Đã thử với thiết bị giả lập, agent Linux cài thật trên Ubuntu 24.04 trong sandbox, chưa thử trên thiết bị thật.
- Đã có [trang 17 câu hỏi làm rõ v0.1.1](https://claude.ai/artifact/Ln8QxSY1T1oJyE2ayg4EkH), kèm bảng ngưỡng cảnh báo mặc định.
- Anh Trung đã trả lời đủ ngày 23/12/2026. BA đã viết [yêu cầu v0.1.1](https://claude.ai/artifact/GrA9mssbDPsU1ALpo7NKDw), 19 chức năng F14 tới F32. Anh Trung chốt ngày 23/12/2026.
- Đã làm ngay theo yêu cầu của anh Trung: VM chuyển sang múi giờ Việt Nam, trang quản trị có đồng hồ giờ Việt Nam (nhánh `feature/13-dong-ho`, gộp vào `dev/v0.1.1`).
- Đã thử trong môi trường giả lập: đọc SNMPv3, agent chỉ nhận đúng chứng chỉ, báo mất kết nối sau 77 tới 89 giây, dashboard kéo thả với chính sách bảo mật hiện tại, tìm không dấu.
- Phần 10 trên 10: dự báo ngày đầy ổ đĩa, cảnh báo thiết bị khởi động lại, số liệu sự cố, backup trong báo cáo tháng, gửi báo cáo qua email (F20, F28, F31). Đã thử với số liệu giả lập 90 ngày, máy chủ email giả lập.
- Code đủ 10 phần.
- Chưa kiểm chứng trên thiết bị thật: số liệu từng hãng, windows_exporter kèm mTLS, Zalo Bot, Gmail, Healthchecks.io, webhook của Synology.
- Phải thử cùng anh Trung trên NAS thật, khoảng 15 phút: webhook của DSM có sự kiện của Active Backup for Business hay không, câu chữ ra sao, có nhận chứng chỉ nội bộ của EveSystem hay không.
- Đã chốt đưa vào v0.1.1: tìm kiếm không dấu, cảnh báo khi đăng nhập sai nhiều lần, báo khi chính EveSystem ngừng chạy.
- Nhánh phát triển: `dev/v0.1.1`, tách từ `main`.

## v0.1.3 Tự động hoá, bảo mật

- Anh Trung chốt [yêu cầu v0.1.3](https://claude.ai/artifact/XBGUf19i2kaavWKhUXYXSS). Ngày 24/12/2026 anh xác nhận phần thêm (F426, F427), duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/KRwDTteGqZaYffTKJuz2eh), [17 màn hình](https://claude.ai/artifact/Co7nsrmEnmjN2BrRwkTvgq).
- Các phần đã làm:
  - Lớp che thông tin trước khi gửi AI (F409, `app/masking`).
  - Phần lõi Second Brain (F426, `app/brain`): tìm, trang tự viết, trang tự sinh, tài liệu, xuất Markdown. Trang tự sinh gồm cả sơ đồ, dải IP, VLAN, cấu hình đã ẩn mật khẩu.
  - AI gợi ý bố trí sơ đồ (F425, `app/diagram/advice.py`): gợi ý vẽ bằng nét đứt, nhận từng mục, hoàn tác được. Mới thử với câu trả lời mẫu, chưa hỏi model thật.
  - Thư viện kịch bản, phân mức lệnh (F401, F402, F419, `app/playbooks`): soạn, duyệt bằng MFA, xem thử, mười kịch bản có sẵn.
  - Bộ chạy lệnh (F403 tới F408, F420, `app/runs`, container `chay-lenh`): cấp quyền bằng MFA, xem lệnh rồi duyệt, sao lưu trước, đọc lại sau, hoàn tác, dừng khẩn cấp, chạy theo lịch, lịch sử không sửa được. Đã chạy qua cả hệ thống với RouterOS 7.24.8 ảo, Debian 13: từng kịch bản, hoàn tác, dừng giữa chừng, lệnh cắt mất đường quản trị.
  - Kiểm tra Active Directory qua JEA, gợi ý tài khoản DC, mở khoá người dùng (F415, F424, `app/directory`): mật khẩu nhập mỗi lần, tài khoản quản trị bị từ chối cả hai phía. Mới thử với DC giả, giới hạn lệnh JEA đã thử bằng PowerShell 7 trên Linux. Phần mở khoá khoá tới khi có hồ sơ thử.
  - Nhật ký tập trung (F418, `app/logs`, container `nhat-ky`): nhận syslog TCP, UDP, tìm theo thiết bị, thời gian, mức, chữ. Tìm trong 1 triệu dòng chậm nhất 0,32 giây.
  - Phạm vi được quét, danh sách phát hiện, theo dõi bản vá (F412, F416, F417, `app/security`).
  - Quét thường bằng nmap (F413, `app/scans`, thư mục, container `bo-quet`): 24 loại điểm yếu, tự quét theo tuần, theo tháng, dừng giữa chừng, công tắc tắt. Đã thử trên máy cố ý yếu, bắt gói tin xác nhận không gói nào ra ngoài dải.
  - Quét sâu bằng Greenbone trên VM riêng (F413): chọn theo từng dải, chỉ chạy phép kiểm tra loại thu thập thông tin, bộ cài VM ở `docker/greenbone`. Đã quét một máy cố ý yếu bằng gvmd 26.34 thật (image của bên thứ ba, vì máy thử không tải được image chính thức).
  - Kiểm tra cấu hình (F414, `app/hardening`): 108 quy tắc cho FortiGate, MikroTik, Cisco, Aruba, Ruijie, Linux, Windows Server, ESXi, chạy sau mỗi lần đọc cấu hình. Synology, QNAP có 19 câu tự kiểm tra. MikroTik đã thử với RouterOS 7.24.8 ảo, Linux với Ubuntu, Debian, ESXi với máy giả lập vSphere.
  - Trợ lý AI (F410, F411, F421, F423, `app/assistant`, `app/gateway`): đăng nhập ChatGPT bằng mã ngắn, API key của OpenAI, Claude, DeepSeek, Ollama trong mạng nội bộ, xem bản đã che rồi mới gửi, bảy việc của AI, trần tiền, nút tắt. Thêm container `tro-ly`, `cong-ai`. Có bộ chấm 20 tình huống, lệnh `cham_ai`.
  - Trò chuyện (F427, `app/chat`): 12 công cụ theo bảng mức quyền, xem bản đã che từng trang, Hoàn tác, chế độ lập kế hoạch, gửi ảnh đã bôi kín, mở từ mọi trang. Có bộ chấm 30 câu, lệnh `cham_tro_chuyen`. Lệnh chỉ xem tự chạy khi phiên cấp quyền đang mở, kết quả phải xem bản đã che trước khi gửi AI. Lệnh thay đổi luôn chờ duyệt.
- Chưa thử: tải thật từ `www.cisa.gov`, `endoflife.date` (đã thử bằng dữ liệu thật lấy từ kho GitHub chính thức của hai nơi đó), lệnh mẫu của FortiGate, Cisco, Ruijie, Aruba, Windows trên thiết bị thật.
- `cong-ai`, `gui-tin` tự chặn đường tới mạng nội bộ bằng `app/fence.py`, `nhat-ky` không mở được kết nối ra. Đã thử thật trên hệ thống chạy thử. Dùng Ollama thì phải khai `EVE_OLLAMA` trong `.env`.
- Trợ lý AI mới chạy với máy giả lập của các hãng, chưa hỏi OpenAI, Claude, DeepSeek, Ollama thật. Chờ anh Trung đăng nhập ChatGPT thật lần đầu, sau đó chạy `cham_ai`, `cham_tro_chuyen` để chấm model.
- Chưa thử quét trên thiết bị thật: thời gian quét một dải thật, phản ứng của thiết bị mạng, của IPS. Phép kiểm tra RDP, MS17-010, Smart Install, VNC, MongoDB, Docker mới thử bằng dữ liệu mẫu.
- Kiểm tra cấu hình chưa thử: FortiGate, Cisco, Aruba, Ruijie, Windows Server, ESXi thật. Các hãng này mới chạy với cấu hình mẫu viết theo tài liệu.
- Quét sâu chưa thử: file Compose chính thức của Greenbone, nhiều máy cùng lúc, thiết bị thật.
- Đã thử trên máy thử: từ v0.1.2 có sẵn thiết bị, mật khẩu trong kho lên v0.1.3 rồi quay về v0.1.2, dữ liệu còn nguyên cả hai chiều.
- Đã lấy v0.1.2 từ `main` (bản 0a6abc1) vào nhánh này: duyệt kịch bản, sửa phạm vi quét, khai báo Greenbone, xuất Second Brain nay dùng được Face ID, vân tay.
- Chạy lệnh chưa thử: FortiGate, Cisco, Ruijie, Aruba, Windows, MikroTik thật. Các hãng ngoài MikroTik, Linux đang khoá phần thay đổi.
- Active Directory chưa thử: Windows Server thật (tài khoản ảo, WinRM HTTPS, quyền trên OU, đọc trạng thái đồng bộ), domain đã tắt NTLM.
- Giới hạn đã biết: tìm mật khẩu trong chữ tự do dựa trên quy tắc, có thể sót kiểu viết lạ như `root/calvin`. Vì vậy trước khi gửi AI vẫn phải có bước xem bản đã che. Chưa thử với cấu hình thật của FortiGate, Cisco, Ruijie, Aruba.
- Viết xong toàn bộ chức năng F401 tới F427. QA, Security xong ngày 24/12/2026 trên hệ thống giả lập, tìm được 2 lỗi, đã sửa, kiểm tra lại đạt, xem [Báo cáo kiểm thử EveSystem v0.1.3](https://claude.ai/artifact/HGvSZof5Cjgyp6Z1ytP36W). Lên VM ngày 24/12/2026: đủ 18 container, dữ liệu giữ nguyên. Gộp vào `main` cùng ngày theo yêu cầu của anh Trung, kèm phần bản quyền.

## v0.1.4 Sửa lỗi, bổ sung chức năng

- Anh Trung chốt [yêu cầu F501 tới F515](https://claude.ai/artifact/K1Fsrbn7N2GToF1KpGqmCk), báo bắt đầu ngày 24/12/2026. [Kế hoạch kỹ thuật](https://claude.ai/artifact/Y5w9ovpntNZJrRR6iUGrE5), [danh sách việc](https://claude.ai/artifact/7mQwUk9mgEdW2iFi8QcsTe).
- Đợt 1 (F501, F504, F508, `app/connect/gate.py`, `app/configs`): backup trước, sau mỗi phiên, mở khẩn cấp, trang Backup thiết bị, ghim, tải bằng MFA.
- Đợt 2 (F502, F503, F505, F506, `app/journal`, container `theo-doi`): nghe nhật ký để backup khi sửa thẳng, nhật ký thay đổi, hỏi lý do.
- Đợt 3 (F507, F512 tới F514, `app/rescue`, container `chep-nas`, `chep-drive`): file khôi phục nguyên thiết bị, bản cứu hộ 7z, chép ra Synology, Google Drive.
- Đợt 4 (F509 tới F511, `app/rollback`, `app/connect/safe_mode.py`): hoàn tác, Safe Mode, khôi phục nguyên thiết bị trên MikroTik.
- Đợt 5 (F515, `app/connect/web.py`, container `trinh-duyet`): mở trang quản trị của thiết bị trong EveSystem.
- Đã thử thật với MikroTik CHR 7.24.8 ảo: backup khi mở phiên, khi đăng nhập thẳng, hoàn tác 11 giây, khôi phục nguyên thiết bị 56 giây, Safe Mode khi mất kết nối, WebFig qua HTTPS, HTTP.
- Chưa thử: FortiGate, Cisco, Aruba, Ruijie thật, Synology, Google Drive thật (mới thử với máy chủ giả lập), Winbox thật.
- QA, Security xong ngày 25/12/2026 trên hệ thống giả lập: 15 trên 15 chức năng đạt, 5 lỗi mới, 2 lỗi tồn từ v0.1.1, đã sửa hết, xem [Báo cáo kiểm thử EveSystem v0.1.4](https://claude.ai/artifact/Wm6MBtVF9g71xHsLS5YQyA).
- Kiểm thử độc lập hai vòng theo yêu cầu của anh Trung: 8 lỗi (1 Medium, 7 Low), đã sửa, kiểm tra lại đạt, xem [Báo cáo kiểm thử độc lập](https://claude.ai/artifact/HXuhCKYBHFFBJvRLWMdZzj).
- Đã thử trên máy thử: từ v0.1.3 có sẵn thiết bị, mật khẩu trong kho lên v0.1.4 rồi quay về v0.1.3, dữ liệu còn nguyên cả hai chiều.
- Lên VM ngày 25/12/2026: đủ 22 container, dữ liệu giữ nguyên, trang web ngừng khoảng 26 giây. Gộp vào `main` cùng ngày.

## v0.1.5 Nghiệm thu tổng thể

- Anh Trung báo bắt đầu ngày 25/12/2026. Không thêm chức năng mới.
- Tối ưu: đo 145 trang với dữ liệu lớn, sửa 5 trang chậm nhất, tổng thời gian dựng trang giảm 20%, số truy vấn giảm từ 2.325 còn 2.078.
- Kiểm thử lại toàn bộ: 1.269 bài tự động đạt, 39 trên 39 bước chạy thử cả hệ thống đạt (có khôi phục trên máy trống), 140 trang mở bằng trình duyệt trên máy tính, điện thoại không có lỗi, 30 luồng thêm, sửa đạt.
- Bảo mật theo OWASP Top 10: rà quyền 347 địa chỉ với người chưa đăng nhập, tài khoản thường; quét mã nguồn bằng bandit; quét hệ thống đang chạy bằng OWASP ZAP (166 địa chỉ, không có mục trượt); rà cấu hình 22 container; rà mọi thao tác cần xác minh lại.
- Thư viện, image: mọi thư viện Python, image đã ở bản mới nhất của dòng đang dùng, nâng psycopg 3.3.11. Django giữ dòng 5.2 LTS, Prometheus giữ dòng 3.13.
- Tìm được 6 lỗi Low, đã sửa, kiểm tra lại đạt, xem bảng "Lỗi đã đóng của v0.1.5", [Báo cáo kiểm thử EveSystem v0.1.5](https://claude.ai/artifact/PL44pKk6b93cDHkbNTHPHG).
- Bản nháp chờ anh Trung duyệt: [Kế hoạch chuyển sang hệ thống thật](https://claude.ai/artifact/8WwbN9m378JDEUJ5BFGgCb), [Thoả thuận dùng thử](https://claude.ai/artifact/HVxRpj34FZkcVKe1tETRw6).
- Chưa làm được trong môi trường thử: cài Greenbone chính thức (không tải được image), khôi phục trên một VM thật khác. Hai việc này cần máy của anh Trung.

## v0.1.6 Thiết kế lại giao diện

- Anh Trung chốt phạm vi "Giao diện, tiện ích trước", duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/YSHeGPNGzXiozDJnEc7XMi) ngày 25/12/2026. 26 mục F601 tới F626.
- Đợt 1: 6 bảng màu, nền sáng, nền tối, tự đổi theo giờ Việt Nam, bộ icon, menu theo việc, thu nhỏ menu.
- Đợt 2: trang Tổng quan mới, ô Cảnh báo, bảng cảnh báo, hộp tự hiện ở mọi trang, đường kết nối, bố cục mẫu.
- Đợt 3: danh sách thiết bị, cổng switch, sơ đồ, tủ rack, sự cố, tìm nhanh Ctrl + K, bàn giao ca, âm báo.
- Đợt 4: ô tóm tắt đầu trang, trang trống, biểu đồ nhật ký, hộp hỏi lại, email, PDF.
- Đợt 5: QA, Security, tài liệu.
- Tương phản: đo trên 43 trang ở 1440 px, 390 px với 6 bảng màu, nền sáng, nền tối. Không tràn ngang, không có màu hồng, tím.
- Quyền xem: mở mọi đường dẫn bằng Super Admin (325 trang) cùng tài khoản thường (217 trang), tìm được 1 lỗi Low, đã sửa.
- Bảo mật theo OWASP Top 10 cho phần mới: quyền xem, CSRF, chèn mã script qua tên thiết bị, địa điểm, sự cố, việc, thời hạn phiên. Không tìm được lỗi. Không thêm thư viện, không nới Content-Security-Policy.
- Tốc độ so với v0.1.5 trên cùng dữ liệu: tổng thời gian dựng 184 trang tăng khoảng 9%, mỗi trang vẫn dưới khoảng 60 ms.
- 1.381 bài kiểm thử tự động đạt, OWASP ZAP quét 585 địa chỉ không có mục trượt. Xem [Báo cáo kiểm thử EveSystem v0.1.6](https://claude.ai/artifact/5Eo4pSjavjFV8Yc1UXLMGa).
- Chạy thử cả hệ thống: 39 trên 39 bước đạt. Nâng cấp từ v0.1.5 rồi quay về giữ đủ dữ liệu.
- Nghiệm thu tổng thể chuyển sang v0.1.8 theo yêu cầu của anh Trung.

## v0.1.7 Màn hình giám sát, chức năng bổ sung

- Anh Trung duyệt cả ba đợt của [kế hoạch kỹ thuật](https://claude.ai/artifact/BQY5bBM3pxQ97TLSEi7vwU) ngày 25/12/2026. Cả ba đợt đạt, gộp vào `main` cùng ngày.
- Đợt 1 (F701 tới F718, F720) đã code xong trên nhánh `claude/project-thread-dqkdf2`, đang chạy trên VM. F719 (tài khoản nhân viên, phân quyền) chuyển sang v0.1.8.
- QA đợt 1: màn hình giả lập mở liền 24 giờ không lỗi, bộ nhớ không tăng. Với 100 thiết bị SNMP giả lập, 4 cửa sổ màn hình trong 5 phút, 232 lượt tải không lỗi, 95% dưới 218 ms, cả hệ thống dùng khoảng 29% một nhân CPU, 2,1 GB RAM.
- Nâng cấp từ v0.1.6, quay về v0.1.6, nâng cấp lại: đủ dữ liệu, không trang nào lỗi.
- Security đợt 1 tìm được 3 lỗi Low, đã sửa, kiểm tra lại đạt.
- Đợt 2 (F721 tới F727) đã code xong, đang chạy trên VM: UPS, Active Directory, DHCP, tóm tắt sự cố, mẫu báo cáo của công ty, gom vào báo cáo tháng.
- QA đợt 2: nâng cấp từ đợt 1, quay về đợt 1, lên lại đều mở được trang, đủ dữ liệu. Security đợt 2 tìm được 1 lỗi Medium, 2 lỗi Low, đã sửa.
- Đợt 3 (F731 tới F738) đã code xong, đang chạy trên VM: chấm 31 tiêu chí, phiếu nhu cầu, bảng vòng đời, ba phương án, sơ đồ đề xuất, lộ trình tạo việc, xuất Word, Excel, PDF, tự chấm lại.
- QA đợt 3: 1.760 bài thử tự động, địa điểm 301 thiết bị mở trong khoảng 1 giây, nâng cấp từ đợt 2, quay về, lên lại đều đủ dữ liệu. Tìm được 3 lỗi, đã sửa. Security đợt 3 không tìm thấy lỗi mới.
- Đợt 3 chưa chấm trên số liệu thật của công ty, cần khai sơ đồ, thiết bị trước.
- Đợt 2 chưa thử được trên thiết bị thật: UPS, DHCP Server, Domain Controller, bộ cài agent Windows bản mới.
- Chưa thử được trong môi trường giả lập: Edge kiosk trên hai màn hình thật, trình duyệt Smart TV, speed test với gói cước thật, forward traffic của FortiGate thật, đăng nhập Claude Code, ChatGPT thật.

## v0.1.8 Bổ sung, nghiệm thu tổng thể

- Anh Trung chọn làm đủ, chia bốn đợt, duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/VbC2QhHqroCg8KaakUP9ke) ngày 25/12/2026.
- Đợt 1: mỗi container có tài khoản cơ sở dữ liệu, khoá mã hoá riêng.
- Đợt 2 (F719): tài khoản nhân viên, vai trò, quyền riêng, chi nhánh, xin duyệt việc rủi ro, phiên gắn với máy.
- Đợt 3: cảnh báo đăng nhập từ máy lạ, dò mật khẩu, nguồn nhật ký lạ, cổng gần đầy, nhiều lỗi; mức quan trọng của từng thiết bị.
- Đợt 4: sửa các lỗi còn lại của hai đợt kiểm thử giả lập, giới hạn RAM, số tiến trình, tài liệu.
- Nâng cấp từ v0.1.7 rồi quay về giữ đủ dữ liệu.
- [Báo cáo kiểm thử v0.1.8](https://claude.ai/artifact/2dezU9cP2QMgfYtL3m7tsG).
- Chưa thử được trong môi trường giả lập: email kích hoạt qua Gmail thật, nhật ký của FortiGate, Cisco, Ruijie, Aruba thật, băng thông của cổng thật.

## Bước tiếp theo

1. v0.1.8: anh Trung nghiệm thu tổng thể, chỉnh các điểm cấu hình VM.
2. Sau nghiệm thu: thử trên thiết bị thật theo các mục "Sau nghiệm thu tổng thể" của BACKLOG.md.

## v0.1.2 Sơ đồ, kết nối nhanh

- Giai đoạn: QA, Security đã kiểm tra lại đạt, gộp vào `main` ngày 24/12/2026 theo yêu cầu của anh Trung. Anh Trung duyệt kế hoạch kỹ thuật, 15 màn hình cùng ngày.
- Đủ 10 phần code, đã gộp vào `dev/v0.1.2`. QA, Security tìm được 4 lỗi mức Low, đã sửa hết, không có lỗi Critical, High, Medium.
- Phần 1 (F42): tủ rack, vị trí U, mã tài sản, người giữ, module gắn kèm. Đã gộp vào `dev/v0.1.2`, GitHub kiểm tra đạt.
- Phần 2 (F34): dải IP, VLAN, IP đã dùng, IP trống, nhập xuất Excel, chặn trùng IP. Tự kiểm thử đạt.
- Phần 3 (F37): vật tư theo số lượng, phiếu nhập xuất, kiểm kê, báo sắp hết, biên bản bàn giao PDF. Tự kiểm thử đạt.
- Phần 4 (F36): in tem QR nhiều khổ, quét mở hồ sơ thiết bị. Tự kiểm thử đạt, chưa in thử ra nhãn giấy.
- Phần 5 (F33): 5 loại sơ đồ, đường nối khai tay hoặc LLDP gợi ý, kiểm tra theo quy tắc, xuất PNG, PDF. Tự kiểm thử đạt, 100 thiết bị mở khoảng 0,7 giây trong môi trường thử. LLDP mới thử với thiết bị giả lập.
- Phần 6 (F43): đăng ký, gỡ từng máy, xác minh bằng Face ID, vân tay, Windows Hello thay mã 6 số, tin báo khi có máy mới, tải chứng chỉ gốc, tài liệu chuyển sang `eve.internal`. Tự kiểm thử đạt với bộ xác thực giả lập, chưa thử trên điện thoại thật. VM vẫn mở bằng IP, chờ anh thêm bản ghi DNS.
- Phần 7 (F38): kho mật khẩu OpenBao tự mở khoá, tài khoản EveSystem dùng trên từng thiết bị, mật khẩu SNMP tự chuyển vào kho, Super Admin xem lại có lý do, tin báo, kho đi cùng backup, khôi phục được sang máy mới. Tự kiểm thử đạt trên hệ thống giả lập, chưa lên VM.
- Phần 8 (F39, phần SSH): mở SSH trong trình duyệt, xác nhận khoá máy chủ, hỏi MFA theo hiệu lực 15 phút, bản ghi mã hoá giữ 90 ngày, tự ngắt, ngắt mọi phiên, ghi chú vào Sổ việc. Đã thử với OpenSSH trên Debian, MikroTik CHR 7.24.8 ảo, thiết bị giả đời cũ chỉ có SHA-1. Chưa thử với FortiGate, Cisco, Aruba, Ruijie, UniFi thật.
- Phần 9 (F40, F44, F41): sao lưu cấu hình mỗi đêm, trước và sau thay đổi, so sánh có che bí mật, so IP với bảng ARP, phiếu thay đổi 5 bước. Đã thử với MikroTik CHR 7.24.8 ảo, OpenSSH trên Debian, thiết bị giả. Lệnh của FortiGate, Cisco, Aruba, Ruijie viết theo tài liệu, chưa thử với thiết bị thật.
- Phần 10 (F39, phần Remote Desktop): mở Windows Server trong trình duyệt bằng IronRDP, container `cong` tự đăng nhập NLA nên mật khẩu không xuống trình duyệt, xác nhận chứng chỉ, tự ngắt như SSH. Đã lên hình, gõ phím được với FreeRDP có NLA. Chưa thử: Windows Server thật, bộ nhớ tạm từ máy chủ về, gõ tiếng Việt bằng Unikey.
- Đã làm theo yêu cầu riêng ngày 24/12/2026 (F45): menu mới, icon Cài đặt, nút thu gọn menu, ảnh đại diện, mã phiên bản ở góc dưới. Đã qua QA, Security cùng cả bản.
- VM chạy bản ff7f3b5 từ ngày 24/12/2026, đủ 10 phần. Chưa thử SSH, Remote Desktop trên VM vì chưa khai báo thiết bị.
- [Báo cáo kiểm thử EveSystem v0.1.2](https://claude.ai/artifact/Sf1nQD8R4dhFCThUn7k6uV).
- Anh Trung đã trả lời [19 câu hỏi làm rõ](https://claude.ai/artifact/XrHTAHwJV8tToS98vnbart), chốt [yêu cầu v0.1.2](https://claude.ai/artifact/5NBFi6RZBWmU8qHC8MG5Rs) ngày 24/12/2026, 11 chức năng.
- Ticket kèm SLA tạm dừng theo yêu cầu của anh Trung.
- Developer đã xong [kế hoạch kỹ thuật v0.1.2](https://claude.ai/artifact/MJeSZxRCLJitSospNzYhvU), [bản mẫu 15 màn hình](https://claude.ai/artifact/W4WT8W4A6EbjMR5T5jvpmY).
- Đã thử trong môi trường riêng: OpenBao, quyền đọc kho ngắn hạn, SSH qua trình duyệt, Face ID bằng bộ xác thực giả lập, tem QR.
- Chưa chứng minh được: RDP với Windows Server thật, SSH với FortiGate, Cisco, Aruba, Ruijie, Face ID trên điện thoại thật.
- Đã thử thêm ngày 24/12/2026: guacd nhánh 1.6.1 và IronRDP (qua Devolutions Gateway) đều mở được máy giả lập có NLA; guacd 1.6.0 bỏ phần RDP thì SSH chạy được. guacd 1.6.1 chưa phát hành (kiểm tra 24/12/2026) nên dùng IronRDP theo kế hoạch đã duyệt.
- Nhánh phát triển: `dev/v0.1.2`, đã tách sau khi v0.1.1 nghiệm thu.

## Cần theo dõi

- Lỗ hổng của thành phần bên thứ ba đang chờ bản vá được theo dõi riêng. Có bản mới thì nâng cấp, bỏ dòng bỏ qua tương ứng.
- Phiên bản đã chốt thêm: Caddy 2.11.9, restic 0.20.0.

## Lỗi còn mở

Lỗi bảo mật chưa sửa không ghi ở đây, chỉ công bố sau khi đã sửa. Cách báo lỗ hổng xem ở [SECURITY.md](SECURITY.md).

| Mã | Mức | Lỗi | Xử lý |
| --- | --- | --- | --- |
| SEC-33 | Low | Bộ cài agent Windows | Đã sửa, chờ thử trên Windows Server thật |
| QA-59 | Low | Trang IP, VLAN: danh sách đọc từ bảng ARP có khoảng trống lớn giữa các dòng | Sửa ở v0.1.9 |
| QA-100 | Low | Trang Cổng switch: cổng vừa tắt vẫn ghi Đang nối khoảng 4 phút | Sửa ở v0.1.9 |

## Lỗi đã đóng của v0.1.8

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-46 | Low | Bước kiểm nơi chép của `scripts/chay-thu.sh` lúc đạt lúc trượt: `find` nối vào `grep -q` bị ngắt sớm | Đạt 26/12/2026: dựng thử cả hệ thống 44 bước |
| QA-47 | Low | Chân trang ghi sai phiên bản | Đạt 26/12/2026: xem trên trình duyệt |
| QA-52 | Low | Vòng CPU của thiết bị mất kết nối tô kín trên sơ đồ mạng | Đạt 26/12/2026: xem trên trình duyệt |
| QA-53 | Low | Ô Internet, VPN hiện độ trễ tới gateway thay vì ra Internet | Đạt 26/12/2026: xem trên trình duyệt |
| QA-54 | Low | Hai tường lửa chạy HA cùng báo một đường VPN thành hai cảnh báo | Đạt 26/12/2026: phòng thử giả lập, tình huống B3 |
| QA-55 | Low | Ô Giao cho kiểm chi nhánh trước khi lấy địa điểm của thiết bị | Đạt 26/12/2026: bài thử tự động |
| QA-56 | Low | Gửi trang ảnh của Trò chuyện không kèm dữ liệu thì máy chủ báo lỗi 500 | Đạt 26/12/2026: bài thử tự động |
| QA-57 | Low | Tên địa điểm gõ không dấu không được che trước khi gửi AI | Đạt 26/12/2026: bài thử tự động |
| QA-58 | Low | Phát hiện của sản phẩm nhận nhầm trước đây còn nằm ở Cần xử lý | Đạt 26/12/2026: bài thử tự động |
| QA-60 | Medium | Máy ảo chạy dịch vụ chính chỉ được báo mức Cảnh báo | Đạt 26/12/2026: phòng thử giả lập, tình huống C5 |
| QA-61 | Medium | Người làm luôn là người lập kế hoạch | Đạt 26/12/2026: phòng thử giả lập, tình huống D7 |
| QA-62 | Low | Proxmox Backup Server bị nhận là Proxmox VE | Đạt 26/12/2026: phòng thử giả lập |
| QA-63 | Low | Tài khoản thường thấy nút AI, bấm ra báo thiếu quyền | Đạt 26/12/2026: xem bằng tài khoản nhân viên |
| QA-64 | Medium | Hai người cùng sửa một việc, người lưu sau ghi đè | Đạt 26/12/2026: phòng thử giả lập, tình huống E4 |
| QA-65 | Medium | Gõ "mat mang" bị che nhầm là mật khẩu | Đạt 26/12/2026: phòng thử giả lập, tình huống E9 |
| SEC-35 | Medium | Câu hỏi AI hiện với cả người khác chi nhánh (chưa phát hành) | Đạt 26/12/2026: dò 2.008 yêu cầu bằng tài khoản chi nhánh |
| SEC-19 | Medium | Đếm số lần đăng nhập sai khi đổi địa chỉ | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-20 | Medium | Nguồn gửi nhật ký | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-21 | Medium | Quyền xoá, thu hồi | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-22 | Medium | Phiên đăng nhập bị chép | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-23 | Medium | Cảnh báo truy cập thiết bị | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-24 | Low | Cảnh báo cổng mạng | Đạt 26/12/2026: thử bằng số liệu giả, bài thử tự động |
| SEC-25 | High | Khoá dùng chung giữa các container | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-26 | Medium | Nhật ký thay đổi bỏ sót thiết bị Cisco | Đạt 26/12/2026: đủ cả ba thiết bị trước đây bị sót, còn thử trên Cisco thật |
| SEC-27 | Low | Giới hạn nhật ký mỗi nguồn | Đạt 26/12/2026: thử tấn công lại trên phòng thử |
| SEC-34 | Medium | Chọn bộ mật khẩu SNMP (chưa phát hành) | Đạt 26/12/2026: thử tấn công lại trên phòng thử |

## Lỗi đã đóng của v0.1.7

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| SEC-28 | Low | Dòng nhật ký giả mạo có địa chỉ sai làm trang sự cố báo lỗi (`app/alerts/culprits.py`) | Đạt 25/12/2026: bài thử tự động |
| SEC-29 | Low | Xem danh sách thùng rác, ảnh trò chuyện không ghi nhật ký kiểm toán (`app/chat/review.py`) | Đạt 25/12/2026: bài thử tự động |
| SEC-30 | Low | Thời gian từ chối đăng nhập làm lộ tên tài khoản màn hình giám sát (`app/wall/sessions.py`) | Đạt 25/12/2026: bài thử tự động |
| SEC-31 | Medium | File mẫu báo cáo có lệnh trường, đường dẫn ra ngoài giấu ở phần đuôi lạ vẫn được nhận (`app/reports/package.py`) | Đạt 25/12/2026: bài thử tự động, 7 mẫu tấn công đều bị từ chối |
| SEC-32 | Low | File mẫu nén rất nhỏ làm đầy bộ nhớ (`app/reports/package.py`, `app/reports/fill.py`) | Đạt 25/12/2026: bài thử tự động |
| QA-49 | Low | Tên thiết bị có ký tự điều khiển làm file Word đề xuất không mở được (`app/reports/word.py`) | Đạt 25/12/2026: bài thử tự động |
| QA-50 | Medium | Nút Nhờ AI tóm tắt ở trang Đánh giá báo lỗi máy chủ (`app/assistant/gather.py`) | Đạt 25/12/2026: bài thử tự động |
| QA-51 | Medium | Dán đơn giá có phần lẻ như 1500000.00 thì bị lưu gấp 100 lần (`app/assess/views.py`) | Đạt 25/12/2026: bài thử tự động |

## Lỗi đã đóng của v0.1.6

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-48 | Low | Tài khoản thường thấy nút, đường dẫn bấm vào chỉ báo thiếu quyền, 16 đường dẫn, 4 nút (`app/templates/`, `app/alerts/spots.py`) | Đạt 25/12/2026: bài thử tự động mở mọi đường dẫn trên khoảng 30 trang |

## Lỗi đã đóng của v0.1.5

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-42 | Low | Bài kiểm thử gửi tin trượt nếu chạy trong 3 giờ đầu giờ làm (`app/delivery/tests/test_outbox.py`) | Đạt 25/12/2026: chạy lại trong khung giờ đó |
| QA-43 | Low | Trang lịch sử quét tràn ngang trên điện thoại vì nhãn dài không xuống dòng (`app/static/css/eve.css`) | Đạt 25/12/2026: mở lại bằng trình duyệt rộng 390 px |
| QA-44 | Low | Hướng dẫn trong phiên SSH tới Cisco, Aruba, Ruijie không nhắc lưu cấu hình sau khi huỷ hẹn giờ khởi động lại (`app/connect/tips.py`) | Đạt 25/12/2026: đọc lại hướng dẫn từng hãng |
| QA-45 | Low | Chữ ký hồ sơ thử lệnh có ký tự lạ làm bộ chạy lệnh báo lỗi liên tục (`app/runs/seal.py`) | Đạt 25/12/2026: bộ chạy lệnh bỏ qua hồ sơ hỏng, chạy tiếp |
| SEC-17 | Low | Tài khoản không phải Super Admin gửi được yêu cầu sửa cài đặt backup, kênh gửi tin, ngưỡng cảnh báo, xem cùng tải được toàn bộ nhật ký kiểm toán. Hiện chưa có cách tạo tài khoản như vậy trên giao diện (`app/eve/urls.py`, `app/audit/views.py`) | Đạt 25/12/2026: bài thử tự động với tài khoản thường |
| SEC-18 | Low | Nút xác nhận khoá máy chủ Synology, nút Ngắt nơi chép backup không hỏi lại MFA (`app/rescue/views.py`) | Đạt 25/12/2026: thử bằng trình duyệt, thiếu mã hoặc sai mã thì không đổi gì |

## Lỗi đã đóng của v0.1.4

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-27 (v0.1.1) | Low | Lần cài đầu tiên Prometheus ghi lỗi chưa đọc được chứng chỉ | Đạt 25/12/2026: container chạy lại từ đầu không còn dòng lỗi |
| QA-33 | Medium | Từ lượt chép thứ hai, chép bản cứu hộ ra ngoài báo lỗi khi dọn thư mục giữ bản cũ (`app/rescue/copier.py`) | Đạt 25/12/2026: chép ba lượt liền trên hệ thống chạy thử |
| QA-34 | Medium | File bị thay ở nơi chép bị xoá ngay, không giữ đủ 30 ngày (`app/rescue/copier.py`) | Đạt 25/12/2026: file cũ còn nguyên sau lượt chép kế tiếp |
| QA-35 | Low | Sửa ngay sau khi phiên vừa đóng thì nhật ký thay đổi ghi chưa rõ ai sửa, dù thiết bị có báo tên (`app/journal/write.py`) | Đạt 25/12/2026: bài thử tự động |
| QA-36 | Medium | Cài EveSystem bằng tài khoản `root` thì container `chep-drive` không khởi động, việc cập nhật dừng giữa chừng (`app/fence.py`) | Đạt 25/12/2026: cập nhật từ v0.1.3 bằng `root` chạy đủ container, chương trình vẫn không có quyền sửa luật mạng |
| SEC-10 (v0.1.1) | Low | Đổi IP của thiết bị đang có mật khẩu, khai báo giám sát chưa giới hạn cho Super Admin (`app/inventory/forms.py`, `app/monitor`) | Đạt 25/12/2026: tài khoản thường bị từ chối ở cả biểu mẫu, nhập Excel |
| SEC-13 | Low | Một dòng nhật ký dài bất thường làm tốn CPU khi đọc (`app/journal/parse.py`) | Đạt 25/12/2026: trường hợp xấu nhất từ 215 ms còn 10 ms |
| QA-37 | Medium | Cấu hình đã khác từ trước, backup trước phiên mới thấy, thì nhật ký thay đổi ghi nhầm cho người vừa mở phiên (`app/journal/write.py`) | Đạt 25/12/2026, kiểm thử độc lập: thay đổi có từ trước ghi Chưa rõ ai sửa, sửa trong phiên vẫn ghi đúng phiên |
| QA-38 | Low | Khoá máy chủ Synology đổi ngay sau một lần chép lỗi thì gửi hai tin giống nhau (`app/rescue/copier.py`) | Đạt 25/12/2026, kiểm thử độc lập: đúng một tin |
| QA-39 | Low | Không đọc được kho backup hằng ngày thì bản cứu hộ cũng không được chép ra ngoài (`app/rescue/copier.py`) | Đạt 25/12/2026, kiểm thử độc lập: bản cứu hộ vẫn tới nơi chép, lần chép vẫn báo lỗi |
| SEC-14 | Low | Quyền của một container trong kho mật khẩu rộng hơn mức cần (`app/vault/setup.py`) | Đạt 25/12/2026, kiểm thử độc lập: mỗi container chỉ đọc được đúng mục nó cần |
| QA-40 | Low | Lần chép ra ngoài bắt đầu đúng lúc đang đóng bản cứu hộ thì file đó phải chờ tới lần có backup mới mới được chép (`app/rescue/copier.py`) | Đạt 25/12/2026, kiểm thử độc lập: lần chép mới tự chạy ngay sau khi đóng xong |
| QA-41 | Low | Mở phiên trong vòng 60 giây sau lần đọc trước thì dùng lại bản đó, sửa thẳng trên thiết bị ở giữa bị tính cho phiên mới (`app/connect/gate.py`) | Đạt 25/12/2026, kiểm thử độc lập: phiên nào cũng đọc mới từ thiết bị |
| SEC-15 | Low | Khai nơi chép ra ngoài, tải bản cứu hộ chưa đòi xác minh lại (`app/rescue/views.py`) | Đạt 25/12/2026, kiểm thử độc lập: thiếu, sai mật khẩu hoặc mã MFA đều bị từ chối |
| SEC-16 | Low | Tài khoản thường chuyển được thiết bị sang Ngừng dùng. Chưa khai thác được vì EveSystem chỉ có tài khoản Super Admin (`app/inventory/views.py`) | Đạt 25/12/2026, kiểm thử độc lập: tài khoản thường bị từ chối |

## Lỗi đã đóng của v0.1.3

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-32 | Medium | Lớp che sót hơn 20 kiểu ghi mật khẩu trong cấu hình, dòng lệnh, ví dụ community SNMP của MikroTik, SNMPv3 của Aruba, khoá BitLocker (`app/masking`) | Đạt 24/12/2026: 128 mẫu, phần gửi cho AI không sót mẫu nào |
| SEC-12 | Low | Các phần mới của v0.1.3 chỉ kiểm tra đăng nhập, chưa kiểm tra vai trò. Chưa khai thác được vì EveSystem chỉ có tài khoản Super Admin (`app/eve/urls.py`) | Đạt 24/12/2026: tài khoản thường bị từ chối ở mọi trang của các phần này |

## Lỗi đã đóng của v0.1.2

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-29 | Low | Danh sách vật tư không có thứ tự cố định, qua nhiều trang có thể lặp hoặc sót mục (`app/stock/views.py`) | Đạt 24/12/2026 |
| QA-30 | Low | Nhiều người cùng lúc xếp thiết bị khác nhau vào một vị trí U thì có người gặp lỗi 500, dữ liệu vẫn đúng (`app/inventory/models.py`) | Đạt 24/12/2026: 6 lượt, mỗi lượt 8 người, luôn một người lưu được, người khác nhận lời báo |
| QA-31 | Low | Nút Mở web, ô thiết bị trong hình tủ rack có nhãn đọc khác chữ nhìn thấy, sai WCAG 2.5.3 | Đạt 24/12/2026 |
| SEC-11 | Low | So sánh hai file cấu hình rất lớn có thể chạy nhiều phút trong container `cong`, làm khựng phiên SSH (`app/configs/compare.py`) | Đạt 24/12/2026: dò nhanh hơn, file trên 2 MB không so sánh trên trang |
| QA-28 (v0.1.1) | Low | Bước khôi phục đôi khi báo cổng 443 đang bận trên máy GitHub | Đạt 24/12/2026: do chương trình `outbound-proxy` có sẵn trên máy GitHub giữ `127.0.0.2:443`, bài thử đã đổi địa chỉ, 10 lượt sau đó không gặp lại |

## Lỗi đã đóng của v0.1.1

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-19 | Medium | Địa điểm có mạng lại, thiết bị phía sau bị báo mất kết nối nhầm | Đạt 24/12/2026 |
| QA-20 | Medium | Thiết bị còn kết nối nhưng SNMP, agent im lặng thì không ai biết | Đạt 24/12/2026 |
| QA-21 | Low | Prometheus tắt thì báo nhầm là snmp_exporter đã chạy lại | Đạt 24/12/2026 |
| QA-22 | Low | Một số liệu NaN làm dừng cả lượt xét cảnh báo | Đạt 24/12/2026 |
| QA-23 | Low | Bố cục Tổng quan lồng quá sâu gây lỗi 500 | Đạt 24/12/2026 |
| QA-24 | Low | Link thiết bị ở Tổng quan, link trong khung thông báo có vùng bấm thấp hơn 44px | Đạt 24/12/2026 |
| QA-25 | Low | Kéo thanh nút ở trang Sửa bố cục không di chuyển được biểu đồ | Đạt 24/12/2026 |
| QA-26 | Low | Lệnh cập nhật trong tài liệu báo lỗi khi nhánh chưa gắn upstream | Đạt 24/12/2026 |
| SEC-09 | Low | Nhận tin NAS bị lỗi 500 thì mã bí mật nằm trong nhật ký | Đạt 24/12/2026 |
| SEC-03 (v0.1.0) | Low | Nhánh `main` trên GitHub chưa có khoá bảo vệ | Đạt 24/12/2026: ruleset chặn xoá nhánh, chặn ghi đè lịch sử |

## Lỗi đã đóng của v0.1.0

Cách tái hiện, bằng chứng nằm trong [báo cáo kiểm thử](https://claude.ai/artifact/4Wh7TGPDExFuivb3Td6WXp).

| Mã | Mức | Lỗi | Kiểm tra lại |
| --- | --- | --- | --- |
| QA-01 | High | Mục sắp hết hạn bị che khỏi trang Hôm nay khi có từ 10 mục quá hạn | Đạt 23/12/2026 |
| QA-02 | Medium | Bản backup trước khi cập nhật bị lượt backup sau trong ngày xoá | Đạt 23/12/2026 |
| QA-03 | Medium | Gia hạn mục có ngày 31/12/9999 bị lỗi 500 | Đạt 23/12/2026 |
| QA-04 | Medium | Chữ Unicode tổ hợp không được chuẩn hoá khi tìm, nhập Excel, so trùng tên | Đạt 23/12/2026 |
| QA-05 | Medium | Hết phiên khi đang sửa thì mất nội dung vừa gõ | Đạt 23/12/2026 |
| QA-06 | Medium | Không có cách huỷ việc tạo nhầm | Đạt 23/12/2026 |
| QA-07 | Medium | Chữ dài không có dấu cách làm trang tràn ngang | Đạt 23/12/2026 |
| QA-08 | Medium | Chép chữ, tìm chữ trong file PDF bị mất dấu | Đạt 23/12/2026 |
| QA-09 | Low | Kế hoạch chạy lại dù quy trình đã ngừng dùng, không báo | Đạt 23/12/2026 |
| QA-10 | Low | Từ chối trang quản trị dạng `https://nas:5001`, thông báo sai | Đạt 23/12/2026 |
| QA-11 | Low | File Excel hơn 10 MB hiện trang trắng | Đạt 23/12/2026 |
| QA-12 | Low | Nhật ký ghi cũ, mới giống nhau khi sửa sau ký tự thứ 200 | Đạt 23/12/2026 |
| QA-13 | Low | Biểu mẫu cũ hiện trang 403 tiếng Anh | Đạt 23/12/2026 |
| QA-14 | Low | Thông báo thời gian chờ khi sai mã MFA không đúng | Đạt 23/12/2026 |
| QA-15 | Low | Vài chỗ bấm thấp hơn 44 px | Đạt 23/12/2026 |
| QA-16 | Low | Giờ kết thúc nhỏ hơn giờ bắt đầu được tính qua nửa đêm, không cảnh báo | Đạt 23/12/2026 |
| QA-17 | Low | Bộ lọc chiếm hết màn hình đầu trên điện thoại | Đạt 23/12/2026 |
| QA-18 | Low | Ghi bổ sung quá 32.767 ký tự bị Excel cắt, không báo | Đạt 23/12/2026 |
| SEC-01 | Medium | Chưa quét lỗ hổng image, image còn công cụ thừa có lỗ hổng đã công bố | Đạt 23/12/2026 |
| SEC-02 | Low | Phiên đăng nhập không có giới hạn tổng thời gian | Đạt 23/12/2026 |
| SEC-04 | Low | `eve_backup` đọc được mật khẩu băm của cơ sở dữ liệu | Đạt 23/12/2026 |
| SEC-05 | Low | Trình duyệt giữ ảnh tới 1 giờ sau khi đăng xuất | Đạt 23/12/2026 |
| SEC-06 | Low | Thiếu tiêu đề Permissions-Policy | Đạt 23/12/2026 |
| SEC-07 | Low | Tài khoản bị khoá chưa có cảnh báo chủ động | Đạt 23/12/2026 |
| SEC-08 | Low | Khoá MFA lưu nguyên văn trong cơ sở dữ liệu | Đạt 23/12/2026 |
