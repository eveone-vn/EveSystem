from time import monotonic

from django.test import SimpleTestCase

from masking import secrets
from masking.mask import Masker

KNOWN = {
    "THIETBI": ["FG-TRUSO", "SW-KHO", "SW-KHO-2", "NAS-TRUSO"],
    "DIADIEM": ["Chi nhánh 1"],
    "NGUOI": ["quanly9"],
}
# (nội dung, bí mật phải mất). Tất cả là dữ liệu bịa.
CONFIGS = [
    (
        'config vpn ipsec phase1-interface\n edit "VPN-CN1"\n  set psksecret ENC kJ8sHs62Gh1Qw==\n'
        '  set comments "psk moi: Hoa-Sen-88"\nend\nconfig system snmp community\n edit 1\n'
        '  set name "giamsat-2026"\nend',
        ["kJ8sHs62Gh1Qw", "Hoa-Sen-88", "giamsat-2026"],
    ),
    (
        "/ppp secret add name=kho password=Kho@2026 service=l2tp\n"
        '/interface wifi security add name=s1 passphrase="Wifi Kho 123"\n'
        "/ip ipsec identity add peer=p1 secret=Bi-Mat-IPsec\n"
        '/interface wireguard add private-key='
        '"yAnz5~TF+lXXJ~te14tji~3zlMNq~+hd2rYU~IgJBgB3~fBmk="\n'
        "/user add name=ketoan password=12345\n/snmp community add name=eve-ro",
        ["Kho@2026", "Wifi Kho 123", "Bi-Mat-IPsec", "yAnz5TF", "12345", "eve-ro"],
    ),
    (
        "enable secret 9 $9$2MJBozw/9R3UsU$2lFhcKvpghcyw\n"
        "username admin privilege 15 password 7 0822455D0A16\n"
        "snmp-server community DocThoi RO\n"
        "snmp-server host 10.10.0.4 version 2c TrapChung\n"
        "tacacs-server host 10.10.0.9 key 7 13061E010803\n"
        "crypto isakmp key KhoaChung99 address 198.51.100.7\n"
        "snmp-server user eve GRP v3 auth sha AuthPass11 priv aes 128 PrivPass22\n"
        "line vty 0 4\n password vty-cu\n",
        [
            "2lFhcKvpghcyw", "0822455D0A16", "DocThoi", "TrapChung", "13061E010803", "KhoaChung99",
            "AuthPass11", "PrivPass22", "vty-cu",
        ],
    ),
    (
        "user admin group administrators password ciphertext AQBapQrT9\n"
        "radius-server host 10.1.1.5 key plaintext Rad#Aruba1\n"
        "wlan ssid-profile kho\n wpa-passphrase WifiAruba2026\n",
        ["AQBapQrT9", "Rad#Aruba1", "WifiAruba2026"],
    ),
    (
        "GET https://admin:P@ssw0rd!@nas01:5001/webapi HTTP/1.1\n"
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc123DEF\n"
        "mysqldump -uroot -pMysql#2025 erp > erp.sql\nnet user ketoan2 MatKhau@99 /add\n"
        "-----BEGIN PRI~VATE KEY-----\nMIIEvQIBADANBgkq\nhkiG9w0BAQEFAASC\n"
        "-----END PRIVATE KEY-----",
        ["ssw0rd!", "eyJhbGci", "Mysql#2025", "MatKhau@99", "MIIEvQIBADANBgkq", "hkiG9w0BAQEFAASC"],
    ),
]  # fmt: skip
NOTES = [
    ("Mật khẩu WiFi khách: Hoa-Sen-88", "Hoa-Sen-88"),
    ("mat khau la Abc@12345", "Abc@12345"),
    ("MK: matkhaucu", "matkhaucu"),
    ("pass admin = Kho2026.", "Kho2026"),
    ("tk: admin / mk: Kho@99, đổi rồi", "Kho@99"),
    ("Password: 'mot cau dai'", "mot cau dai"),
    ("Mật khẩu WiFi: Hoa Sen 88", "Hoa Sen 88"),
    ("API key: sk-abcd~efghij01~23456789~xyz", "sk-abcdefghij0123456789xyz"),
    ("token bot 8123456789:AAH-abcdefghijklmnopqrstuvwxyz01234", "AAH-abcdefghij"),
    ("| Máy | Mật khẩu |\n| --- | --- |\n| NAS | HoaSenVang |", "HoaSenVang"),
]
# Bộ thử thêm sau khi viết quy tắc, lần đầu sót 19 trên 38 câu.
MORE = [
    ("DB_PASSWORD=Hoa123456", "Hoa123456"),
    ('dbPassword: "x9sdf"', "x9sdf"),
    ('"password": "Abc12345"', "Abc12345"),
    ("mật khẩu admin NAS Synology: Syno2026!", "Syno2026!"),
    ("user: admin, pass: 123456", "123456"),
    ("tk admin mk admin@123", "admin@123"),
    ("Đăng nhập bằng admin/Admin@123", "Admin@123"),
    ("mật khẩu wifi là 88888888", "88888888"),
    ("MẬT KHẨU: Kho2026", "Kho2026"),
    ("Pass wifi: hoasenvang", "hoasenvang"),
    ("PSK VPN chi nhánh: a8f9Kq2", "a8f9Kq2"),
    ("set auth-pwd ENC AAAbbb111", "AAAbbb111"),
    ('set ppk-secret "tieng-viet"', "tieng-viet"),
    ('set password "abc def"', "abc def"),
    ("ip ospf message-digest-key 1 md5 7 0312345", "0312345"),
    ("neighbor 10.1.1.2 password 7 05080F1C22", "05080F1C22"),
    ("ntp authentication-key 1 md5 NtpKey9", "NtpKey9"),
    ("ppp chap password 0 chapabc", "chapabc"),
    ("/tool e-mail set password=Gmail123 user=a@b.vn", "Gmail123"),
    ("/system backup save name=x password=Bk@123", "Bk@123"),
    ("/radius add address=10.0.0.1 secret=radkey", "radkey"),
    ("curl -~u admin:Pass12345 https://x", "Pass12345"),
    ("Connection string: Server=db;User Id=sa;Password=Sa@2026;", "Sa@2026"),
    ('$cred = ConvertTo-SecureString "Win@2026" -AsPlainText', "Win@2026"),
    ("snmpwalk -v2c -c congkhai 10.0.0.1", "congkhai"),
    ("snmpget -v3 -u eve -A authp12 -X privp34 10.0.0.1", "privp34"),
    ("mat khau moi cua may in la Print#1", "Print#1"),
    ("Mật khẩu\tHoaSen99", "HoaSen99"),
    ("Mật khẩu:\nHoaSen@99", "HoaSen@99"),
    ("| WiFi | Khách |\n|---|---|\n| Mật khẩu | HoaSen99 |", "HoaSen99"),
    ("otpauth://totp/Eve?secret=JBSWY3DPEHPK3PXP", "JBSWY3DPEHPK3PXP"),
    ("Mã khôi phục: 1a2b3c4d", "1a2b3c4d"),
    ('set key "abcKEY11"', "abcKEY11"),
    ("aaa.radius key simple Rk12345", "Rk12345"),
    ("mật khẩu cũ Kho@99, mật khẩu mới Kho@100", "Kho@100"),
    ("PIN: 4821", "4821"),
    ("community: public2", "public2"),
    ("ENC SH2abcDEFghiJKLmno==", "SH2abcDEF"),
]
# Bộ thử thứ ba, lần đầu sót 16 trên 36 câu.
MORE += [
    ("Thông tin đăng nhập switch: admin - Sw@2025", "Sw@2025"),
    ("Login: eve / Eve#7788", "Eve#7788"),
    ("mật khẩu của camera là Cam12345", "Cam12345"),
    ('WIFI_PASS="p4ssw0rd"', "p4ssw0rd"),
    ("PGPASSWORD=quanly99 psql", "quanly99"),
    ("smtp_pass: abcd efgh ijkl mnop", "efgh ijkl"),
    ("client_secret=GOCS~PX-abc1~23def456", "GOCSPX-abc123"),
    ("access_key_id: AKIAAB~CDEFGHIJ~KLMNOP", "AKIAABCDEFGH"),
    ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "wJalrXUtn"),
    ("set psksecret Trung123", "Trung123"),
    ("set wpa3-password Kh0a", "Kh0a"),
    ("username eve secret 5 $1$abcd$1234567890abcdefghijkl", "1234567890abc"),
    ("snmp-agent community read cipher Ruijie12", "Ruijie12"),
    ("local-user admin password irreversible-cipher $1a$abcdefgh$", "$1a$abcdefgh"),
    ("wlan-sec 1\n security wpa akm psk set-key ascii Ruijie@123", "Ruijie@123"),
    (
        "/interface wireless security-profiles add wpa-pre-shared-key=khachhang mode=dynamic",
        "khachhang",
    ),
    ("/ip hotspot user add name=k1 password=k1pass", "k1pass"),
    ("net use Z: \\\\nas\\kho /user:eve Kho@2025", "Kho@2025"),
    (
        'Set-ADAccountPassword -NewPassword (ConvertTo-SecureString -AsPlainText "Ad@2026x" -Force)',  # noqa: E501
        "Ad@2026x",
    ),
    ('echo "Abc@123" | sudo -S ls', "Abc@123"),
    ("ssh://eve:khoa123@10.0.0.1", "khoa123"),
    ("Khoá sản phẩm Windows: ABCDE-12345-FGHIJ-67890-KLMNO", "ABCDE-12345"),
    ("mật khẩu két: 246810", "246810"),
    ("passwd mới của root là ToiYeuVN1", "ToiYeuVN1"),
    ("Mật khẩu iDRAC = calvin", "calvin"),
    ("Mk wifi tầng 2: tang2tang2", "tang2tang2"),
    ("mật khẩu (tạm): Tam@999", "Tam@999"),
    ("Password\nTam@999", "Tam@999"),
    ("bearer eyJabc.def", "eyJabc"),
    ("RESTIC_PASSWORD=daylamatkhaudai", "daylamatkhaudai"),
    ('PSK: "vpn cn1 2026"', "vpn cn1"),
    ("tunnel-group 1.2.3.4 ipsec-attributes\n ikev1 pre-shared-key TunnelK", "TunnelK"),
]
HARMLESS = [
    "Mật khẩu: đổi 90 ngày một lần",
    "Mật khẩu: 12 ký tự trở lên",
    "Mật khẩu xem trong Kho mật khẩu",
    "Mật khẩu là thông tin không được chia sẻ",
    "Password policy: tối thiểu 12 ký tự",
    "Đã đổi mật khẩu cho anh Bình lúc 10:30",
    "Mật khẩu: ********",
    "Mật khẩu: [đã ẩn]",
    "Mật khẩu: https://10.10.0.5/kho",
    "VLAN 30: camera, không ra Internet",
    "IP .1 là gateway, .2 tới .20 dành cho thiết bị mạng",
    "Community của Prometheus hỗ trợ tốt",
    "SNMP v3, không dùng community mặc định",
    "| Tên | IP |\n| --- | --- |\n| RT-CN1 | 10.10.0.1 |",
    "sha256: 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
]


