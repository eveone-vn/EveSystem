from django import forms
from django.db.models import Q
from django.utils import timezone

from access.catalog import FULL
from access.people import can_work, workers
from access.rights import rights_of
from core.forms import FreshMixin, NfcMixin
from inventory.models import Device

from .models import Task, TaskNote

NO_DEVICE = "0"
SAFE_HINT = "Không ghi mật khẩu vào đây."
TIME = {"input_formats": ["%H:%M", "%H:%M:%S"], "required": False}


def _time_field(label):
    return forms.TimeField(
        label=label,
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        error_messages={"invalid": "Giờ không đúng, ví dụ 09:30"},
        **TIME,
    )


def date_field(label, **kwargs):
    return forms.DateField(
        label=label,
        input_formats=["%Y-%m-%d", "%d/%m/%Y"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"invalid": "Ngày không đúng", "required": "Chọn ngày"},
        **kwargs,
    )


class PlaceMixin:
    """Ô chọn thiết bị, kéo theo địa điểm. Dùng chung cho việc, kế hoạch."""

    SITE_HINT = "Chỉ cần khi việc không gắn thiết bị."

    def setup_place(self):
        current = self.instance.device_id
        devices = Device.objects.filter(Q(is_active=True) | Q(pk=current)).select_related("site")
        self._devices = {str(d.pk): d for d in devices}
        # Bắt buộc chọn, kể cả khi việc không gắn thiết bị, để không bỏ sót.
        self.fields["device"] = forms.ChoiceField(
            label="Thiết bị",
            choices=[
                ("", "Chọn thiết bị"),
                (NO_DEVICE, "Không gắn thiết bị"),
                *((pk, f"{d.name}, {d.site.name}") for pk, d in self._devices.items()),
            ],
            error_messages={
                "required": "Chọn thiết bị, hoặc chọn Không gắn thiết bị",
                "invalid_choice": "Thiết bị này không có trong danh sách",
            },
        )
        if self.instance.pk:
            self.initial["device"] = str(current or NO_DEVICE)
        self.fields["site"].empty_label = "Không ghi địa điểm"

    def clean(self):
        data = super().clean()
        if "device" in data:
            chosen = self._devices.get(data["device"])
            keep = chosen is not None and chosen.pk == self.instance.device_id
            if chosen is not None:
                # Thiết bị không đổi thì giữ địa điểm đã ghi lúc đầu.
                data["site"] = self.instance.site if keep else chosen.site
            self.instance.device = chosen
        return data


class GiveMixin:
    """Ô Giao cho. Người không được giao việc cho người khác thì không có ô này.

    Đứng trước PlaceMixin, vì địa điểm phải lấy theo thiết bị xong rồi mới kiểm người nhận.
    """

    def setup_people(self, by):
        current = self.instance.assignee
        rights = rights_of(by)
        others = workers() if rights.level("cv") >= FULL else []
        self._workers = {str(user.pk): user for user in {current, by, *others}}
        if len(self._workers) < 2:
            return
        self._by = rights
        self.fields["assignee"] = forms.ChoiceField(
            label="Giao cho",
            choices=sorted(
                ((pk, user.shown_name) for pk, user in self._workers.items()),
                key=lambda row: row[1],
            ),
            initial=str(current.pk),
            required=False,
            error_messages={"invalid_choice": "Người này không còn trong danh sách"},
        )

    def clean_assignee(self):
        return self._workers.get(self.cleaned_data["assignee"], self.instance.assignee)

    def clean(self):
        data = super().clean()
        user = data.get("assignee")
        if user is None or user == self.instance.assignee:
            return data
        site = data.get("site")
        if user != self._by.user and self._by.level("cv", site.pk if site else None) < FULL:
            self.add_error("assignee", "Tài khoản này không giao được việc ở chi nhánh này")
        elif not can_work(user, site):
            self.add_error("assignee", f"{user.shown_name} không được giao chi nhánh này")
        else:
            self.instance.assignee = user
        return data


