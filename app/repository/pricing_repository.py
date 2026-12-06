"""Commercial catalog access, separate from payment collection and fulfillment."""
from decimal import Decimal,InvalidOperation
from app.database.database import Database


class PricingRepository:
    def catalog(self):
        conn=Database().get_connection()
        try:
            with conn.cursor() as c:
                c.execute('SELECT * FROM job_advert_rates ORDER BY standard_price,label');adverts=c.fetchall()
                c.execute('SELECT * FROM employer_subscription_plans ORDER BY monthly_price IS NULL,monthly_price');subscriptions=c.fetchall()
                c.execute('SELECT * FROM recruitment_addons ORDER BY label');addons=c.fetchall()
                return dict(advert_rates=adverts,subscription_plans=subscriptions,addons=addons)
        finally:conn.close()
    def update_advert(self,code,standard,featured,days,extra,maximum,d7,d14,d30):
        try:
            standard,featured=Decimal(standard),Decimal(featured);days=int(days)
            extra=Decimal(extra);maximum=int(maximum);discounts=[Decimal(d7),Decimal(d14),Decimal(d30)]
            if not extra.is_finite() or extra<0 or extra>99999999 or extra!=extra.to_integral_value() or not days<=maximum<=366 or any(not d.is_finite() or not 0<=d<=100 for d in discounts):raise ValueError('Check extra-day price, maximum duration, and discounts (0–100%).')
            if standard>0 and extra<5:raise ValueError('Paid categories require at least KES 5 per extra day.')
            if standard==0 and extra!=0:raise ValueError('Free Standard categories must keep free extra days.')
            if not all(v.is_finite() and v>=0 and v<=99999999 and v==v.to_integral_value() for v in (standard,featured)) or featured<standard or not 1<=days<=366:
                raise ValueError('Use nonnegative whole KES amounts, Featured at least Standard, and 1–366 days.')
        except (InvalidOperation,TypeError):raise ValueError('Enter valid prices and duration.') from None
        conn=Database().get_connection()
        try:
            with conn.cursor() as c:c.execute('UPDATE job_advert_rates SET standard_price=%s,featured_price=%s,duration_days=%s,extra_day_price=%s,maximum_days=%s,discount_7=%s,discount_14=%s,discount_30=%s WHERE code=%s',(standard,featured,days,extra,maximum,*discounts,code))
            conn.commit()
        finally:conn.close()
