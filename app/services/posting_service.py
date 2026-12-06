"""Payment-backed posting and calendar-month visibility windows."""
import calendar
import json
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from flask import current_app
from app.database.database import Database


def utcnow():return datetime.now(timezone.utc).replace(tzinfo=None)

def add_months(start,months):
    index=start.year*12+start.month-1+months
    year,month=divmod(index,12);month+=1
    return start.replace(year=year,month=month,day=min(start.day,calendar.monthrange(year,month)[1]))

def prices():
    result={}
    for months in range(1,5):
        try:
            value=Decimal(str(current_app.config.get('JOB_POST_PRICE_'+str(months),'')))
            if value.is_finite() and value>0 and value==value.to_integral_value() and value<=99999999:result[months]=value
        except InvalidOperation:pass
    return result

def activate_ready(cursor,job_id):
    # Called inside a transaction holding the job lock. Paid time starts only on publication.
    cursor.execute('''SELECT i.*,j.live_until AS previous_live_until,j.live_from AS previous_live_from FROM job_post_invoices i JOIN jobs j ON j.id=i.job_id
        JOIN employer_kyc k ON k.user_id=j.employer_id JOIN users u ON u.id=j.employer_id
        WHERE i.job_id=%s AND i.status='paid' AND i.activated_at IS NULL
        AND j.moderation_status='approved' AND k.status='approved' AND u.is_active=1 AND j.posting_status<>'closed'
        ORDER BY i.created_at LIMIT 1 FOR UPDATE''',(job_id,))
    invoice=cursor.fetchone()
    if not invoice:return False
    start=utcnow()
    extending=invoice.get('posting_kind')=='extension'
    period_start=max(start,invoice['previous_live_until']) if extending and invoice.get('previous_live_until') else start
    end=period_start+timedelta(days=invoice['duration_days']) if invoice.get('duration_days') else add_months(start,invoice['months'])
    live_from=invoice.get('previous_live_from') if extending else start
    cursor.execute("UPDATE jobs SET posting_status='live',live_from=%s,live_until=%s WHERE id=%s",(live_from or start,end,job_id))
    cursor.execute('UPDATE job_post_invoices SET activated_at=%s WHERE id=%s',(start,invoice['id']))
    return True


