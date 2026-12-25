from django import forms
from django.db.models import Q
from django.utils import timezone

from core.forms import NfcMixin
from work.forms import GiveMixin, PlaceMixin, date_field

from .models import Plan, Procedure

MAX_STEPS = 50
MAX_STEP_LENGTH = 200


def _clean_name(form, model, message):
    name = " ".join(form.cleaned_data["name"].split())
    if model.objects.filter(name__iexact=name).exclude(pk=form.instance.pk).exists():
        raise forms.ValidationError(message)
    return name


class ProcedureForm(NfcMixin, forms.ModelForm):
    """Tên, loại nằm trong biểu mẫu. Các bước gửi lên thành hai danh sách song song."""

    class Meta:
        model = Procedure
        fields = ["name", "kind"]
        help_texts = {"kind": "Loại được chọn sẵn khi tạo việc từ quy trình này."}
        error_messages = {
            "name": {"required": "Nhập tên quy trình", "max_length": "Dài quá 150 ký tự"}
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            texts = self.data.getlist("buoc")
            needs = self.data.getlist("bat-buoc")
            self.steps = [
                {"text": " ".join(text.replace("\0", "").split()), "required": need == "1"}
                for text, need in zip(texts, needs, strict=False)
            ]
        else:
            version = self.instance.current if self.instance.pk else None
            self.steps = version.steps if version else []
        self.steps_error = ""

    @property
    def step_rows(self):
        return self.steps or [{"text": "", "required": True}] * 3

    def clean_name(self):
        return _clean_name(self, Procedure, "Đã có quy trình tên này")

    def clean(self):
        data = super().clean()
        filled = [step for step in self.steps if step["text"]]
        if not filled:
            self.steps_error = "Ghi ít nhất một bước"
        elif len(filled) > MAX_STEPS:
            self.steps_error = f"Mỗi quy trình có tối đa {MAX_STEPS} bước"
        elif any(len(step["text"]) > MAX_STEP_LENGTH for step in filled):
            self.steps_error = f"Mỗi bước dài tối đa {MAX_STEP_LENGTH} ký tự"
        else:
            self.steps = filled
        if self.steps_error:
            raise forms.ValidationError(self.steps_error)
        return data


class PlanForm(NfcMixin, GiveMixin, PlaceMixin, forms.ModelForm):
    next_on = date_field("Lần tới")

    class Meta:
        model = Plan
        fields = ["name", "kind", "site", "procedure", "cycle", "next_on"]
        help_texts = {
            "site": PlaceMixin.SITE_HINT,
            "procedure": "Việc tạo ra có sẵn các bước của quy trình.",
        }
        error_messages = {
            "name": {"required": "Nhập tên kế hoạch", "max_length": "Dài quá 200 ký tự"},
            "kind": {"required": "Chọn loại việc"},
            "cycle": {"required": "Chọn chu kỳ"},
        }

    def __init__(self, *args, by, **kwargs):
        super().__init__(*args, **kwargs)
        self.setup_place()
        self.setup_people(by)
        self.order_fields(
            ["name", "kind", "device", "site", "assignee", "cycle", "next_on", "procedure"]
        )
        self.fields["kind"].choices = [("", "Chọn loại"), *Plan._meta.get_field("kind").choices]
        self.fields["cycle"].choices = [("", "Chọn chu kỳ"), *Plan.Cycle.choices]
        self.fields[
            "next_on"
        ].help_text = "Các lần sau tính từ ngày này theo chu kỳ, ví dụ cùng thứ trong tuần."
        self.fields["procedure"].queryset = Procedure.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.procedure_id)
        )
        self.fields["procedure"].empty_label = "Không dùng quy trình"

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_next_on(self):
        day = self.cleaned_data["next_on"]
        if "next_on" in self.changed_data and day < timezone.localdate():
            raise forms.ValidationError("Chọn hôm nay hoặc một ngày sau hôm nay")
        return day

    def save(self, commit=True):
        # Không đổi lịch thì giữ ngày gốc. Kế hoạch ngày 31 đang chờ tới 28/02 vẫn về lại ngày 31.
        if self.instance.pk is None or {"cycle", "next_on"} & set(self.changed_data):
            self.instance.anchor = self.cleaned_data["next_on"]
        return super().save(commit)
