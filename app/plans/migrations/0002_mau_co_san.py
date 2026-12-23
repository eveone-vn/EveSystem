from django.db import migrations

# Dấu * ở đầu: bước không bắt buộc.
SAMPLES = [
    (
        "Nhân viên vào làm",
        "support",
        [
            "Nhận thông tin từ nhân sự: họ tên, phòng ban, ngày bắt đầu, quản lý trực tiếp",
            "Tạo tài khoản AD, Entra ID đúng OU, đúng nhóm phòng ban",
            "Gán bản quyền, tạo hộp thư",
            "Bật MFA, hướng dẫn cài ứng dụng xác thực",
            "Cấp quyền thư mục dùng chung theo phòng ban, chỉ đủ dùng",
            "Bàn giao máy tính, cập nhật danh mục thiết bị",
            "Kiểm tra máy đã có phần mềm diệt virus, bản vá mới",
            "*Cấp VPN, Wi-Fi nếu công việc cần",
            "*Hướng dẫn quy định an toàn thông tin, cách báo sự cố",
        ],
    ),
    (
        "Nhân viên nghỉ việc",
        "support",
        [
            "Xác nhận ngày giờ nghỉ với nhân sự, quản lý",
            "Khoá tài khoản AD, Entra ID",
            "Đăng xuất mọi phiên, thu hồi MFA",
            "Đổi mật khẩu các tài khoản dùng chung mà người này biết",
            "Xoá khỏi nhóm VPN, Wi-Fi",
            "Xoá khỏi nhóm quyền thư mục, ứng dụng, ERP",
            "Chuyển hộp thư, dữ liệu cho người quản lý",
            "Thu hồi máy tính, thẻ, thiết bị",
            "Sao lưu dữ liệu cần giữ trước khi cài lại máy",
            "Thu hồi bản quyền phần mềm",
            "Cập nhật danh mục thiết bị",
        ],
    ),
    (
        "Kiểm tra tường lửa",
        "check",
        [
            "Đăng nhập trang quản trị, xem cảnh báo mới",
            "Kiểm tra CPU, RAM, số phiên",
            "Kiểm tra trạng thái VPN tới các chi nhánh",
            "Xem bản ghi bị chặn bất thường",
            "*Đối chiếu policy thay đổi trong tuần",
            "Tải bản sao cấu hình về nơi lưu quy định",
        ],
    ),
    (
        "Kiểm tra backup",
        "check",
        [
            "Xem kết quả các bản backup từ lần kiểm tra trước",
            "Xử lý hoặc ghi lại bản backup bị lỗi",
            "Kiểm tra dung lượng còn trống nơi lưu backup",
            "Mở thử một file từ bản backup mới nhất",
            "Kiểm tra bản sao nằm ngoài máy chủ chính vẫn cập nhật",
        ],
    ),
    (
        "Bảo trì tủ mạng",
        "maintenance",
        [
            "Báo trước cho người dùng nếu có thể gián đoạn",
            "Chụp ảnh hiện trạng tủ trước khi làm",
            "Kiểm tra nhiệt độ, quạt, bụi, độ ẩm",
            "Kiểm tra bộ lưu điện, thời gian giữ điện",
            "*Vệ sinh bụi, sắp xếp lại dây",
            "*Kiểm tra, bổ sung nhãn dây, nhãn cổng",
            "*Đối chiếu thiết bị trong tủ với danh mục",
            "Kiểm tra kết nối sau khi làm, chụp ảnh lại",
        ],
    ),
]


def add(apps, schema_editor):
    procedures = apps.get_model("plans", "Procedure")
    versions = apps.get_model("plans", "ProcedureVersion")
    for name, kind, steps in SAMPLES:
        procedure = procedures.objects.create(name=name, kind=kind)
        versions.objects.create(
            procedure=procedure,
            number=1,
            steps=[{"text": s.lstrip("*"), "required": not s.startswith("*")} for s in steps],
        )


# Bản quy trình chỉ thêm được, để về sau đối chiếu việc cũ đã làm theo bản nào.
LOCK = """
CREATE FUNCTION plans_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Bản quy trình không sửa, không xoá được' USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER plans_version_locked BEFORE UPDATE OR DELETE ON plans_procedureversion
  FOR EACH ROW EXECUTE FUNCTION plans_block_change();
"""

UNLOCK = """
DROP TRIGGER plans_version_locked ON plans_procedureversion;
DROP FUNCTION plans_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("plans", "0001_quy_trinh_ke_hoach")]
    operations = [
        migrations.RunPython(add, migrations.RunPython.noop),
        migrations.RunSQL(LOCK, UNLOCK),
    ]
