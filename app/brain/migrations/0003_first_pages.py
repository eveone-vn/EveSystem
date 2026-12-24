from django.db import migrations

DRAFT = "> Bản nháp có sẵn. Sửa lại cho đúng cách làm thật, trợ lý sẽ làm theo trang này."
PAGES = {
    "Cách vẽ sơ đồ hệ thống": """
## Cần có mấy sơ đồ

- Sơ đồ vật lý: thiết bị nào cắm vào cổng nào, dây gì
- Sơ đồ logic: VLAN, dải mạng, gateway, đường đi giữa các mạng
- Sơ đồ VPN, Internet: nối các địa điểm với nhau

## Quy ước

- Vẽ từ trên xuống: Internet, tường lửa, switch trung tâm, switch nhánh, thiết bị cuối
- Tên trên sơ đồ trùng tên trong danh mục thiết bị
- Mỗi đường nối ghi cổng ở cả hai đầu
- Đường trunk vẽ nét đậm, đường access vẽ nét thường
- Ghi ngày cập nhật, người vẽ

## Khi nào phải vẽ lại

- Thêm, bớt, chuyển chỗ thiết bị mạng
- Đổi VLAN, dải mạng, đường Internet

Xem thêm [[Quy ước IP, VLAN]], [[Quy ước cấu hình thiết bị]]
""",
    "Quy ước cấu hình thiết bị": """
## Trước khi đổi cấu hình

1. Xuất bản sao lưu, cất đúng chỗ
2. Ghi việc, nêu cách quay lại
3. Việc có thể mất kết nối từ xa thì chọn giờ ít người dùng, có người ở tại chỗ

## Cấu hình chung cho mọi thiết bị

- Đặt tên theo mẫu: LOẠI-ĐỊAĐIỂM-SỐ, ví dụ SW-KHO-1
- Đồng bộ giờ từ một máy chủ giờ
- Tắt tài khoản mặc định, mỗi người một tài khoản
- Chỉ mở trang quản trị cho mạng quản trị, tắt Telnet, HTTP
- Theo dõi bằng SNMPv3, không dùng SNMPv1, SNMPv2c

## Sau khi đổi

- Kiểm tra lại dịch vụ, VPN, Internet
- Ghi kết quả vào việc, cập nhật sơ đồ nếu có đổi đường nối

Mật khẩu không ghi ở đây.

Xem thêm [[Cách vẽ sơ đồ hệ thống]], [[Quy ước IP, VLAN]]
""",
    "Quy ước IP, VLAN": """
## VLAN

| VLAN | Tên | Dùng cho | Được đi đâu |
| --- | --- | --- | --- |
| (số) | (tên) | Quản trị thiết bị mạng | Chỉ máy của IT vào được |
| (số) | (tên) | Máy văn phòng | Internet, máy chủ |
| (số) | (tên) | WiFi khách | Chỉ Internet |
| (số) | (tên) | Camera | Chỉ đầu ghi, không ra Internet |
| (số) | (tên) | Máy chủ | Theo từng dịch vụ |

## Chia IP trong một dải mạng

- .1: gateway
- .2 tới .20: thiết bị mạng
- .21 tới .50: máy chủ, máy in, đặt IP tĩnh
- .100 trở đi: DHCP

## Khi cấp IP tĩnh

- Kiểm tra IP chưa có ai dùng
- Ghi vào danh mục thiết bị trước khi cắm máy

Xem thêm [[Cách vẽ sơ đồ hệ thống]]
""",
}


def add(apps, schema_editor):
    Page = apps.get_model("brain", "Page")
    PageVersion = apps.get_model("brain", "PageVersion")
    for title, text in PAGES.items():
        body = f"{DRAFT}\n{text.rstrip()}"
        page = Page.objects.create(title=title, body=body, number=1, is_pinned=True)
        PageVersion.objects.create(
            page=page, number=1, title=title, body=body, summary="Trang có sẵn"
        )


class Migration(migrations.Migration):
    dependencies = [("brain", "0002_locked")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
