# Lịch sử phiên bản

Mục đầu tiên là phiên bản mới nhất. Khi nhánh `main` có mục mới, GitHub tự gắn tag, tạo release bằng nội dung của mục đó.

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
