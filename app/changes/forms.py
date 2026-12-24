from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Case, Q, Value, When

from core.forms import NfcMixin
from inventory.models import Device
from work.models import Task

from .models import Change

PEOPLE = ("requester", "approver", "performer")


def _moment():
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class ChangeForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Change
        fields = [
            "title",
            "kind",
            "devices",
            "task",
            "reason",
            "impact",
            "plan_start",
            "plan_end",
            *PEOPLE,
            "consulted",
            "rollback",
            "notified",
            "way_in",
            "backup_note",
        ]
        widgets = {
            "kind": forms.RadioSelect,
            "devices": forms.CheckboxSelectMultiple,
            "reason": forms.Textarea(attrs={"rows": 2}),
            "impact": forms.Textarea(attrs={"rows": 2}),
            "rollback": forms.Textarea(attrs={"rows": 3}),
            "plan_start": _moment(),
            "plan_end": _moment(),
            "title": forms.TextInput(attrs={"placeholder": "Ví dụ: Đổi đường VPN của Kho"}),
        }
        help_texts = {
            "impact": "Ai bị gián đoạn, trong bao lâu. Không có thì ghi Không ảnh hưởng.",
            "consulted": "Ví dụ: Quản lý kho, qua điện thoại 11:05.",
            "rollback": "Làm gì để về lại như cũ, mất bao lâu.",
            "notified": "Ví dụ: Thủ kho, qua Zalo 11:02. Không ai bị ảnh hưởng thì ghi như vậy.",
            "way_in": "Sai cấu hình mà mất kết nối thì vào bằng đường nào: dây console, "
            "Safe Mode của MikroTik, iDRAC, người ở tại chỗ.",
            "backup_note": "Chỉ ghi khi EveSystem không tự sao lưu được, "
            "ví dụ snapshot VM lúc 10:00, file backup trên NAS.",
        }
        error_messages = {
            "title": {"required": "Ghi nội dung thay đổi"},
            "devices": {"required": "Chọn ít nhất một thiết bị"},
            "reason": {"required": "Ghi lý do"},
            "impact": {"required": "Ghi ảnh hưởng, không có thì ghi Không ảnh hưởng"},
            "plan_start": {"required": "Chọn giờ làm", "invalid": "Giờ không đúng"},
            "plan_end": {"required": "Chọn giờ xong", "invalid": "Giờ không đúng"},
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = Change.Kind.choices
        mine = [device.pk for device in self.initial.get("devices") or []]
        devices = Device.objects.filter(Q(is_active=True) | Q(pk__in=mine)).select_related("site")
        first = Case(When(pk__in=mine, then=Value(0)), default=Value(1))
        self.fields["devices"].queryset = devices.order_by(first, "name")
        self.fields["devices"].label_from_instance = lambda d: f"{d.name}, {d.site.name}"
        tasks = Task.objects.kept().filter(Q(closed_at=None) | Q(pk=self.instance.task_id))
        self.fields["task"].queryset = tasks.order_by("due_on", "id")
        self.fields["task"].empty_label = "Không gắn việc nào"
        people = get_user_model().objects.filter(is_active=True).order_by("username")
        # Chỉ có một người thì không hỏi, tự điền tên người đang dùng.
        self.alone = people.count() < 2
        for name in PEOPLE:
            if self.alone:
                del self.fields[name]
                if not getattr(self.instance, f"{name}_id"):
                    setattr(self.instance, name, user)
            else:
                self.fields[name].queryset = people
                self.fields[name].empty_label = None
                self.initial.setdefault(name, user)
                self.initial[name] = self.initial[name] or user

    def clean(self):
        data = super().clean()
        start, end = data.get("plan_start"), data.get("plan_end")
        if start and end and end <= start:
            self.add_error("plan_end", "Giờ xong phải sau giờ bắt đầu")
        return data


class CloseForm(NfcMixin, forms.ModelForm):
    """Bước cuối: kiểm tra lại ra sao thì mới được đóng phiếu."""

    class Meta:
        model = Change
        fields = ["outcome", "result"]
        widgets = {"outcome": forms.RadioSelect, "result": forms.Textarea(attrs={"rows": 3})}
        help_texts = {"result": "Đã thử gì, số liệu ra sao. Ví dụ: VPN thông, trễ 12 ms."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, text in (("outcome", "Chọn kết quả"), ("result", "Ghi đã kiểm tra lại ra sao")):
            self.fields[name].required = True
            self.fields[name].error_messages["required"] = text
        self.fields["outcome"].choices = Change.Outcome.choices


class CancelForm(NfcMixin, forms.Form):
    reason = forms.CharField(
        label="Lý do huỷ", max_length=300, error_messages={"required": "Ghi lý do huỷ"}
    )