class PostingService:
    def connect(self):return Database().get_connection()
    def invoice(self,number,owner=None):
        conn=self.connect()
        try:
            with conn.cursor() as c:
                c.execute('''SELECT i.*,j.title,j.posting_status,j.live_from,j.live_until,j.moderation_status,
                    k.status AS kyc_status FROM job_post_invoices i JOIN jobs j ON j.id=i.job_id
                    LEFT JOIN employer_kyc k ON k.user_id=i.employer_id WHERE i.number=%s''',(number,))
                row=c.fetchone()
                if not row or owner is not None and str(row['employer_id'])!=str(owner):raise LookupError('Invoice not found.')
                row['quote']=json.loads(row['quote_snapshot']) if row.get('quote_snapshot') else None
                return row
        finally:conn.close()
    def request_post(self,job_id,owner,months):
        if months not in prices():raise ValueError('Pricing for this duration has not been configured.')
        paybill=current_app.config.get('MPESA_PAYBILL','')
        if not paybill.isdigit():raise ValueError('The payment Paybill has not been configured.')
        conn=self.connect()
        try:
            conn.begin()
            with conn.cursor() as c:
                c.execute('SELECT * FROM jobs WHERE id=%s AND employer_id=%s FOR UPDATE',(job_id,owner));job=c.fetchone()
                if not job:raise LookupError('Job not found.')
                if job['posting_status']=='live' and job['live_until'] and job['live_until']>utcnow():raise ValueError('This job is already live.')
                c.execute("SELECT * FROM job_post_invoices WHERE job_id=%s AND (status='unpaid' OR (status='paid' AND activated_at IS NULL)) ORDER BY created_at DESC LIMIT 1 FOR UPDATE",(job_id,))
                existing=c.fetchone()
                if existing:
                    if existing['months']!=months:raise ValueError('An invoice already exists for this job. Complete that request before creating another.')
                    conn.commit();return existing['number']
                number='MJ'+secrets.token_hex(5).upper()
                c.execute('INSERT INTO job_post_invoices (id,number,job_id,employer_id,months,amount,paybill) VALUES (%s,%s,%s,%s,%s,%s,%s)',(str(uuid.uuid4()),number,job_id,owner,months,prices()[months],paybill))
                c.execute('INSERT INTO posting_invoice_items (id,invoice_id,product_code,description,quantity,unit_price) SELECT %s,id,%s,%s,1,amount FROM job_post_invoices WHERE number=%s',
                    (str(uuid.uuid4()),'monthly_advert',str(months)+' calendar-month job posting',number))
                c.execute("UPDATE jobs SET posting_status='awaiting_payment',moderation_status='pending',moderation_revision=moderation_revision+1,reviewed_by=NULL,reviewed_at=NULL,review_note=NULL WHERE id=%s",(job_id,))
            conn.commit();return number
        except Exception:conn.rollback();raise
        finally:conn.close()
    def request_days(self,job_id,owner,rate_code,tier,days,extension_only=False):
        if tier!='standard':raise ValueError('Featured promotion is not enabled yet.')
        if not isinstance(days,int) or isinstance(days,bool) or not 1<=days<=366:raise ValueError('Choose 1–366 whole days.')
        conn=self.connect()
        try:
            conn.begin()
            with conn.cursor() as c:
                c.execute('SELECT * FROM jobs WHERE id=%s AND employer_id=%s FOR UPDATE',(job_id,owner));job=c.fetchone()
                if not job:raise LookupError('Job not found.')
                active=job['posting_status']=='live' and job['live_until'] and job['live_until']>utcnow()
                if active and not extension_only:raise ValueError('This job is already live. Choose Extend listing.')
                if extension_only:
                    if not active:raise ValueError('Only active listings can be extended.')
                    c.execute("SELECT rate_code FROM job_post_invoices WHERE job_id=%s AND activated_at IS NOT NULL AND rate_code IS NOT NULL ORDER BY activated_at DESC LIMIT 1",(job_id,))
                    original=c.fetchone()
                    if not original:raise ValueError('No category-priced listing found to extend.')
                    rate_code=original['rate_code']
                c.execute('SELECT * FROM job_advert_rates WHERE code=%s AND active=1 FOR UPDATE',(rate_code,));rate=c.fetchone()
                if not rate:raise ValueError('Choose an available pricing category.')
                minimum=rate['duration_days']
                if not extension_only and days<minimum:raise ValueError(f"This category requires at least {minimum} days.")
                from app.services.advert_pricing_service import quote_advert
                quote=quote_advert(rate,days,extension_only=extension_only)
                amount=quote['total'];paybill=current_app.config.get('MPESA_PAYBILL','')
                if amount>0 and not paybill.isdigit():raise ValueError('The payment Paybill has not been configured.')
                c.execute("SELECT * FROM job_post_invoices WHERE job_id=%s AND (status='unpaid' OR (status='paid' AND activated_at IS NULL)) ORDER BY created_at DESC LIMIT 1 FOR UPDATE",(job_id,));existing=c.fetchone()
                if existing:
                    if (existing.get('rate_code'),existing.get('duration_days'),existing.get('posting_kind'))!=(rate_code,days,'extension' if extension_only else 'initial'):raise ValueError('An open invoice already exists with different terms.')
                    conn.commit();return existing['number']
                ident=str(uuid.uuid4());number='MJ'+secrets.token_hex(5).upper()
                c.execute('INSERT INTO job_post_invoices (id,number,job_id,employer_id,months,amount,paybill,duration_days,rate_code,advert_tier,minimum_days_snapshot,status,paid_at) VALUES (%s,%s,%s,%s,0,%s,%s,%s,%s,%s,%s,%s,%s)',(ident,number,job_id,owner,amount,paybill,days,rate_code,tier,minimum,'paid' if amount==0 else 'unpaid',utcnow() if amount==0 else None))
                c.execute('UPDATE job_post_invoices SET quote_snapshot=%s,posting_kind=%s WHERE id=%s',
                    (json.dumps({key:str(value) for key,value in quote.items()}),'extension' if extension_only else 'initial',ident))
                c.execute('INSERT INTO posting_invoice_items (id,invoice_id,product_code,description,quantity,unit_price) VALUES (%s,%s,%s,%s,1,%s)',(str(uuid.uuid4()),ident,rate_code,rate['label']+' / '+str(days)+' days',amount))
                if extension_only:
                    if amount==0:activate_ready(c,job_id)
                else:
                    c.execute("UPDATE jobs SET posting_status=%s,moderation_status='pending',moderation_revision=moderation_revision+1,reviewed_by=NULL,reviewed_at=NULL,review_note=NULL WHERE id=%s",('awaiting_approval' if amount==0 else 'awaiting_payment',job_id))
            conn.commit();return number
        except Exception:conn.rollback();raise
        finally:conn.close()

    def settle(self,number,receipt,amount,source):
        amount=Decimal(str(amount))
        if not receipt or len(receipt)>40 or not receipt.isalnum() or not amount.is_finite() or amount<=0:raise ValueError('Invalid payment.')
        invoice=self.invoice(number)
        conn=self.connect()
        try:
            conn.begin()
            with conn.cursor() as c:
                c.execute('SELECT id FROM jobs WHERE id=%s FOR UPDATE',(invoice['job_id'],))
                c.execute('SELECT * FROM job_post_invoices WHERE id=%s FOR UPDATE',(invoice['id'],));invoice=c.fetchone()
                c.execute('SELECT invoice_id,amount FROM posting_payments WHERE receipt=%s',(receipt,));previous=c.fetchone()
                if previous:
                    if previous['invoice_id']!=invoice['id'] or previous['amount']!=amount:raise ValueError('Receipt already used or conflicting amount.')
                    conn.commit();return
                if amount!=invoice['amount']:raise ValueError('The payment amount does not match this invoice.')
                if invoice['status']!='unpaid':raise ValueError('Invoice is already paid. Additional payment needs reconciliation.')
                c.execute('INSERT INTO posting_payments (receipt,invoice_id,amount,source) VALUES (%s,%s,%s,%s)',(receipt,invoice['id'],amount,source))
                c.execute("UPDATE job_post_invoices SET status='paid',paid_at=%s WHERE id=%s",(utcnow(),invoice['id']))
                if invoice.get('posting_kind')!='extension':
                    c.execute("UPDATE jobs SET posting_status='awaiting_approval' WHERE id=%s",(invoice['job_id'],))
                activate_ready(c,invoice['job_id'])
            conn.commit()
        except Exception:conn.rollback();raise
        finally:conn.close()
    def attempt(self,invoice,phone):
        conn=self.connect()
        try:
            conn.begin()
            with conn.cursor() as c:
                c.execute('SELECT status FROM job_post_invoices WHERE id=%s FOR UPDATE',(invoice['id'],))
                if c.fetchone()['status']!='unpaid':raise ValueError('Invoice is already paid.')
                c.execute("SELECT id FROM posting_payment_attempts WHERE invoice_id=%s AND status IN ('initiating','pending') AND created_at>UTC_TIMESTAMP()-INTERVAL 2 MINUTE",(invoice['id'],))
                if c.fetchone():raise ValueError('A payment prompt is already pending. Check your phone or retry after two minutes.')
                ident=str(uuid.uuid4());c.execute('INSERT INTO posting_payment_attempts (id,invoice_id,phone) VALUES (%s,%s,%s)',(ident,invoice['id'],phone))
            conn.commit();return ident
        except Exception:conn.rollback();raise
        finally:conn.close()
    def set_attempt(self,ident,checkout=None,status='pending'):
        conn=self.connect()
        try:
            with conn.cursor() as c:c.execute('UPDATE posting_payment_attempts SET checkout_id=%s,status=%s WHERE id=%s',(checkout,status,ident))
            conn.commit()
        finally:conn.close()
    def checkout(self,checkout):
        conn=self.connect()
        try:
            with conn.cursor() as c:
                c.execute('''SELECT a.*,i.number,i.amount,i.paybill FROM posting_payment_attempts a
                    JOIN job_post_invoices i ON i.id=a.invoice_id WHERE a.checkout_id=%s''',(checkout,));return c.fetchone()
        finally:conn.close()
