# Trạng thái dự án EveSystem

Cập nhật: 24/12/2026

- Phiên bản đã nghiệm thu: v0.1.0, nằm trên nhánh `main`, [tag v0.1.0](https://github.com/eveone-vn/EveSystem/releases/tag/v0.1.0)
- Giai đoạn hiện tại: viết code v0.1.1 trên nhánh `dev/v0.1.1`
- Nơi theo dõi chính: [Bảng tiến độ EveSystem](https://claude.ai/artifact/NK4hQdJcV4nsMdLtjVuFUZ)

## Đã xong

- Nghiên cứu, đánh giá ý tưởng (BA).
- Anh Trung đã trả lời đủ 17 câu trên [trang câu hỏi làm rõ](https://claude.ai/artifact/1dmjZZDMtuTps3QnbRx8bX).
- Anh Trung đã cho biết máy chạy thử: VMware Workstation Pro, Ubuntu 24.04.5, 2 core, 16 GB RAM, 100 GB SSD. Máy chỉ bật khi làm ứng dụng, sẽ bật 24/24 khi chạy thử trên hệ thống thật.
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
- Từ v0.1.1, GitHub tự gắn tag khi gộp vào `main`, số phiên bản lấy từ mục đầu tiên của CHANGELOG.md.

## Đang chờ anh Trung

- Trước khi thử với thiết bị thật: danh sách 5 tới 10 thiết bị chạy thử, SNMP chỉ đọc trên các thiết bị đó, VM chuyển sang mạng Bridged.

## v0.1.1 Giám sát, cảnh báo

- Giai đoạn: Code. Anh Trung duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/DN5ALhLdhEaGgR87SXkYW7), [13 màn hình](https://claude.ai/artifact/48tpRKMpntW8iCJvWpGUxB) ngày 24/12/2026.
- VM đang chạy bản 07ed42f: v0.1.0 kèm đồng hồ giờ Việt Nam.
- Phần 1 trên 10: khung thu số liệu, container Prometheus, snmp_exporter, blackbox_exporter, `canh-bao` (F16).
- Phần 2 trên 10: khai báo giám sát, mật khẩu SNMP có mã hoá, nút Thử kết nối (F14, F15).
- Phần 3 trên 10: đọc số liệu MikroTik, FortiGate, Windows Server, ESXi, Synology (F17). Đã thử với thiết bị giả lập, chưa thử trên thiết bị thật.
- Phần 4 trên 10: biểu đồ trên trang thiết bị, trang Tổng quan có kéo thả (F18, F19).
- Đã có [trang 17 câu hỏi làm rõ v0.1.1](https://claude.ai/artifact/Ln8QxSY1T1oJyE2ayg4EkH), kèm bảng ngưỡng cảnh báo mặc định.
- Anh Trung đã trả lời đủ ngày 23/12/2026. BA đã viết [yêu cầu v0.1.1](https://claude.ai/artifact/GrA9mssbDPsU1ALpo7NKDw), 19 chức năng F14 tới F32. Anh Trung chốt ngày 23/12/2026.
- Đã làm ngay theo yêu cầu của anh Trung: VM chuyển sang múi giờ Việt Nam, trang quản trị có đồng hồ giờ Việt Nam (nhánh `feature/13-dong-ho`, gộp vào `dev/v0.1.1`).
- Đã thử trong môi trường giả lập: đọc SNMPv3, agent chỉ nhận đúng chứng chỉ, báo mất kết nối sau 77 tới 89 giây, dashboard kéo thả với chính sách bảo mật hiện tại, tìm không dấu.
- Bước tiếp theo: phần 5, phát hiện sự cố, gộp cảnh báo, nhắc lại (F21, F22).
- Phải thử trước khi viết code: webhook của Synology có sự kiện của Active Backup for Business hay không, có nhận chứng chỉ nội bộ của EveSystem hay không.
- Đã chốt đưa vào v0.1.1: tìm kiếm không dấu, cảnh báo khi đăng nhập sai nhiều lần, báo khi chính EveSystem ngừng chạy.
- Nhánh phát triển: `dev/v0.1.1`, tách từ `main`.

## v0.1.3 Tự động hoá, bảo mật

- Anh Trung chốt [yêu cầu v0.1.3](https://claude.ai/artifact/XBGUf19i2kaavWKhUXYXSS). Chờ anh xác nhận phần thêm sau (F426, F427), duyệt [kế hoạch kỹ thuật](https://claude.ai/artifact/KRwDTteGqZaYffTKJuz2eh), [17 màn hình](https://claude.ai/artifact/Co7nsrmEnmjN2BrRwkTvgq).
- Làm trước trên nhánh `claude/project-thread-ueem8j`, chưa gộp, chưa đưa lên VM:
  - Lớp che thông tin trước khi gửi AI (F409, `app/masking`).
  - Phần lõi Second Brain (F426, `app/brain`): tìm, trang tự viết, trang tự sinh, tài liệu, xuất Markdown.
- Chưa làm trong F426: cảnh báo (cần v0.1.1), sơ đồ, IP, VLAN, cấu hình đã sao lưu (cần v0.1.2), phần trợ lý đọc trang (F427).
- Giới hạn đã biết: tìm mật khẩu trong chữ tự do dựa trên quy tắc, có thể sót kiểu viết lạ như `root/calvin`. Vì vậy trước khi gửi AI vẫn phải có bước xem bản đã che. Chưa thử với cấu hình thật của FortiGate, Cisco, Ruijie, Aruba.
- Nhánh gộp dự kiến: `dev/v0.1.3`, tạo sau khi v0.1.2 xong.

## Bước tiếp theo

1. Viết code v0.1.1 theo 10 phần trong kế hoạch kỹ thuật, sau đó QA, Security.

## Cần theo dõi

- Pillow 13.0.0 có CVE-2026-137940 trong ImageMath, bản vá 13.1.0 chưa có trên PyPI (kiểm tra ngày 23/12/2026). EveSystem không dùng ImageMath, chỉ mở ảnh JPEG. Có 13.1.0 thì nâng cấp ngay, bỏ dòng bỏ qua trong `scripts/kiem-tra.sh`.
- Caddy 2.11.9, restic 0.20.0 là bản mới nhất nhưng dựng bằng Go cũ hơn bản vá. Các lỗ hổng tạm chấp nhận nằm trong `.trivyignore.yaml`, hết hạn 31/03/2027. Có bản mới thì nâng cấp.
- Phiên bản đã chốt thêm: Caddy 2.11.9, restic 0.20.0.

## Lỗi còn mở

| Mã | Mức | Lỗi | Kế hoạch |
| --- | --- | --- | --- |
| SEC-03 | Low | Nhánh trên GitHub chưa có khoá bảo vệ | Cần gói GitHub trả phí cho repository private. Tạm thời Claude chỉ đẩy lên `main` sau nghiệm thu |

## Lỗi đã đóng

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
