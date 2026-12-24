from django import forms

from core.forms import NfcMixin

from . import content as contents
from .inputs import InputType
from .models import Playbook
from .rules import tidy

INPUT_FIELDS = ("o-ten", "o-hoi", "o-kieu", "o-chon")
STEP_FIELDS = ("b-hang", "b-ten", "b-lenh", "b-dat", "b-chu", "b-hoan-tac", "b-khong")
NEW_INPUT = {"key": "", "label": "", "type": "", "choices": []}
NEW_STEP = {
    "platform": "",
    "title": "",
    "command": "",
    "expect": contents.OK,
    "value": "",
    "undo": "",
    "no_undo": "",
}


def _line(text):
    return " ".join(text.replace("\0", "").split())


class PlaybookForm(NfcMixin, forms.Form):
    """Tên, mô tả nằm trong biểu mẫu. Ô nhập, các bước gửi lên thành những danh sách song song."""

    name = forms.CharField(
        label="Tên kịch bản",
        max_length=150,
        error_messages={"required": "Nhập tên kịch bản", "max_length": "Dài quá 150 ký tự"},
    )
    summary = forms.CharField(
        label="Dùng khi nào",
        max_length=300,
        required=False,
        error_messages={"max_length": "Dài quá 300 ký tự"},
    )
    # Bản đang nhìn khi bắt đầu sửa, để biết có ai sửa xen vào không.
    base = forms.IntegerField(widget=forms.HiddenInput, required=False, min_value=0)

    def __init__(self, *args, playbook=None, content=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.playbook = playbook
        self.level = None
        self.inputs_error = self.steps_error = ""
        self.wrong_row = None
        if self.is_bound:
            self.inputs = [self._input(*row) for row in self._rows(INPUT_FIELDS)]
            self.steps = [self._step(*row) for row in self._rows(STEP_FIELDS)]
        else:
            self.inputs = content["inputs"] if content else []
            self.steps = content["steps"] if content else []

    def _rows(self, names):
        lists = [self.data.getlist(name) for name in names]
        # Dòng để trống thì bỏ qua. Cột chọn luôn có giá trị nên không tính.
        for row in zip(*lists, strict=False):
            texts = [text for name, text in zip(names, row, strict=True) if name != "b-dat"]
            if any(text.strip() for text in texts):
                yield row

    @staticmethod
    def _input(key, label, kind, choices):
        listed = [_line(choice) for choice in choices.split(",")]
        return {
            "key": key.strip(),
            "label": _line(label),
            "type": kind,
            # Ô bị ẩn khi đổi kiểu vẫn được gửi lên, bỏ đi.
            "choices": [c for c in listed if c] if kind == InputType.CHOICE else [],
        }

    @staticmethod
    def _step(platform, title, command, expect, value, undo, no_undo):
        return {
            "platform": platform,
            "title": _line(title),
            "command": tidy(command),
            "expect": expect,
            "value": "" if expect == contents.OK else _line(value),
            "undo": tidy(undo),
            "no_undo": _line(no_undo),
        }

    @property
    def input_rows(self):
        return self.inputs

    @property
    def step_rows(self):
        return self.steps or [NEW_STEP]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        same = Playbook.objects.filter(name__iexact=name)
        if self.playbook:
            same = same.exclude(pk=self.playbook.pk)
        if same.exists():
            raise forms.ValidationError("Đã có kịch bản tên này")
        return name

    def clean_summary(self):
        return _line(self.cleaned_data["summary"])

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        self.content = {
            "name": data["name"],
            "summary": data["summary"],
            "inputs": self.inputs,
            "steps": self.steps,
        }
        try:
            self.level = contents.check(self.content)
        except contents.Problem as problem:
            if problem.where == "name":
                self.add_error("name", problem.message)
                return data
            self.wrong_row = (problem.where, problem.row)
            if problem.where == "inputs":
                self.inputs_error = problem.message
            else:
                self.steps_error = problem.message
            raise forms.ValidationError(problem.message) from None
        return data


class InputsForm(NfcMixin, forms.Form):
    """Ô nhập của một kịch bản, dựng theo nội dung của bản đang xem."""

    def __init__(self, content, data=None, **kwargs):
        super().__init__(data, **kwargs)
        self.content = content
        for field in content["inputs"]:
            name = f"o-{field['key']}"
            if field["choices"]:
                self.fields[name] = forms.ChoiceField(
                    label=field["label"],
                    choices=[(choice, choice) for choice in field["choices"]],
                    error_messages={"invalid_choice": "Chọn một giá trị trong danh sách"},
                )
            else:
                # strip=False: khoảng trắng, xuống dòng ở hai đầu cũng phải bị từ chối.
                self.fields[name] = forms.CharField(
                    label=field["label"],
                    strip=False,
                    error_messages={"required": "Chưa nhập"},
                    help_text=InputType(field["type"]).label,
                )

    @property
    def input_fields(self):
        return [self[f"o-{field['key']}"] for field in self.content["inputs"]]

    def clean(self):
        data = super().clean()
        raw = {field["key"]: data.get(f"o-{field['key']}") for field in self.content["inputs"]}
        if None not in raw.values():
            self.values, wrong = contents.clean_values(self.content, raw)
            for key, message in wrong.items():
                self.add_error(f"o-{key}", message)
        return data


class ValuesForm(InputsForm):
    """Xem thử lệnh của một hãng, chưa chọn thiết bị."""

    def __init__(self, content, platforms, data=None):
        super().__init__(content, data)
        self.fields["hang"] = forms.ChoiceField(
            label="Hãng", choices=[(p, p.label) for p in platforms]
        )
        self.order_fields(["hang"])
