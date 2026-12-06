"""Employer drafts, posting requests, and payment reconciliation callbacks."""
import hmac
from decimal import Decimal,InvalidOperation
from flask import Blueprint,abort,current_app,flash,jsonify,redirect,render_template,request,url_for
from app.blueprints.auth_bp import check_csrf
from app.services.rbac_service import identity
from app.services.job_service import get_job_by_id
from app.services.posting_service import PostingService,prices,utcnow
from app.services.mpesa_service import Mpesa,phone_number

posting_bp=Blueprint('posting_bp',__name__)
service=PostingService()


def owned_job(job_id):
    job=get_job_by_id(job_id)
    if isinstance(job,tuple) or str(job['employer_id'])!=str(identity()['id']):abort(404)
    return job


@posting_bp.route('/employers/jobs/<job_id>/extend',methods=['GET','POST'],endpoint='extend_post')
@posting_bp.route('/employers/jobs/<job_id>/post',methods=['GET','POST'])
def request_post(job_id):
    job=owned_job(job_id)
    extending=request.endpoint=='posting_bp.extend_post'
    extension_category=None
    if request.method=='GET':
        conn=service.connect()
        try:
            with conn.cursor() as c:
                c.execute('SELECT number FROM job_post_invoices WHERE job_id=%s ORDER BY created_at DESC LIMIT 1',(job_id,))
                existing=c.fetchone()
                if existing:
                    previous=service.invoice(existing['number'],identity()['id'])
                    if previous['status']=='unpaid' or not previous['activated_at'] or (not extending and job.get('live_until') and job['live_until']>utcnow()):
                        return redirect(url_for('posting_bp.invoice',number=existing['number']))
                    extension_category=previous.get('rate_code')
        finally:conn.close()
    if request.method=='POST':
        check_csrf()
        try:
            days=int(request.form.get('days','0'))
            number=service.request_days(job_id,identity()['id'],request.form.get('category',''),'standard',days,extension_only=extending)
            return redirect(url_for('posting_bp.invoice',number=number))
        except (ValueError,LookupError) as error:
            flash(str(error),'warning')
            return redirect(request.path)
    from app.repository.pricing_repository import PricingRepository
    return render_template('employer/post_request.html',job=job,advert_rates=PricingRepository().catalog()['advert_rates'],extending=extending,extension_category=extension_category)


@posting_bp.get('/employers/invoices/<number>')
def invoice(number):
    try:row=service.invoice(number,identity()['id'])
    except LookupError:abort(404)
    return render_template('employer/post_invoice.html',invoice=row)


@posting_bp.post('/employers/invoices/<number>/stk')
def stk(number):
    check_csrf()
    try:
        row=service.invoice(number,identity()['id'])
        phone=phone_number(request.form.get('phone',''))
        gateway=Mpesa();gateway.credentials()
        attempt=service.attempt(row,phone)
        try:
            data=gateway.push(row,phone)
            if str(data.get('ResponseCode'))!='0' or not data.get('CheckoutRequestID'):raise ValueError('The payment prompt was not accepted. Try again.')
            service.set_attempt(attempt,data['CheckoutRequestID'])
        except Exception:
            service.set_attempt(attempt,status='unknown')
            raise
        flash('Payment prompt sent. Enter your M-Pesa PIN on your phone, then confirm payment here.','success')
    except LookupError:abort(404)
    except ValueError as error:flash(str(error),'warning')
    except Exception:
        current_app.logger.warning('M-Pesa prompt unavailable')
        flash('The payment request could not be completed. Check your phone before retrying or use the manual Paybill instructions.','warning')
    return redirect(url_for('posting_bp.invoice',number=number))


@posting_bp.post('/employers/invoices/<number>/confirm')
def confirm(number):
    check_csrf()
    try:row=service.invoice(number,identity()['id'])
    except LookupError:abort(404)
    flash('Payment verified. Your posting status is updated.' if row['status']=='paid' else 'Payment has not been verified yet. Use this invoice number as the Paybill account. Refresh after the payment notification arrives.','success' if row['status']=='paid' else 'warning')
    return redirect(url_for('posting_bp.invoice',number=number))


def callback_authorized(token):
    expected=current_app.config.get('MPESA_CALLBACK_TOKEN','')
    if len(expected)<32 or not hmac.compare_digest(expected,token):abort(404)
    if request.content_length and request.content_length>32768:abort(413)