HARMLESS += [
    "Đổi mật khẩu WiFi mỗi quý: tháng 3, 6, 9, 12",
    "Mật khẩu tối thiểu: 12 ký tự",
    "Secret Server: phần mềm quản lý mật khẩu",
    "token hết hạn: 30 phút",
    "Community VLAN là gì",
    "Đặt lại mật khẩu cho nhân viên: xem quy trình QT-01",
    "Mật khẩu: gọi anh Trung",
    "API key: lưu trong OpenBao",
    "set password-policy enable",
    "password: required",
    "Mật khẩu: không có",
    "Mật khẩu: OpenBao",
    "pass 10/10 ca kiểm thử",
    "Kết quả: PASS",
    "mk: xem kho",
    "Mật khẩu mới: tự đặt",
    "Cổng 3 là trunk, cổng 5 là access",
    "Kiểm tra password=false",
]

HARMLESS += [
    "Cách đổi mật khẩu trên Windows 11",
    "Mật khẩu được lưu trong OpenBao từ v0.1.2",
    "Quên mật khẩu: liên hệ IT, số máy lẻ 105",
    "Chính sách mật khẩu: tối thiểu 12 ký tự, đổi mỗi 90 ngày",
    "Ngày đổi mật khẩu: 24/12/2026",
    "Người giữ mật khẩu: Trung",
    "Hạn token: 24/12/2026",
    "Token hết hạn ngày: 2026-12-24",
    "Cổng quản trị: 8443",
    "Server / PC01",
    "admin / helpdesk / kế toán",
    "User/Group",
    "PIN CMOS thay ngày 12/12",
    "Secret là gì? Secret là chuỗi dùng chung",
    "set password-expire 90",
    "Key: Enter để xác nhận",
    "Mật khẩu: >= 12 ký tự",
    "Mã khôi phục: in ra giấy, cất két",
    "snmp-server enable traps",
    "snmpwalk -v3 không cần community",
    "Pass: 45/45 ca",
    "| Mục | Ghi chú |\n|---|---|\n| Mật khẩu | đổi mỗi quý |",
    "password: xem mục 3",
]
# Dấu ~ cắt các khoá bịa để công cụ dò mật khẩu lộ trên GitHub không báo nhầm, bỏ đi khi thử.
CONFIGS = [(text.replace("~", ""), hidden) for text, hidden in CONFIGS]
MORE = [(text.replace("~", ""), hidden) for text, hidden in MORE]
NOTES = [(text.replace("~", ""), hidden) for text, hidden in NOTES]

