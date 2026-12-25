"""Mỗi địa chỉ cần quyền gì. Địa chỉ không có ở đây thì không ai mở được, kể cả Super Admin.

Cách ghi một dòng: tên địa chỉ, có thể kèm
    ten=4      gửi lên (POST) cần mức 4 của cùng chức năng, mở xem thì theo nhóm
    ten=td2    gửi lên cần mức 2 của chức năng khác
    ten!       đụng tới cả hệ thống, chỉ người có đủ mức ở mọi chi nhánh mới làm được
    ten=4!     như trên nhưng chỉ lúc gửi lên
"""

from dataclasses import dataclass

from .catalog import DELETE, EDIT, FULL, PARTS, VIEW


@dataclass(frozen=True)
class Need:
    part: str
    level: int
    is_whole: bool = False


# Chưa đăng nhập cũng mở được, trang tự kiểm tra lấy.
OPEN = """
    dang-nhap nhap-ma cai-mfa xac-minh-hoi kich-hoat healthz nhan-backup
    man-hinh-vao man-hinh-thoat man-hinh-so man-hinh
"""
# Của chính người đang đăng nhập, hoặc trang tự lọc theo quyền.
OWN = """
    dang-xuat xac-minh-lai thong-bao kiem-toan phien them tim tim-nhanh anh-dai-dien
    canh-bao-chon dung-khan-cap
    cai-dat gioi-thieu giao-dien doi-mat-khau ma-du-phong ten-luu anh-dai-dien-luu anh-dai-dien-xoa
    xac-minh xac-minh-them xac-minh-quet xac-minh-them-hoi xac-minh-go
    robot robot-noi robot-cau robot-moi robot-cai-dat
    cho-duyet xin-duyet duyet-tra-loi
"""
SUPER = """
    nhan-su nhan-su-them nhan-su-xem nhan-su-quyen nhan-su-chep nhan-su-gui-lai nhan-su-trang-thai
    vai-tro vai-tro-them vai-tro-xoa chi-nhanh
    dia-diem-them dia-diem-sua dia-diem-xoa
    sao-luu backup-ngay cuu-ho-mat-khau cuu-ho-tai xuat-nhat-ky
    hoi-ai-ket-noi hoi-ai-cho hoi-ai-thu hoi-ai-model hoi-ai-lam
    kiem-tra-tro-chuyen kiem-tra-xem kiem-tra-anh tro-chuyen-thung-rac tro-chuyen-khoi-phuc
"""

