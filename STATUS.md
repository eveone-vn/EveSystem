# Trạng thái dự án EveSystem

Cập nhật: 23/12/2026

- Phiên bản đang làm: v0.1
- Giai đoạn hiện tại: Viết code xong 8 trên 8 phần, chờ anh Trung duyệt sang QA
- Nơi theo dõi chính: [Bảng tiến độ EveSystem](https://claude.ai/artifact/NK4hQdJcV4nsMdLtjVuFUZ)

## Đã xong

- Nghiên cứu, đánh giá ý tưởng (BA).
- Anh Trung đã trả lời đủ 17 câu trên [trang câu hỏi làm rõ](https://claude.ai/artifact/1dmjZZDMtuTps3QnbRx8bX).
- Anh Trung đã cho biết máy chạy thử: VMware Workstation Pro, Ubuntu 24.04.5, 2 core, 16 GB RAM, 100 GB SSD. Máy chỉ bật khi làm ứng dụng, sẽ bật 24/24 khi chạy thử trên hệ thống thật.
- Anh Trung đã chốt [Yêu cầu EveSystem v0.1](https://claude.ai/artifact/8zm8EJ8zZi71Sa4cADQHEs).
- Developer đã xong [Kế hoạch kỹ thuật v0.1](https://claude.ai/artifact/PcmKaCHGWYQPtQAMvsBAhP).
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
- EveSystem đã chạy trên VM bằng bản gồm phần 1 tới 6, có bản backup đầu tiên, nhật ký ghi đúng IP khi VMware dùng NAT.

## Đang chờ anh Trung

- Duyệt chuyển sang giai đoạn QA.
- Trên VM, làm ở luồng riêng: cất `RESTIC_PASSWORD` ngoài VM, cài chứng chỉ vào Windows, thử khởi động lại VM.

## Bước tiếp theo

1. QA kiểm thử chức năng v0.1, sau đó Security rà soát theo OWASP Top 10.
2. Cập nhật VM lên bản đủ 8 phần, làm theo mục Cập nhật phiên bản trong `docs/cai-dat-van-hanh.md`.
3. Trên VM: thử khôi phục, đưa kho backup ra ổ khác qua Shared Folders, kiểm tra lại IP trong nhật ký khi chuyển VMware sang Bridged.

## Cần theo dõi

- Pillow 13.0.0 có CVE-2026-137940 trong ImageMath, bản vá 13.1.0 chưa có trên PyPI (kiểm tra ngày 23/12/2026). EveSystem không dùng ImageMath, chỉ mở ảnh JPEG. Có 13.1.0 thì nâng cấp ngay, bỏ dòng bỏ qua trong `scripts/kiem-tra.sh`.
- Phiên bản đã chốt thêm: Caddy 2.11.9, restic 0.20.0.

## Lỗi còn mở

Chưa có. QA, Security chưa kiểm thử, sẽ làm sau khi anh Trung duyệt.
