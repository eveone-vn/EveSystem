"""Tự ghi nhật ký khi thêm, sửa, xoá một bảng.

Gắn @audited lên model. Lệnh ghi hàng loạt (bulk_create, QuerySet.update,
QuerySet.delete thì có tín hiệu nhưng update thì không) sẽ bị bỏ sót,
vì vậy dữ liệu nghiệp vụ phải lưu qua save().
"""

from os.path import commonprefix

from django.db.models.signals import post_delete, post_save, pre_save

from .log import record
from .models import AuditEvent

Action = AuditEvent.Action
SHOWN = 200


def _text(instance, field):
    if field.choices:
        value = getattr(instance, f"get_{field.name}_display")()
    else:
        value = getattr(instance, field.name)
    if value is None or value == "":
        return ""
    if value is True or value is False:
        return "có" if value else "không"
    return str(value)


def _is_private(instance):
    return getattr(instance, "is_private", False)


def _short(before, after):
    """Chữ dài thì chỉ giữ một đoạn, bắt đầu gần chỗ khác nhau đầu tiên."""
    if max(len(before), len(after)) <= SHOWN:
        return [before, after]
    same = len(commonprefix([before, after]))
    start = max(0, same - 40) if same > SHOWN - 40 else 0
    return [("…" if start else "") + text[start : start + SHOWN] for text in (before, after)]


def audited(*, ignore=(), secret=(), created=True):
    """ignore: trường không cần ghi. secret: chỉ ghi là có đổi, không ghi giá trị.

    created=False: không ghi lúc thêm, dùng cho dòng con luôn được thêm cùng dòng cha.
    Dòng có is_private là True thì chỉ ghi mã số, không ghi tên hay nội dung.
    """

    log_created = created

    def wrap(model):
        fields = [
            f for f in model._meta.concrete_fields if not f.primary_key and f.name not in ignore
        ]

        def label(instance):
            name = f"riêng số {instance.pk}" if _is_private(instance) else instance
            return f"{str(model._meta.verbose_name).capitalize()} {name}"

        def before_save(instance, raw=False, **_):
            instance._audit_before = None
            if not raw and not instance._state.adding:
                instance._audit_before = model._base_manager.filter(pk=instance.pk).first()

        def after_save(instance, created, raw=False, **_):
            if raw:
                return
            if created:
                if log_created:
                    record(Action.CREATE, label(instance), obj=instance)
                return
            before = instance._audit_before
            changes = {}
            for field in fields:
                if before is None or field.value_from_object(before) == field.value_from_object(
                    instance
                ):
                    continue
                name = str(field.verbose_name)
                hidden = field.name in secret or _is_private(instance)
                changes[name] = (
                    ["(ẩn)", "(ẩn)"]
                    if hidden
                    else _short(_text(before, field), _text(instance, field))
                )
            if changes:
                summary = f"{label(instance)}, trường {', '.join(changes)}"
                record(Action.UPDATE, summary, obj=instance, changes=changes)

        def after_delete(instance, **_):
            record(Action.DELETE, label(instance), obj=instance)

        key = f"audit:{model._meta.label}"
        pre_save.connect(before_save, sender=model, weak=False, dispatch_uid=key)
        post_save.connect(after_save, sender=model, weak=False, dispatch_uid=key)
        post_delete.connect(after_delete, sender=model, weak=False, dispatch_uid=key)
        return model

    return wrap