# Kiểu viết QA tìm ra ở v0.1.3.
FROM_QA = [
    (
        "neighbor 10.9.9.9 password bgpKhoa8",
        ["bgpKhoa8"],
    ),
    (
        "/snmp/community\nset [ find default=yes ] name=DocKhoLanh",
        ["DocKhoLanh"],
    ),
    (
        'password manager user-name "admin" sha1 "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8"',
        ["5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8"],
    ),
    (
        'snmpv3 user "gs" auth sha "authKhoa77" priv aes "privKhoa88"',
        ["authKhoa77", "privKhoa88"],
    ),
    (
        "mã OTP dự phòng: 7H2K-9QPL",
        ["7H2K-9QPL"],
    ),
    (
        "BitLocker recovery key 123456-234567-345678-456789-567890-678901-789012-890123",
        ["123456-234567-345678-456789-567890-678901-789012-890123"],
    ),
    (
        "community string của switch là congty_ro",
        ["congty_ro"],
    ),
    (
        "/snmp community\nset [ find default=yes ] addresses=10.0.0.0/8 name=GiamSatNB\n/snmp",
        ["GiamSatNB"],
    ),
    (
        "/routing bgp connection\nadd name=isp tcp-md5-key=bgpMd5Khoa",
        ["bgpMd5Khoa"],
    ),
    (
        "/routing ospf interface-template\nadd area=bb auth=md5 auth-key=ospfAuthK",
        ["ospfAuthK"],
    ),
    (
        "config system dyndns\n edit 1\n set ddns-key dKey77abc\n set ddns-password ddnsP99\nend",
        ["dKey77abc", "ddnsP99"],
    ),
    (
        'config router ospf\n edit "a"\n set authentication-key ospfFort7\nend',
        ["ospfFort7"],
    ),
    (
        "radius server NPS\n address ipv4 10.1.1.1\n key radKeyIOS9",
        ["radKeyIOS9"],
    ),
    (
        "vtp password vtpKhoa1",
        ["vtpKhoa1"],
    ),
    (
        "ip nhrp authentication nhrpK9",
        ["nhrpK9"],
    ),
    (
        "standby 2 authentication hsrpChu",
        ["hsrpChu"],
    ),
    (
        "vrrp 3 authentication vrrpChu8",
        ["vrrpChu8"],
    ),
    (
        "crypto keyring K\n pre-shared-key address 1.2.3.4 key keyRing88",
        ["keyRing88"],
    ),
    (
        "mgmt-user admin 5f4dcc3b5aa765d61d8327deb882cf99",
        ["5f4dcc3b5aa765d61d8327deb882cf99"],
    ),
    (
        "snmp-server enable secret-encrypt ruijieK9 ",
        ["ruijieK9"],
    ),
    (
        "requirepass redisKhoa9",
        ["redisKhoa9"],
    ),
    (
        "smbclient //nas/x -U trung%smbKhoa5",
        ["smbKhoa5"],
    ),
    (
        'echo "root:RootMoi88" | chpasswd',
        ["RootMoi88"],
    ),
    (
        "plink -pw plinkK0 root@x",
        ["plinkK0"],
    ),
    (
        "docker login -u a -p dockK00 reg",
        ["dockK00"],
    ),
    (
        "esxcli system snmp set --communities gsEsxi",
        ["gsEsxi"],
    ),
]


