"""Employment terms apply to professional, domestic, casual, and other occupations."""
from decimal import Decimal, InvalidOperation
import re

EMPLOYMENT_TYPES = {'full_time':'Full-time','part_time':'Part-time','casual':'Casual / day work',
    'temporary':'Temporary','fixed_term':'Fixed-term','permanent':'Permanent','contract':'Contract',
    'freelance':'Freelance','seasonal':'Seasonal','one_off':'One-off / task work',
    'internship':'Internship','apprenticeship':'Apprenticeship','volunteer':'Volunteer'}
WORK_MODES = {'on_site':'On-site','remote':'Remote','hybrid':'Hybrid'}
PAY_PERIODS = {'hour':'Per hour','day':'Per day','week':'Per week','month':'Per month','year':'Per year',
               'project':'Per project','task':'Per task'}
ACCOMMODATION = {'not_applicable':'Not applicable','live_in':'Live-in','live_out':'Live-out',
                 'optional':'Accommodation optional'}
TERM_FIELDS = ('employment_type','work_mode','pay_period','currency','pay_min','pay_max','accommodation','schedule')


def clean_terms(data):
    result = {}
    for field,choices,default in [('employment_type',EMPLOYMENT_TYPES,''),('work_mode',WORK_MODES,'on_site'),
                                  ('pay_period',PAY_PERIODS,''),('accommodation',ACCOMMODATION,'not_applicable')]:
        value = (data.get(field) or default).strip()
        if value and value not in choices:
            raise ValueError(f'Choose a valid {field.replace("_"," ")}.')
        result[field] = value or None
    currency = (data.get('currency') or 'KES').strip().upper()
    if not re.fullmatch('[A-Z]{3}',currency):
        raise ValueError('Use a three-letter currency code, such as KES.')
    result['currency'] = currency
    for field in ('pay_min','pay_max'):
        value = data.get(field)
        try:
            amount = None if value is None or str(value).strip()=='' else Decimal(str(value))
            if amount is not None and (not amount.is_finite() or amount < 0 or amount>Decimal('9999999999.99') or amount.as_tuple().exponent < -2):
                raise ValueError('Pay must be a nonnegative amount with at most two decimal places.')
            result[field] = amount
        except (InvalidOperation,TypeError):
            raise ValueError('Enter a valid pay amount.') from None
    if result['pay_min'] is not None and result['pay_max'] is not None and result['pay_min']>result['pay_max']:
        raise ValueError('Maximum pay must be at least the minimum pay.')
    if any(result[field] is not None for field in ('pay_min','pay_max')) and not result['pay_period']:
        raise ValueError('Choose a pay period when entering pay amounts.')
    result['schedule'] = str(data.get('schedule') or '').strip()
    if len(result['schedule'])>255:
        raise ValueError('Keep the work schedule within 255 characters.')
    return result
