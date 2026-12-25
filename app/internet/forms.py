from django import forms

from core.forms import NfcMixin

from .models import MOST_TARGETS, NetSettings, is_outside


class NetSettingsForm(NfcMixin, forms.ModelForm):
    places = forms.CharField(
        label="Nơi ping tới, mỗi dòng một IP",
        max_length=200,
        widget=forms.Textarea(attrs={"rows": 3, "spellcheck": "false"}),
        help_text=f"Từ 1 tới {MOST_TARGETS} IP ngoài Internet.",
        error_messages={"required": "Nhập ít nhất một IP"},
    )
    server = forms.TypedChoiceField(
        label="Máy chủ đo tốc độ", required=False, coerce=int, empty_value=None
    )

    class Meta:
        model = NetSettings
        fields = ["is_on", "first_at", "second_at", "server", "plan_down", "plan_up"]
        labels = {
            "is_on": "Tự đo tốc độ theo hai giờ trên",
            "first_at": "Giờ đo thứ nhất",
            "second_at": "Giờ đo thứ hai",
            "plan_down": "Gói cước, tải xuống (Mbps)",
            "plan_up": "Gói cước, tải lên (Mbps)",
        }
        widgets = {
            name: forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
            for name in ("first_at", "second_at")
        }
        error_messages = {"first_at": {"required": "Nhập giờ đo", "invalid": "Giờ chưa đúng"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        servers = [(str(key), name) for key, name in self.instance.servers]
        chosen = self.instance.server
        if chosen and str(chosen) not in dict(servers):
            servers.append((str(chosen), f"Máy chủ số {chosen}"))
        self.fields["server"].choices = [("", "Tự chọn máy chủ nhanh nhất"), *servers]
        self.initial["places"] = "\n".join(self.instance.targets)

    def clean_places(self):
        found = list(dict.fromkeys(self.cleaned_data["places"].replace(",", " ").split()))
        for address in found:
            if not is_outside(address):
                raise forms.ValidationError(f"{address} không phải IP ngoài Internet")
        if len(found) > MOST_TARGETS:
            raise forms.ValidationError(f"Nhiều nhất {MOST_TARGETS} IP")
        return found

    def save(self, commit=True):
        self.instance.targets = self.cleaned_data["places"]
        self.instance.pk = 1
        return super().save(commit)
