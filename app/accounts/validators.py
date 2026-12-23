"""Quy tắc mật khẩu của Django, thông báo bằng tiếng Việt."""

from django.contrib.auth import password_validation as rules
from django.core.exceptions import ValidationError


def _say(rule, message):
    class Rule(rule):
        def validate(self, password, user=None):
            try:
                super().validate(password, user)
            except ValidationError:
                raise ValidationError(message) from None

    return Rule


MinLength = _say(rules.MinimumLengthValidator, "Mật khẩu cần từ 12 ký tự")
NotCommon = _say(rules.CommonPasswordValidator, "Mật khẩu này quá phổ biến, dễ bị đoán")
NotNumeric = _say(rules.NumericPasswordValidator, "Mật khẩu không được chỉ toàn số")
NotSimilar = _say(rules.UserAttributeSimilarityValidator, "Mật khẩu quá giống tên đăng nhập")