class SecretTests(SimpleTestCase):
    def test_forms_found_by_qa(self):
        for text, values in FROM_QA:
            shown = secrets.redact(text)
            for value in values:
                with self.subTest(text):
                    self.assertNotIn(value, shown)

    def test_every_vendor_config_is_redacted(self):
        for text, hidden in CONFIGS:
            clean = secrets.redact(text)
            for value in hidden:
                with self.subTest(value=value):
                    self.assertNotIn(value, clean)
            self.assertIn(secrets.HIDDEN, clean)

    def test_notes_typed_by_people(self):
        for text, value in (*NOTES, *MORE):
            with self.subTest(text=text):
                self.assertTrue(secrets.find(text))
                self.assertNotIn(value, secrets.redact(text))

    def test_normal_sentences_are_left_alone(self):
        for text in HARMLESS:
            with self.subTest(text=text):
                self.assertEqual(secrets.redact(text), text)

    def test_line_number_points_at_the_secret(self):
        found = secrets.find("# Ghi chú\n\nVLAN 10\nMật khẩu: Hoa-Sen-88\n")
        self.assertEqual([secret.line for secret in found], [4])

    def test_wrapped_lines(self):
        """RouterOS ngắt dòng bằng dấu \\, có khi ngay sau password= hoặc giữa mật khẩu."""
        for text, hidden, line in (
            ("add name=kho password=\\\n    Mat-Khau-Rat-Dai service=l2tp\n", ["Mat-Khau"], 2),
            ('add name=a \\\r\n    comment=b passphrase=\\\r\n    "Khoa dai"\n', ["Khoa dai"], 3),
            (
                'set wpa2-pre-shared-key="Bi Mat Dau\\\n    \\\n   Phan Cuoi" x=1',
                ["Dau", "Cuoi"],
                1,
            ),
            ("sshpass \\\n  -p Kho-Lua-77 \\\n  ssh may\n", ["Kho-Lua-77"], 2),
        ):
            with self.subTest(text=text):
                shown = secrets.redact(text)
                for value in hidden:
                    self.assertNotIn(value, shown)
                    self.assertNotIn(value, Masker(KNOWN).mask(text).text)
                self.assertEqual(shown.count("\n"), text.count("\n"))
                self.assertEqual(secrets.find(text)[0].line, line)
                self.assertEqual(secrets.redact(shown), shown)
        self.assertIn("service=l2tp", secrets.redact("password=\\\n    Mat-Khau-88 service=l2tp"))

    def test_redacting_twice_changes_nothing(self):
        for text, _ in (*CONFIGS, *NOTES):
            once = secrets.redact(text)
            self.assertEqual(secrets.redact(once), once)

    def test_long_hostile_text_stays_fast(self):
        samples = [
            "mật khẩu " * 20_000,
            "a" * 300_000,
            "password" * 30_000,
            "mk:" * 60_000,
            "|" * 200_000,
            "x-" * 100_000 + "password",
            "username a " * 20_000,
            ("snmp-server user " * 20 + "\n") * 500,
            "mysql " * 20_000,
            "://" * 60_000,
            "-----BEGIN PRIVATE KEY-----" * 5_000,
        ]
        for text in samples:
            with self.subTest(text=text[:20]):
                start = monotonic()
                secrets.find(text)
                # Bình thường dưới 1 giây. Để rộng vì máy kiểm tra có lúc tải nặng.
                self.assertLess(monotonic() - start, 10)

    def test_line_numbers(self):
        text = "a\npassword=Hoa-Sen-88\n\nb\nsecret=Bi-Mat-99 password=Kho-Lua-77\n"
        self.assertEqual([secret.line for secret in secrets.find(text)], [2, 5, 5])


