"""Break down a single server's meter. All balances and boundaries are in bytes."""
from dataclasses import dataclass

GB = 1_000_000_000
RULES = {
    'base_carry': '先用基础流量，额外余额跨月保留',
    'base_reset': '先用基础流量，两项每月重置',
    'extra_carry': '先用额外套餐，额外余额跨月保留',
    'extra_reset': '先用额外套餐，两项每月重置',
}
DEFAULT_RULE = 'base_carry'


def base_bytes(p):
    return round((p.get('gb') or 0)*GB)


def extra_bytes(p):
    return round((p.get('extra_gb') or 0)*GB)


def priority(p):
    return p.get('rule', DEFAULT_RULE).startswith('extra')


def carries(p):
    return bool(extra_bytes(p) and not p.get('recharge') and p.get('rule', DEFAULT_RULE).endswith('carry'))


def prior_bytes(p):
    return p.get('prior_bytes', 0) if carries(p) else 0


@dataclass(frozen=True)
class Breakdown:
    base: int
    extra: int
    base_used: int | None
    extra_used: int | None
    over: int | None

    @property
    def used(self):
        if self.over is not None:
            return self.base_used + self.extra_used + self.over

    @property
    def limit(self):
        return self.base + self.extra


def split(p, metered, previous=None):
    """Prior use of a rolling add-on is never charged against the new month's base."""
    base, extra = base_bytes(p), extra_bytes(p)
    if metered is None:
        return Breakdown(base, extra, None, None, None)
    prior = prior_bytes(p) if previous is None else previous
    metered = max(0, int(metered))
    if priority(p):
        spent = min(extra-prior, metered)
        regular = min(base, metered-spent)
    else:
        regular = min(base, metered)
        spent = min(extra-prior, metered-regular)
    return Breakdown(base, extra, regular, prior+spent, metered-regular-spent)


def set_package(p, extra, unit, rule, month=None, prior=None, reset=False):
    """Return an edited profile without mutating any in-flight configuration."""
    p = dict(p)
    if rule not in RULES:
        raise ValueError('请指定扣费规则。')
    p.update(extra_gb=extra, extra_unit=unit, rule=rule)
    if not carries(p) or reset:
        p.pop('prior_bytes', None)
        p.pop('plan_month', None)
    if carries(p):
        if prior is not None:
            p['prior_bytes'] = prior
        if not 0 <= prior_bytes(p) <= extra_bytes(p):
            raise ValueError('上月末累计已用不能大于额外套餐总量，请先核对套餐。')
        if month:
            p.setdefault('plan_month', month)
    return p


def next_month(key):
    year, month = map(int, key.split('-'))
    return f'{year + (month == 12):04d}-{month%12+1:02d}'


def advance(p, month, ledger):
    """Account for each completed server month exactly once, including while offline."""
    if not carries(p) or not month:
        return False
    start = p.get('plan_month')
    if start == month:
        return False
    previous = prior_bytes(p)
    if start:
        if start > month:
            raise ValueError('服务器月份早于套餐记录，请核对服务器时间。')
        while start < month and previous < extra_bytes(p):
            if start not in ledger:
                raise ValueError(f'缺少 {start} 的流量记录，请在套餐设置中校准上月末累计已用。')
            previous = split(p, ledger[start], previous).extra_used
            start = next_month(start)
    p.update(plan_month=month, prior_bytes=previous)
    return True