TABLE = {
    "tq": {
        VIEW: """
            home tong-quan tong-quan-xem tong-quan-so tong-quan-bieu-do tong-quan-o=2
            internet=4! internet-luc-nay internet-toc-do internet-bieu-do
        """,
        EDIT: "tong-quan-them tong-quan-sua tong-quan-xoa tong-quan-them-o",
        FULL: "internet-do-ngay!",
    },
    "sc": {
        VIEW: """
            su-co su-co-xuat su-co-xem su-co-cho-loi su-co-song su-co-may canh-bao-bang canh-bao-tin
            su-co-tom-tat=2 su-co-tom-tat-tai
        """,
        EDIT: "su-co-nhan",
        FULL: "su-co-binh-thuong",
    },
    "nk": {VIEW: "nhat-ky nhat-ky-nguon"},
    "mh": {
        VIEW: "man-hinh-ds! man-hinh-xem!=2! man-hinh-mo! man-hinh-khoi!",
        FULL: """
            man-hinh-ngat! man-hinh-tk-them! man-hinh-tai-khoan! man-hinh-mat-khau! man-hinh-mfa!
            man-hinh-mfa-tat! man-hinh-trang-thai!
        """,
    },
    "cv": {
        VIEW: "hom-nay viec-danh-sach viec=2 anh",
        EDIT: "ghi-nhanh viec-huy anh-them buoc robot-viec",
        DELETE: "anh-xoa",
    },
    "gc": {
        VIEW: "giao-ca giao-ca-xem",
        EDIT: "giao-ca-them giao-ca-tu-nhan giao-ca-sua giao-ca-nhan giao-ca-thu-hoi",
    },
    "kh": {VIEW: "ke-hoach", EDIT: "ke-hoach-them ke-hoach-sua", DELETE: "ke-hoach-trang-thai"},
    "qt": {
        VIEW: "quy-trinh quy-trinh-xem",
        EDIT: "quy-trinh-them quy-trinh-sua",
        DELETE: "quy-trinh-trang-thai",
    },
    "bc": {
        VIEW: "bao-cao=2 bao-cao-gui-xem",
        FULL: "mau-bao-cao! mau-bao-cao-tai! mau-bao-cao-bo!",
    },
    "hh": {
        VIEW: "het-han",
        EDIT: "het-han-them het-han-sua het-han-gia-han bao-hanh-gia-han",
        DELETE: "het-han-trang-thai",
    },
    "tb": {
        VIEW: """
            thiet-bi thiet-bi-chi-tiet tinh-trang bieu-do dia-diem tem tem-in tem-pdf nhap-excel-mau
        """,
        EDIT: """
            thiet-bi-them thiet-bi-sua module-gan module-thao giam-sat giam-sat-thu
            giam-sat-trang-thai
            nhap-excel nhap-excel-xem nhap-excel-loi nhap-excel-luu
        """,
        DELETE: "thiet-bi-trang-thai",
        FULL: "giam-sat-bo-cai",
    },
    "cs": {VIEW: "cong-switch cong-switch-xem cong-switch-so"},
    "sd": {
        VIEW: """
            so-do so-do-dia-diem so-do-may-chu so-do-vung so-do-pdf
            danh-gia danh-gia-so-do danh-gia-thiet-bi danh-gia-lo-trinh danh-gia-tai
            danh-gia-vong-doi danh-gia-tieu-chi=4!
        """,
        EDIT: """
            so-do-bo-cuc duong-noi-them duong-noi-sua duong-noi-dung internet-them internet-sua
            lldp-doc lldp-dung lldp-bo-qua may-chu-sua ban-sao-them ban-sao-sua vung-them vung-sua
            quy-dinh-them quy-dinh-sua policy-them policy-sua
            danh-gia-nhu-cau danh-gia-khai danh-gia-chon danh-gia-cham danh-gia-tao-viec
            danh-gia-vong-doi-them! danh-gia-vong-doi-sua!
        """,
        DELETE: """
            duong-noi-xoa internet-xoa ban-sao-xoa vung-xoa quy-dinh-xoa policy-xoa
            danh-gia-vong-doi-xoa!
        """,
    },
    "tr": {
        VIEW: "tu-rack so-do-rack",
        EDIT: "tu-rack-sua",
        DELETE: "tu-rack-xoa",
        FULL: "tu-rack-them",
    },
    "ip": {
        VIEW: "ip vlan ip-xuat ip-nhap-mau",
        EDIT: """
            ip-them ip-sua ip-dai-sua vlan-sua arp-doc arp-bo-qua arp-da-xem
            ip-nhap ip-nhap-xem ip-nhap-loi ip-nhap-luu
        """,
        DELETE: "ip-thu-hoi ip-dai-xoa vlan-xoa",
        FULL: "ip-dai-them vlan-them",
    },
    "kn": {
        VIEW: "ket-noi",
        EDIT: "ssh-mo phien-mo phien-ve phien-giu phien-ghi phien-ngat tai-khoan-tb-xem",
        FULL: """
            phien-xem phien-du-lieu phien-ngat-het! khoa-ssh-bo cai-dat-ket-noi!
            tai-khoan-tb-them tai-khoan-tb-sua tai-khoan-tb-xoa
        """,
    },
    "vt": {
        VIEW: "kho vat-tu ban-giao bien-ban bien-ban-anh bien-ban-pdf",
        EDIT: """
            kho-nhap kho-xuat vat-tu-them vat-tu-sua
            bien-ban-them bien-ban-sua bien-ban-dong bien-ban-dong-xoa bien-ban-ky bien-ban-anh-them
        """,
        DELETE: "bien-ban-huy bien-ban-anh-xoa",
        FULL: "vat-tu-kiem-ke",
    },
    "td": {
        VIEW: "thay-doi thay-doi-xem",
        EDIT: """
            thay-doi-them thay-doi-sua thay-doi-bat-dau thay-doi-xong thay-doi-dong thay-doi-huy
            thay-doi-sao-luu
        """,
        FULL: "thay-doi-duyet",
    },
    "nt": {VIEW: "nhat-ky-thay-doi nhat-ky-thay-doi-xem=td2"},
    "bt": {
        VIEW: "backup-thiet-bi backup-tb cau-hinh-lan dua-ve dua-ve-song",
        EDIT: """
            cau-hinh cau-hinh-nap cau-hinh-tai cau-hinh-luu cau-hinh-da-xem backup-tb-ghim
            backup-tb-tat-ca! khoi-phuc hoan-tac-sua
        """,
        FULL: "chep-ra-ngoai! chep-sua! chep-lam! chep-xem!",
    },
    "bm": {
        VIEW: "backup backup-job=2",
        FULL: "backup-nguon-them backup-nguon backup-nguon-ma backup-nguon-xoa",
    },
    "at": {
        VIEW: """
            bao-mat phat-hien kiem-tra-cau-hinh kiem-cau-hinh ad-danh-sach ad ad-script
            quet lan-quet lan-quet-song pham-vi
        """,
        EDIT: """
            phat-hien-viec phat-hien-han phat-hien-chap-nhan phat-hien-dong phat-hien-mo-lai
            kiem-cau-hinh-tra-loi ad-kiem-tra lan-quet-dung
        """,
        FULL: """
            ad-khai-bao ad-go quet-ngay dai-them dai-sua dai-xoa
            greenbone! greenbone-xem! greenbone-thu! greenbone-bo! quet-cong-tac!
            loai-tru-them! loai-tru-xoa! khung-gio!
        """,
    },
    "cl": {
        VIEW: "chay-lenh kich-ban kb-ban lan-chay lan-chay-song lich-su-chay lich-chay hang",
        EDIT: "chay-moi cap-quyen chay-hoan-tac quyen-ket-thuc",
        FULL: """
            kich-ban-them! kich-ban-sua! kich-ban-trang-thai! kb-thu! kb-duyet! hang-ho-so!
            lich-them lich-sua lich-bat lich-xoa chay-mo-lai!
        """,
    },
    "tl": {
        VIEW: """
            tro-chuyen=2 tro-chuyen-xem=2 tro-chuyen-song tro-chuyen-xuat tro-chuyen-menu
            tro-chuyen-ds tro-chuyen-dang-chay tro-chuyen-anh-xem
            hoi-ai=2 hoi-ai-xem hoi-ai-song
        """,
        EDIT: """
            tro-chuyen-anh tro-chuyen-dung tro-chuyen-doi tro-chuyen-thu-muc tro-chuyen-thu-muc-doi
            tro-chuyen-tep tro-chuyen-tep-dung tro-chuyen-tep-bo tro-chuyen-ghi-chu
            tro-chuyen-xem-trang tro-chuyen-buoc tro-chuyen-luu tro-chuyen-sua tro-chuyen-tao-viec
            tro-chuyen-goi-y tro-chuyen-bai-hoc
            hoi-ai-chu-ky hoi-ai-tu hoi-ai-che hoi-ai-sua hoi-ai-gui hoi-ai-bo hoi-ai-dung
            hoi-ai-goi-y hoi-ai-lai
        """,
    },
    "sb": {
        VIEW: """
            second-brain sb-trang sb-ban sb-thiet-bi sb-dia-diem sb-so-do sb-dai-ip sb-cau-hinh
            sb-tai-lieu sb-file
        """,
        EDIT: "sb-trang-them sb-trang-sua sb-ghim sb-chia-se sb-khoi-phuc sb-tai-len sb-ai",
        DELETE: "sb-xoa sb-lay-lai sb-da-xoa",
        FULL: "sb-xuat!",
    },
    "ng": {
        VIEW: "nguong=2!",
        EDIT: "nguong-them nguong-sua",
        DELETE: "nguong-xoa",
        FULL: "nguong-goc!",
    },
    "kg": {
        VIEW: "kenh-gui=4 kenh-gui-thu-xem kenh-gui-tim-xem",
        EDIT: "kenh-gui-thu kenh-gui-tim kenh-gui-chon",
        FULL: "kenh-gui-dung",
    },
    "bi": {VIEW: "bao-tri=2", EDIT: "bao-tri-dung"},
    "sn": {VIEW: "snmp", EDIT: "snmp-xem", FULL: "snmp-them! snmp-sua! snmp-xoa!"},
}
# Cần thêm quyền ở chức năng khác, vì trang này lấy số liệu của chức năng đó.
ALSO = {
    # Đọc nhật ký kết nối của tường lửa.
    "su-co-may": "nk",
    "sb-thiet-bi": "tb",
    "sb-dia-diem": "tb",
    "sb-so-do": "sd",
    "sb-dai-ip": "ip",
    "sb-cau-hinh": "bt",
    "danh-gia": "at",
    "danh-gia-so-do": "at",
    "danh-gia-thiet-bi": "at",
    "danh-gia-lo-trinh": "at",
    "danh-gia-tai": "at",
}
# Địa chỉ trả về file có số liệu của hệ thống, tính là việc rủi ro "Xuất dữ liệu ra file".
EXPORTS = {
    "su-co-xuat": "Danh sách sự cố",
    "su-co-tom-tat-tai": "Bản tóm tắt sự cố",
    "ip-xuat": "Bảng cấp IP",
    "so-do-pdf": "Sơ đồ mạng, bản PDF",
    "danh-gia-tai": "Đánh giá hệ thống",
    "cau-hinh-tai": "Bản cấu hình thiết bị",
    "sb-xuat": "Toàn bộ Second Brain",
}


def _one(part, level, word):
    """(tên, cần gì để mở xem, cần gì để gửi lên)"""
    name, _, post = word.partition("=")
    get = Need(part, level, name.endswith("!"))
    name = name.removesuffix("!")
    if not post:
        return name, get, get
    is_whole, post = post.endswith("!"), post.removesuffix("!")
    return name, get, Need(post[:-1] or part, int(post[-1]), is_whole)


def _read():
    found = {}
    for part, levels in TABLE.items():
        for level, words in levels.items():
            if part not in PARTS or level > PARTS[part].top:
                raise ValueError(f"{part}: không có mức {level}")
            for word in words.split():
                name, get, post = _one(part, level, word)
                if name in found:
                    raise ValueError(f"{name} khai hai lần")
                found[name] = get, post
    return found


NEEDS = _read()
OPEN, OWN, SUPER = (frozenset(words.split()) for words in (OPEN, OWN, SUPER))


def need_of(name, is_change):
    return NEEDS[name][is_change]
