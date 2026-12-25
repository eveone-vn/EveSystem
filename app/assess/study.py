"""Bản đánh giá của một địa điểm: điểm, hạng mục, phương án đang chọn. Các trang, file xuất, bộ chấm
lại hằng tháng cùng dùng."""

import hashlib
import json
from dataclasses import dataclass
from functools import cached_property

from django.utils import timezone

from ipam.models import Vlan

from . import items as catalogue
from . import score
from .criteria import BAD, GOOD, UNKNOWN, num
from .facts import Facts
from .models import Choice, Score


@dataclass
class Plan:
    """Một trong ba phương án, chưa tính phần bỏ bớt, thêm vào."""

    tier: int
    name: str
    card: score.Card
    bought: int
    config: int
    # Tiêu chí còn lại sau khi làm xong.
    left: list
    is_current: bool


@dataclass
class Stage:
    number: int
    name: str
    about: str
    items: list
    points: int | None


def count_bought(items):
    return sum(item.count for item in items if item.is_bought)


class Study:
    def __init__(self, site, need=None, now=None):
        self.site = site
        self.facts = Facts(site, need, now=now)
        self.choice = Choice.objects.filter(site=site).first() or Choice(site=site)

    @cached_property
    def results(self):
        return score.look_all(self.facts)

    @cached_property
    def by_key(self):
        return {row.key: row for row in self.results}

    @cached_property
    def items(self):
        return catalogue.build(self.facts, self.results)

    @cached_property
    def keys(self):
        """Mã các hạng mục đang chọn."""
        choice = self.choice
        return catalogue.pick(self.items, choice.tier, choice.dropped, choice.added)

    @property
    def chosen(self):
        return [item for item in self.items if item.key in self.keys]

    def card(self, keys=()):
        """Điểm sau khi làm xong các hạng mục này."""
        return score.card(self.facts, self.results, catalogue.solved(self.items, set(keys)))

    @property
    def is_complete(self):
        """Đọc được số liệu giám sát lúc chấm hay không."""
        return bool(self.results) and not self.facts.is_down

    @cached_property
    def now(self):
        return self.card()

    @cached_property
    def after(self):
        return self.card(self.keys)

    @cached_property
    def plans(self):
        plans = []
        for tier, name in Choice.Tier.choices:
            keys = catalogue.pick(self.items, tier)
            picked = [item for item in self.items if item.key in keys]
            card = self.card(keys)
            left = [
                row
                for row in self.results
                if row.state in (BAD, UNKNOWN) and row.key not in card.solved
            ]
            plans.append(
                Plan(
                    tier,
                    name,
                    card,
                    count_bought(picked),
                    sum(not item.is_bought for item in picked),
                    left,
                    tier == self.choice.tier,
                )
            )
        return plans

    @property
    def changes(self):
        """Số hạng mục đã bỏ, đã thêm so với phương án."""
        plan = catalogue.pick(self.items, self.choice.tier)
        return len(plan ^ self.keys)

    @cached_property
    def stages(self):
        """Từng chặng, kèm điểm khi xong chặng đó cùng các chặng trước."""
        found, done = [], set()
        for number, (name, about, _) in catalogue.STAGES.items():
            rows = [item for item in self.chosen if item.stage == number]
            done |= {item.key for item in rows}
            found.append(Stage(number, name, about, rows, self.card(done).points))
        return found

    # ---- Giá do quản trị viên tự điền

    def price(self, item):
        return self.choice.prices.get(item.key)

    @cached_property
    def total(self):
        """(tổng tiền đã có giá, số hạng mục chọn mua mà chưa có giá)."""
        rows = [item for item in self.chosen if item.is_bought]
        prices = [(self.price(item), item.count) for item in rows]
        return (
            sum(price * count for price, count in prices if price),
            sum(not price for price, _ in prices),
        )


def total_text(study):
    money, missing = study.total
    if not money:
        return "chưa có giá, anh điền theo báo giá"
    more = f", còn {missing} hạng mục chưa có giá" if missing else ""
    return f"{num(money)} đồng{more}"


def mark(facts):
    """Dấu của mọi thứ quyết định điểm mà không phải số đo: sơ đồ, vùng, nhu cầu, bộ tiêu chí."""
    need, book, net = facts.need, facts.book, facts.net
    parts = [
        [(row.pk, row.kind, row.vendor, row.model, row.rack_id) for row in facts.devices],
        sorted((row.a_id, row.b_id, row.kind) for row in net.links),
        sorted((row.device_id, row.name) for row in net.lines),
        sorted((row.pk, row.trust, [vlan.pk for vlan in row.vlans.all()]) for row in facts.zones),
        sorted(Vlan.objects.filter(site=facts.site).values_list("pk", flat=True)),
        [
            str(getattr(need, field.name))
            for field in need._meta.concrete_fields
            if field.name != "id"
        ],
        [book.weights, book.factors, book.off],
        sorted((key, row.is_good, str(row.on)) for key, row in facts.statements.items()),
    ]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def keep(study, now=None):
    """Ghi điểm của hôm nay. Trong ngày chấm lại thì thay số cũ."""
    now = now or timezone.now()
    card = study.now
    row, _ = Score.objects.update_or_create(
        site=study.site,
        day=timezone.localdate(now),
        defaults={
            "at": now,
            "points": card.points,
            "grade": card.grade,
            "results": card.states,
            "mark": mark(study.facts),
        },
    )
    return row


def carry_logs(study):
    """Bộ chạy nền không vào được kho nhật ký: giữ kết quả của lần chấm trước cho tiêu chí đó."""
    row = study.by_key.get("log")
    last = study.site.scores.order_by("-day").first()
    before = last.results.get("log") if last else None
    if row and row.state == UNKNOWN and before in (GOOD, BAD):
        row.found.state = before


def _height(points):
    return round(160 - 1.4 * points)


# Vạch ngang của đường điểm: (vị trí, số điểm).
GRID = [(_height(points), points) for points in (0, 25, 50, 75, 100)]


def score_line(scores):
    """[{x, y, điểm}] trong khung 600 x 180 để vẽ đường điểm. Khoảng cách theo đúng số ngày."""
    rows = [row for row in scores if row.points is not None]
    if len(rows) < 2:
        return []
    first, days = rows[0].day, (rows[-1].day - rows[0].day).days
    return [
        {
            "x": round(30 + 540 * (row.day - first).days / days),
            "y": _height(row.points),
            "score": row,
        }
        for row in rows
    ]