class TaskForm(NfcMixin, GiveMixin, PlaceMixin, forms.ModelForm):
    """Phần chung của ghi nhanh, sửa việc: loại, thiết bị, nội dung, thời gian, kết quả."""

    kind = forms.ChoiceField(
        label="Loại việc",
        choices=Task.Kind.choices,
        widget=forms.RadioSelect,
        error_messages={"required": "Chọn một loại việc", "invalid_choice": "Chọn một loại việc"},
    )
    start_time = _time_field("Bắt đầu")
    end_time = _time_field("Kết thúc")
    overnight = forms.BooleanField(label="Làm qua nửa đêm, kết thúc vào hôm sau", required=False)

    class Meta:
        model = Task
        fields = ["kind", "title", "site", "start_time", "end_time", "result"]
        widgets = {
            "title": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Ví dụ: Khởi động lại switch vì mất mạng tầng 1",
                }
            ),
            "result": forms.Textarea(attrs={"rows": 4}),
        }
        help_texts = {
            "title": SAFE_HINT,
            "result": SAFE_HINT,
            "site": PlaceMixin.SITE_HINT,
        }
        error_messages = {
            "title": {
                "required": "Ghi nội dung việc đã làm",
                "max_length": "Dài quá 200 ký tự, phần chi tiết ghi vào ô Kết quả",
            },
            "result": {"max_length": "Dài quá 4.000 ký tự"},
        }

    def __init__(self, *args, by, **kwargs):
        super().__init__(*args, **kwargs)
        self.by = by
        self.setup_place()
        self.setup_people(by)
        for name in ("title", "result"):
            # Ô nhiều dòng gửi xuống dòng thành 2 ký tự nên máy chủ là nơi đếm đúng.
            self.fields[name].widget.attrs.pop("maxlength", None)

        task = self.instance
        self.initial["overnight"] = bool(
            task.start_time and task.end_time and task.end_time < task.start_time
        )

    @property
    def asks_overnight(self):
        """Chỉ hỏi khi giờ kết thúc nhỏ hơn giờ bắt đầu, để biểu mẫu thường ngày vẫn gọn."""
        return self.initial["overnight"] or "overnight" in self.data or self._backwards

    _backwards = False

    def clean_title(self):
        return " ".join(self.cleaned_data["title"].split())

    def clean(self):
        data = super().clean()
        start, end = data.get("start_time"), data.get("end_time")
        self._backwards = bool(start and end and end < start)
        if self._backwards and not data.get("overnight"):
            self.add_error(
                "end_time", "Nhỏ hơn giờ bắt đầu. Làm qua nửa đêm thì đánh dấu ô bên dưới"
            )
        return data


class QuickForm(TaskForm):
    day = date_field("Ngày")
    done = forms.BooleanField(
        label="Đã làm xong, chốt luôn",
        help_text="Việc đã chốt không sửa được, chỉ ghi bổ sung.",
        required=False,
        initial=True,
    )

    def __init__(self, *args, version=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("day", timezone.localdate())
        self.version = version
        if version:
            # Việc có các bước thì phải làm từng bước rồi mới chốt.
            del self.fields["done"]
            self.fields["title"].error_messages["required"] = "Ghi nội dung việc"
            self.fields["day"].label = "Hạn"

    def clean(self):
        data = super().clean()
        day = data.get("day")
        if data.get("done") and day and day > timezone.localdate():
            self.add_error("day", "Việc đã làm xong thì ngày không thể sau hôm nay")
        return data

    def save(self, commit=True):
        task, day = self.instance, self.cleaned_data["day"]
        task.due_on = day
        if self.version:
            task.copy_steps(self.version)
        elif self.cleaned_data["done"]:
            task.worked_on = day
            task.close(self.by)
        else:
            task.is_started = day <= timezone.localdate()
            task.save()
        return task


class EditForm(FreshMixin, TaskForm):
    due_on = date_field("Hạn")
    worked_on = date_field("Ngày làm", required=False)

    class Meta(TaskForm.Meta):
        fields = [*TaskForm.Meta.fields, "due_on", "worked_on"]

    def clean_worked_on(self):
        day = self.cleaned_data["worked_on"]
        if day and day > timezone.localdate():
            raise forms.ValidationError("Ngày làm không thể sau hôm nay")
        return day

    def save(self, commit=True):
        task = self.instance
        if task.worked_on or task.start_time or task.result:
            task.is_started = True
        task.save()
        return task


class CancelForm(NfcMixin, forms.Form):
    reason = forms.CharField(
        label="Lý do",
        max_length=300,
        help_text="Ví dụ: tạo nhầm, nhà cung cấp đã tự xử lý.",
        error_messages={"required": "Ghi lý do", "max_length": "Dài quá 300 ký tự"},
    )

    def clean_reason(self):
        return " ".join(self.cleaned_data["reason"].split())


class NoteForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = TaskNote
        fields = ["text"]
        labels = {"text": "Nội dung bổ sung"}
        help_texts = {"text": f"Lưu rồi thì không sửa được. {SAFE_HINT}"}
        widgets = {"text": forms.Textarea(attrs={"rows": 3})}
        error_messages = {
            "text": {"required": "Ghi nội dung bổ sung", "max_length": "Dài quá 4.000 ký tự"}
        }
