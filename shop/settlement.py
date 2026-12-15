from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Settlement:
    paid: Decimal
    refunds: Decimal
    base: Decimal
    commission: Decimal
    payout: Decimal


def settle(paid, refunds, percentage):
    base = paid - refunds
    commission = (base * percentage / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Settlement(paid, refunds, base, commission, base - commission)
