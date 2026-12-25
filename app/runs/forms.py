from django import forms
from django.utils import timezone

from access.catalog import FREE
from changes.models import Change
from core.forms import NfcMixin
from playbooks import content as contents
from playbooks.forms import InputsForm
from playbooks.rules import Level, Refused

from . import plan, ports
from .models import Grant, Proof, Schedule


def _names(choices):
    return [
        (choice.device.pk, f"{choice.device.name}, {choice.device.site.name}")
        for choice in choices
        if not choice.refusal
    ]


class DevicesMixin:
    """Ô chọn thiết bị, chỉ có những thiết bị đang chạy được."""

    def add_devices(self, choices):
        self.ready = {choice.device.pk: choice for choice in choices if not choice.refusal}
        self.fields["devices"] = forms.TypedMultipleChoiceField(
            label="Thiết bị",
            coerce=int,
            choices=_names(choices),
            widget=forms.CheckboxSelectMultiple,
            error_messages={
                "required": "Chọn ít nhất một thiết bị",
                "invalid_choice": "Có thiết bị chưa chạy được, xem danh sách bên dưới",
            },
        )

    @property
    def picked(self):
        """Đúng thứ tự trong danh sách, cũng là thứ tự chạy."""
        wanted = set(self.cleaned_data["devices"])
        return [choice for pk, choice in self.ready.items() if pk in wanted]


class RunForm(DevicesMixin, InputsForm):
    def __init__(self, content, choices, data=None, **kwargs):
        super().__init__(content, data, **kwargs)
        self.add_devices(choices)


class MinutesForm(forms.Form):
    """Thời hạn của quyền sắp cấp."""

    minutes = forms.TypedChoiceField(label="Thời hạn", coerce=int, choices=Grant.MINUTES)
    is_long_ok = forms.BooleanField(
        label="Tôi biết quá 2 giờ là dài: máy này mở sẵn thì ai cũng chạy lệnh được",
        required=False,
    )

    def clean(self):
        data = super().clean()
        if (data.get("minutes") or 0) > Grant.LONG and not data.get("is_long_ok"):
            self.add_error("is_long_ok", "Đánh dấu ô này hoặc chọn thời hạn ngắn hơn")
        return data


class GrantForm(DevicesMixin, MinutesForm):
    level = forms.ChoiceField(
        label="Mức",
        choices=[
            (Level.READ, "Chỉ đọc, dùng tài khoản Đọc cấu hình"),
            (Level.CHANGE, "Có thay đổi, dùng tài khoản Quản trị"),
        ],
        widget=forms.RadioSelect,
        initial=Level.READ,
    )

    def __init__(self, choices, data=None):
        super().__init__(data)
        self.add_devices(choices)
        self.order_fields(["devices", "level", "minutes", "is_long_ok"])

    def clean(self):
        data = super().clean()
        if self.errors or data["level"] != Level.CHANGE:
            return data
        sites = {choice.device.site_id for choice in self.picked}
        if self.guard.risk("cl", sites) != FREE:
            text = "Muốn chạy lệnh có thay đổi thì mở kịch bản, xin duyệt từng lần chạy"
            self.add_error("level", text)
            return data
        platforms = {choice.platform for choice in self.picked}
        ready = plan.choices(platforms, Level.CHANGE, only=data["devices"])
        for choice in ready:
            if choice.refusal:
                self.add_error("devices", f"{choice.device.name}: {choice.refusal}")
        return data


