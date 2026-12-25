from datetime import date

from django.db import migrations

CISCO = "https://www.cisco.com/c/en/us/products/collateral"
SWITCHES = f"{CISCO}/switches"
FORTI_NEW = "https://endoflife.ai/article-fortinet-hardware-eol-december-2026"
FORTI_OLD = "https://datacenter360.ca/fortinet/eol-models/"
ARUBA = "https://endoflife.ai/article-aruba-2530-end-of-support"

# Tra ngày 25/12/2026. Hãng có thể đổi ngày, quản trị viên sửa được trong bảng vòng đời.
FORTINET = {
    FORTI_NEW: {
        "60E": (2026, 12, 29),
        "60E-POE": (2027, 10, 14),
        "60E-DSL": (2028, 5, 17),
        "30E": (2027, 3, 31),
        "50E": (2027, 3, 31),
        "60F": (2032, 1, 13),
        "600E": (2032, 2, 13),
        "601E": (2032, 2, 13),
    },
    FORTI_OLD: {
        "60D": (2023, 9, 23),
        "61E": (2026, 7, 15),
        "70F": (2031, 5, 17),
        "80E": (2026, 8, 17),
        "81E": (2026, 11, 14),
        "90E": (2025, 4, 15),
        "91E": (2023, 5, 29),
        "100E": (2026, 8, 17),
        "101E": (2026, 7, 15),
        "100F": (2031, 4, 16),
        "101F": (2031, 4, 16),
        "140E": (2024, 3, 14),
        "200E": (2030, 10, 13),
        "201E": (2030, 10, 13),
    },
}
SG350 = f"{SWITCHES}/350-series-managed-switches/eos-eol-notice-c51-2442364.pdf"
SG250 = f"{SWITCHES}/250-series-smart-switches/eos-eol-notice-c51-2440268.html"
C3650 = f"{SWITCHES}/catalyst-3650-series-switches/eos-eol-notice-c51-744426-b.html"
OLD_X = f"{SWITCHES}/catalyst-3560-x-series-switches/eos-eol-notice-c51-736139.html"
C2960S = f"{SWITCHES}/catalyst-2960-series-switches/eos-eol-notice-c51-733348.html"
ASA08 = (
    "https://www.cisco.com/site/us/en/products/collateral/firewalls/"
    "asa-5500-series-next-generation-firewalls/eos-eol-notice-c51-744798.html"
)
CISCO_ROWS = [
    ("2960-X", (2027, 10, 31), f"{SWITCHES}/catalyst-2960-x-series-switches/eos-eol-notice-c51-744432.html"),
    ("2960+", (2026, 10, 31), f"{SWITCHES}/catalyst-2960-plus-series-switches/eos-eol-notice-c51-744423.html"),
    ("2960-S", (2020, 11, 30), C2960S),
    ("2960-SF", (2020, 11, 30), C2960S),
    ("2960-CX", (2029, 4, 30), f"{SWITCHES}/catalyst-2960-cx-series-switches/catalyst-2960-cx-series-switch-eol.html"),
    ("2960-L", (2026, 10, 31), f"{SWITCHES}/catalyst-2960-l-series-switches/eos-eol-notice-c51-744433.pdf"),
    ("3560-X", (2021, 10, 31), OLD_X),
    ("3750-X", (2021, 10, 31), OLD_X),
    ("3650", (2026, 10, 31), C3650),
    ("3850", (2025, 10, 31), f"{SWITCHES}/catalyst-3850-series-switches/eos-eol-notice-c51-743072.pdf"),
    ("C1000", (2030, 4, 30), f"{SWITCHES}/catalyst-1000-series-switches/catalyst-1000-series-switches-eol.pdf"),
    ("SG350", (2026, 10, 31), SG350),
    ("SF350", (2026, 10, 31), SG350),
    ("SG355", (2026, 10, 31), SG350),
    ("SF352", (2026, 10, 31), SG350),
    ("SG250", (2026, 10, 31), SG250),
    ("SF250", (2026, 10, 31), SG250),
    ("SG250X", (2026, 10, 31), SG250),
    ("ASA5506", (2026, 8, 31), f"{CISCO}/security/asa-5500-series-next-generation-firewalls/eos-eol-notice-c51-744797.html"),
    ("ASA5508", (2026, 8, 31), ASA08),
    ("ASA5516", (2026, 8, 31), ASA08),
]  # fmt: skip
ARUBA_ROWS = {
    (2026, 10, 31): ["J9777A", "JL356A"],
    (2027, 1, 31): ["J9772A", "J9775A", "JL354A", "JL355A", "JL357A"],
    (2027, 3, 31): ["J9773A", "J9776A"],
    (2027, 4, 30): ["J9774A"],
    (2028, 10, 31): [
        "J9778A",
        "J9779A",
        "J9780A",
        "J9781A",
        "J9782A",
        "J9783A",
        "JL070A",
    ],
}
SG250_NOTE = "SG250-08, SF250-24, SF250-48 bán ở EU, NA, UK: 31/07/2027"


def rows():
    for source, models in FORTINET.items():
        for model, day in models.items():
            note = "Nguồn khác ghi 01/05/2031" if model == "60F" else ""
            yield "Fortinet", model, day, source, note
    for model, day, source in CISCO_ROWS:
        yield "Cisco", model, day, source, SG250_NOTE if model in ("SG250", "SF250") else ""
    for day, models in ARUBA_ROWS.items():
        for model in models:
            yield "Aruba", model, day, ARUBA, "2530, 2540, ghi theo mã sản phẩm"


def fill(apps, schema_editor):
    LifeEnd = apps.get_model("assess", "LifeEnd")
    LifeEnd.objects.bulk_create(
        LifeEnd(vendor=vendor, model=model, ends_on=date(*day), source=source, note=note)
        for vendor, model, day, source, note in rows()
    )


class Migration(migrations.Migration):
    dependencies = [("assess", "0001_dau_tien")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
