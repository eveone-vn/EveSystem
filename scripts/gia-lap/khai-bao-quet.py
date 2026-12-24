"""Khai báo phạm vi quét cho lượt chạy thử: một dải 16 địa chỉ, một dải chưa có văn bản đồng ý."""

import ipaddress
import os
from datetime import time, timedelta

from accounts.models import User
from brain.models import Document
from django.utils import timezone
from scans.models import Greenbone
from scans.runner import enqueue
from security.models import ScanExclusion, ScanRange, ScanSettings

user = User.objects.first()
letter = Document.objects.create(
    name="Dong y quet.pdf", file="x", size=1, digest="a" * 64, author=user
)
ScanSettings.objects.create(pk=1, days=list(range(7)), start=time(0), end=time(23, 59, 59))
ScanExclusion.objects.create(network=f"{os.environ['LOAI_TRU']}/32", reason="May de treo")
signed = {"consent": letter, "signed_by": "Giam doc"}
signed["valid_until"] = timezone.localdate() + timedelta(days=30)
network = ipaddress.ip_network(f"{os.environ['YEU']}/28", strict=False)
# Dải chưa có văn bản xếp hàng trước: phải tự dừng, không gửi gói tin nào.
enqueue(ScanRange.objects.create(network="10.99.99.0/28"), user)
greenbone = Greenbone(host=os.environ["GMP_IP"], mark=os.environ["GMP_MARK"], username="evesystem")
greenbone.set_password("mat-khau-gmp")
greenbone.save()
enqueue(ScanRange.objects.create(network=str(network), depth="deep", **signed), user)