class ChangeForm(NfcMixin, forms.Form):
    """Phiếu thay đổi cho lần chạy: chọn phiếu có sẵn hoặc lập nhanh một phiếu."""

    change = forms.ModelChoiceField(
        label="Phiếu thay đổi",
        queryset=Change.objects.none(),
        required=False,
        empty_label="Lập phiếu mới từ các ô dưới đây",
    )
    reason = forms.CharField(label="Lý do", max_length=2000, required=False)
    impact = forms.CharField(
        label="Ảnh hưởng tới ai", max_length=2000, required=False, initial="Không ảnh hưởng"
    )
    notified = forms.CharField(
        label="Đã báo người bị ảnh hưởng",
        max_length=300,
        required=False,
        help_text="Không ai bị ảnh hưởng thì ghi như vậy.",
    )
    way_in = forms.CharField(
        label="Đường vào dự phòng nếu mất kết nối",
        max_length=300,
        required=False,
        help_text="Dây console, iDRAC, Safe Mode, người ở tại chỗ.",
    )
    NEEDED = ("reason", "impact", "notified", "way_in")

    def __init__(self, devices, data=None):
        super().__init__(data)
        ready = Change.objects.open().filter(approved_at__isnull=False, finished_at=None)
        for device in devices:
            ready = ready.filter(devices=device)
        self.fields["change"].queryset = ready

    def clean(self):
        data = super().clean()
        if not self.errors and not data["change"]:
            for name in self.NEEDED:
                if not data[name]:
                    self.add_error(name, "Ghi mục này, hoặc chọn một phiếu có sẵn")
        return data


class ProofRecordForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Proof
        fields = ["platform", "model", "firmware", "tested_on", "is_good", "note"]
        widgets = {
            "tested_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "note": forms.Textarea(attrs={"rows": 4}),
            "is_good": forms.RadioSelect(choices=[("True", "Đạt"), ("False", "Không đạt")]),
        }
        labels = {"is_good": "Kết quả"}
        help_texts = {
            "model": "Ví dụ: FortiGate 60F.",
            "firmware": "Đúng như thiết bị hiện, ví dụ v7.4.8 build2795.",
            "note": "Đã chạy lệnh nào, hoàn tác ra sao, rút dây giữa chừng thì thiết bị thế nào.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_good"] = forms.TypedChoiceField(
            label="Kết quả",
            coerce=lambda value: value == "dat",
            choices=[("dat", "Đạt, mở phần thay đổi"), ("khong", "Không đạt, khoá lại")],
            widget=forms.RadioSelect,
            error_messages={"required": "Chọn kết quả"},
        )

    def clean_tested_on(self):
        day = self.cleaned_data["tested_on"]
        if day > timezone.localdate():
            raise forms.ValidationError("Ngày thử không thể ở tương lai")
        return day


class ScheduleForm(DevicesMixin, InputsForm):
    cycle = forms.ChoiceField(label="Lặp lại", choices=Schedule.Cycle.choices, initial="day")
    weekday = forms.TypedChoiceField(
        label="Thứ, chỉ dùng cho lịch mỗi tuần", coerce=int, choices=Schedule.WEEKDAYS, initial=0
    )
    at = forms.TimeField(
        label="Lúc",
        initial="07:00",
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        help_text="Lịch mỗi giờ chỉ dùng số phút.",
        error_messages={"required": "Chọn giờ", "invalid": "Giờ không đúng"},
    )

    def __init__(self, content, choices, schedule, data=None):
        initial = {}
        if schedule.pk:
            initial = {f"o-{key}": value for key, value in schedule.values.items()}
            initial |= {name: getattr(schedule, name) for name in ("cycle", "weekday", "at")}
            initial["devices"] = list(schedule.devices.values_list("pk", flat=True))
        super().__init__(content, data, initial=initial)
        self.schedule = schedule
        self.add_devices(choices)

    def save(self):
        row, data = self.schedule, self.cleaned_data
        row.values = self.values
        row.cycle, row.weekday, row.at = data["cycle"], data["weekday"], data["at"]
        row.next_at = row.after(timezone.now())
        row.save()
        row.devices.set(data["devices"])
        return row


def check_lines(version, picked, values):
    """Lệnh của từng thiết bị đã chọn. Có thể raise playbooks.rules.Refused."""
    rows = [
        {"choice": choice, "lines": plan.lines(version.content, choice.platform, values)}
        for choice in picked
    ]
    for row in rows:
        if problem := ports.refusal(row["choice"].device, row["lines"]):
            raise Refused(f"{row['choice'].device.name}: {problem}")
    return rows


def digest_of(shown):
    """Mã băm của đúng những gì đang hiện, để lệnh được duyệt trùng lệnh đã xem."""
    return contents.digest([[row["choice"].device.pk, row["lines"]] for row in shown])