@posting_bp.post('/payments/callback/<token>/stk')
def stk_callback(token):
    callback_authorized(token)
    try:
        body=request.get_json()['Body']['stkCallback'];checkout=body['CheckoutRequestID']
        attempt=service.checkout(checkout)
        if not attempt:raise ValueError('Unknown checkout.')
        if int(body['ResultCode'])!=0:return jsonify(ResultCode=0,ResultDesc='Received')
        items={i['Name']:i.get('Value') for i in body['CallbackMetadata']['Item']}
        if phone_number(str(items['PhoneNumber']))!=attempt['phone']:raise ValueError('Phone mismatch.')
        if Decimal(str(items['Amount']))!=attempt['amount']:raise ValueError('Amount mismatch.')
        # Query the bound checkout server-to-server before settling a success callback.
        verified=Mpesa().query(checkout)
        if str(verified.get('ResultCode'))!='0':raise ValueError('Payment has not been verified.')
        service.settle(attempt['number'],str(items['MpesaReceiptNumber']),items['Amount'],'stk')
        service.set_attempt(attempt['id'],checkout,'paid')
        return jsonify(ResultCode=0,ResultDesc='Received')
    except (ValueError,KeyError,TypeError,InvalidOperation):return jsonify(error='Invalid or unverified payment notification'),400
    except Exception:return jsonify(error='Payment verification temporarily unavailable'),503


@posting_bp.post('/payments/callback/<token>/c2b')
def c2b_callback(token):
    callback_authorized(token)
    try:
        data=request.get_json();row=service.invoice(str(data['BillRefNumber']).strip().upper())
        if str(data['BusinessShortCode'])!=row['paybill']:raise ValueError('Paybill mismatch.')
        service.settle(row['number'],str(data['TransID']),data['TransAmount'],'c2b')
        return jsonify(ResultCode=0,ResultDesc='Received')
    except (ValueError,LookupError,KeyError,TypeError,InvalidOperation):return jsonify(error='Payment needs reconciliation'),400
    except Exception:return jsonify(error='Payment recording temporarily unavailable'),503


@posting_bp.route('/admin/pricing',methods=['GET','POST'])
def manage_pricing():
    from app.repository.pricing_repository import PricingRepository
    repository=PricingRepository()
    if request.method=='POST':
        check_csrf()
        try:
            repository.update_advert(request.form.get('code',''),request.form.get('standard',''),request.form.get('featured',''),request.form.get('days',''),request.form.get('extra',''),request.form.get('maximum',''),request.form.get('discount7',''),request.form.get('discount14',''),request.form.get('discount30',''))
            flash('Advert pricing updated. Existing invoices retain their original quoted amount.','success')
        except ValueError as error:flash(str(error),'warning')
        return redirect(url_for('posting_bp.manage_pricing'))
    return render_template('admin/pricing.html',**repository.catalog())


@posting_bp.get('/employers/posting-quote')
def posting_quote():
    from app.repository.pricing_repository import PricingRepository
    from app.services.advert_pricing_service import quote_advert
    rates=PricingRepository().catalog()['advert_rates']
    rate=next((r for r in rates if r['code']==request.args.get('category') and r['active']),None)
    if not rate:abort(400)
    try:quote=quote_advert(rate,int(request.args.get('days','0')),extension_only=request.args.get('extension')=='1')
    except ValueError as error:return jsonify(error=str(error)),400
    return jsonify({k:str(v) for k,v in quote.items()})


@posting_bp.post('/employers/jobs/<job_id>/close')
def close_post(job_id):
    check_csrf();owned_job(job_id)
    conn=service.connect()
    try:
        conn.begin()
        with conn.cursor() as c:
            c.execute('SELECT id FROM jobs WHERE id=%s AND employer_id=%s FOR UPDATE',(job_id,identity()['id']))
            c.execute("UPDATE jobs SET posting_status='closed' WHERE id=%s",(job_id,))
            c.execute("UPDATE job_post_invoices SET status='cancelled' WHERE job_id=%s AND status='unpaid'",(job_id,))
        conn.commit()
    except Exception:conn.rollback();raise
    finally:conn.close()
    flash('Listing closed. Received applications are retained.','success')
    return redirect(url_for('employer_bp.employer_jobs'))
