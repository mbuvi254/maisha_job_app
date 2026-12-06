"""Decimal-only pricing. Round once, at the final whole-KES payable total."""
from decimal import Decimal,ROUND_HALF_UP


def quote_advert(rate,days,extension_only=False):
    minimum=int(rate['duration_days']);maximum=int(rate['maximum_days'])
    if isinstance(days,bool) or not isinstance(days,int) or days<(1 if extension_only else minimum) or days>maximum:
        raise ValueError(f'Choose {1 if extension_only else minimum}–{maximum} whole days.')
    base=Decimal('0') if extension_only else Decimal(str(rate['standard_price']))
    extra=days if extension_only else days-minimum
    daily=Decimal(str(rate['extra_day_price']))
    discount=Decimal(str(rate['discount_30'] if extra>=30 else rate['discount_14'] if extra>=14 else rate['discount_7'] if extra>=7 else 0))
    subtotal=daily*extra;saving=subtotal*discount/100
    total=(base+subtotal-saving).quantize(Decimal('1'),rounding=ROUND_HALF_UP)
    return dict(base_price=base,minimum_days=minimum,duration_days=days,extra_days=extra,
        extra_day_price=daily,extension_subtotal=subtotal,discount_percent=discount,discount_amount=saving,total=total,currency='KES')
