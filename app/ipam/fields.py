import ipaddress

from django.core.exceptions import ValidationError
from django.db import models

WRONG = "Dải IP chưa đúng. Ví dụ: 10.10.0.0/24"


def read_network(text):
    try:
        return ipaddress.ip_network(str(text).strip())
    except ValueError:
        pass
    try:
        right = ipaddress.ip_network(str(text).strip(), strict=False)
    except ValueError:
        raise ValidationError(WRONG) from None
    raise ValidationError(f"Địa chỉ đầu dải chưa đúng, có phải anh cần {right}?")


class NetworkField(models.Field):
    """Dải IP, dùng kiểu cidr có sẵn của PostgreSQL. Trong Python là ip_network."""

    def db_type(self, connection):
        return "cidr"

    def to_python(self, value):
        if value is None or isinstance(value, ipaddress.IPv4Network | ipaddress.IPv6Network):
            return value
        return read_network(value)

    def from_db_value(self, value, expression, connection):
        return ipaddress.ip_network(value) if isinstance(value, str) else value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return None if value is None else str(value)

    def get_db_prep_value(self, value, connection, prepared=False):
        return value if value is None else str(value)

    def get_placeholder(self, value, compiler, connection):
        return "%s::cidr"

    def value_to_string(self, obj):
        return str(self.value_from_object(obj))


@NetworkField.register_lookup
class HoldsAddress(models.Lookup):
    """network__chua="10.0.0.5": dải có chứa địa chỉ này."""

    lookup_name = "chua"
    prepare_rhs = False

    def get_db_prep_lookup(self, value, connection):
        return "%s::inet", [str(value)]

    def as_sql(self, compiler, connection):
        left, left_params = self.process_lhs(compiler, connection)
        right, right_params = self.process_rhs(compiler, connection)
        return f"{left} >>= {right}", [*left_params, *right_params]


@NetworkField.register_lookup
class OverlapsNetwork(models.Lookup):
    """network__chong="10.0.0.0/24": hai dải có địa chỉ chung."""

    lookup_name = "chong"
    prepare_rhs = False

    def get_db_prep_lookup(self, value, connection):
        return "%s::cidr", [str(value)]

    def as_sql(self, compiler, connection):
        left, left_params = self.process_lhs(compiler, connection)
        right, right_params = self.process_rhs(compiler, connection)
        return f"{left} && {right}", [*left_params, *right_params]