class MaskTests(SimpleTestCase):
    def test_mixed_case_word_with_digits_is_hidden(self):
        masked = Masker({}).mask("khoá mới vtyMk99, máy iPhone15, cổng GigabitEthernet0/1").text
        self.assertNotIn("vtyMk99", masked)
        self.assertIn("iPhone15", masked)
        self.assertIn("GigabitEthernet0/1", masked)

    def test_secrets_never_reach_the_ai(self):
        for text, hidden in (*CONFIGS, *((text, [value]) for text, value in (*NOTES, *MORE))):
            masker = Masker(KNOWN)
            result = masker.mask(text)
            self.assertFalse(result.blocked)
            for value in hidden:
                with self.subTest(value=value):
                    self.assertNotIn(value, result.text)
                    # Không có đường lấy lại bí mật từ bảng nhãn.
                    self.assertNotIn(value, str(masker.labels))

    def test_identities_become_labels_and_come_back(self):
        masker = Masker(KNOWN)
        text = (
            "SW-KHO-2 tại Chi nhánh 1 mất kết nối với fg-truso, 10.10.5.23 tới 8.8.8.8, "
            "anh Bình 0903 123 456, binh@congty.vn, 00:1a:2b:3c:4d:5e, nas01.congty.local"
        )
        result = masker.mask(text)
        for value in (
            "SW-KHO", "Chi nhánh 1", "fg-truso", "10.10.5", "8.8.8.8", "Bình", "0903", "congty",
            "00:1a",
        ):  # fmt: skip
            self.assertNotIn(value, result.text)
        self.assertIn("].23", result.text)
        self.assertEqual(masker.reveal(result.text), text)

    def test_one_device_keeps_one_label_for_the_whole_chat(self):
        masker = Masker(KNOWN)
        first = masker.mask("SW-KHO lỗi cổng 5").text
        # Lần sau dựng lại từ bảng nhãn đã lưu.
        later = Masker(KNOWN, labels=masker.labels)
        self.assertEqual(later.mask("SW-KHO lỗi cổng 5").text, first)
        self.assertNotEqual(later.mask("NAS-TRUSO lỗi cổng 5").text, first)

    def test_same_network_is_still_visible(self):
        text = Masker().mask("10.10.5.23 ping 10.10.5.1 đạt, 10.10.6.1 lỗi").text
        self.assertEqual(text, "[MANG-1].23 ping [MANG-1].1 đạt, [MANG-2].1 lỗi")

    def test_fake_label_in_a_log_is_not_a_label(self):
        masker = Masker(KNOWN)
        masker.mask("SW-KHO")
        result = masker.mask("banner của kẻ xấu ghi [THIETBI-1]")
        self.assertNotIn("SW-KHO", masker.reveal(result.text))

    def test_free_text_in_config_is_dropped(self):
        for text in (
            ' set comments "gọi anh Bình khi hỏng"',
            "interface Gi0/1\n description noi kho tang 2",
            '/ip address add address=10.1.1.1/24 comment="line cua ke toan"',
        ):
            result = Masker().mask(text).text
            self.assertIn("GHICHU", result)
            for word in ("Bình", "kho tang", "ke toan"):
                self.assertNotIn(word, result)

    def test_useful_words_survive(self):
        text = (
            "ipsec,error phase1 negotiation failed due to time up, UDP 500, VLAN 30, version 7.24.8"
        )
        self.assertEqual(Masker(KNOWN).mask(text).text, text)

    def test_lost_network_typed_without_accents_is_not_a_password(self):
        """QA-65: "mat mang" bắt đầu giống "mat ma", bản không dấu của "mật mã"."""
        for text in (
            "Chi nhanh dang mat mang, SW-KHO khong tra loi",
            "mat mang roi, xem SW-KHO giup",
            "mat may chu nao vay, SW-KHO con chay khong",
        ):
            with self.subTest(text=text):
                result = Masker(KNOWN).mask(text).text
                self.assertIn("[THIETBI-", result)
                self.assertNotIn("BIMAT", result)
        self.assertNotIn("Kho@99", Masker(KNOWN).mask("mat ma tu Kho@99").text)
        self.assertNotIn("246810", Masker(KNOWN).mask("mat ma: 246810").text)

    def test_names_typed_without_accents_are_hidden(self):
        masker = Masker({"DIADIEM": ["Chi nhánh Đà Nẵng"], "NGUOI": ["Hà"]})
        result = masker.mask("chi nhanh da nang mat mang, Chi nhánh Đà Nẵng ha tang on").text
        self.assertEqual(result, "[DIADIEM-1] mat mang, [DIADIEM-1] ha tang on")
        self.assertEqual(masker.labels, {"DIADIEM-1": "Chi nhánh Đà Nẵng"})

    def test_random_looking_string_is_hidden(self):
        self.assertNotIn("Zx9", Masker().mask("chuỗi lạ Zx9kQ2vLm8Rt4Wp7Yb3Nc6Hd").text)

    def test_long_text_stays_fast(self):
        start = monotonic()
        Masker(KNOWN).mask("10.10.5.23 SW-KHO user admin password abc123 a@b.vn\n" * 4000)
        for text in ("a." * 50_000, "a-" * 50_000, "1:" * 50_000, "a@" * 50_000, "0" * 100_000):
            Masker(KNOWN).mask(text)
        self.assertLess(monotonic() - start, 10)
