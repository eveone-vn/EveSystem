# Lịch sử phiên bản

Mục đầu tiên là phiên bản mới nhất. Khi nhánh `main` có mục mới, GitHub tự gắn tag, tạo release bằng nội dung của mục đó.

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
- Còn SEC-10, QA-27, QA-28 (Low), kế hoạch nằm trong STATUS.md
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
