"""Báo cho phần khác biết, để access không phải gọi thẳng sang alerts."""

from django.dispatch import Signal

# Có người xin duyệt một việc rủi ro: ask
asked = Signal()
# Yêu cầu đã có trả lời: ask
approved = Signal()
# Một nhân viên vừa kích hoạt xong: user
joined = Signal()
