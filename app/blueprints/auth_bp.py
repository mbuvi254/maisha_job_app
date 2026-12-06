"""One email-only sign-in flow. Roles and permissions come from the database."""
import hashlib
import hmac
import re
import secrets
from urllib.parse import urlsplit
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for, g
from app.repository.auth_repository import AuthRepository
from app.repository.user_repository import UserRepository
from app.services.employer_service import get_all_employers
from app.services.verification_service import generate_otp, send_verification_email
from app.services.rbac_policy import ROLE_HOME, ROLE_LABELS, ROLE_PERMISSIONS, PERMISSIONS, primary_role
from app.services.rbac_service import can, identity, sync_session, role_available_from_user, endpoint_permission

admin_bp = Blueprint('admin_bp', __name__, url_prefix='/admin')
auth_bp = Blueprint('auth_bp', __name__)
repo = AuthRepository()
users = UserRepository()
ENDPOINTS = {role: ('auth_bp.login_page','auth_bp.verify_page','auth_bp.resend_page',home) for role,home in ROLE_HOME.items()}


def csrf_token():
    if 'auth_csrf' not in session:
        session['auth_csrf'] = secrets.token_urlsafe(32)
    return session['auth_csrf']


def check_csrf():
    supplied = request.form.get('csrf_token', '') or request.headers.get('X-CSRF-Token', '')
    if not session.get('auth_csrf') or not hmac.compare_digest(session.get('auth_csrf',''), supplied):
        abort(400, description='Your form expired. Reload the page and try again.')


def safe_next(value):
    if not value or '\\' in value or any(ord(c) < 32 for c in value):
        return None
    parsed = urlsplit(value)
    return value if value.startswith('/') and not value.startswith('//') and not parsed.netloc and not parsed.scheme else None


def digest(challenge_id, role, email, code):
    return hmac.new(current_app.secret_key.encode(), f'{challenge_id}:{role}:{email}:{code}'.encode(), hashlib.sha256).hexdigest()


def page(role=None, verifying=False, **kwargs):
    return render_template('auth/login.html', verifying=verifying, pending=session.get('auth_challenge',{}),
                           csrf_token=csrf_token(), **kwargs)


def send_code(email, account_id):
    challenge_id = secrets.token_hex(32)
    code = generate_otp()
    if not repo.issue(challenge_id, 'login', email, digest(challenge_id,'login',email,code)):
        return 'Please wait 60 seconds before requesting another code.'
    if not send_verification_email(email,code):
        repo.discard(challenge_id)
        return 'We could not send your code. Please try again shortly.'
    session['auth_challenge'] = {'id':challenge_id,'email':email,'account_id':account_id}
    return None


def begin_registration(role, email, account_id):
    # Registration adds only the selected public profile; OTP grants the session.
    for name in ('user_id','candidate_id','employer_id','admin_id','staff_id','auth_challenge'):
        session.pop(name,None)
    target = safe_next(session.pop('candidate_next_url', None))
    if target:
        session['auth_next_url'] = target
    try:
        error = send_code(email,account_id)
    except Exception:
        current_app.logger.exception('Registration sign-in unavailable')
        error = 'Sign-in is temporarily unavailable. Please try again shortly.'
    if error:
        return page(error=error),503
    flash('Your account is ready. Check your email for a sign-in code.','success')
    return redirect(url_for('auth_bp.verify_page'))


def _usable(user):
    return user and user.get('is_active',True) and primary_role(user['roles'],user['permissions'])


def login(role=None):
    if request.method == 'GET':
        for key in ('pending_verification','candidate_pending_verification'):
            session.pop(key,None)
        target = safe_next(request.args.get('next'))
        if target:
            session['auth_next_url'] = target
        if request.args.get('restart'):
            session.pop('auth_challenge',None)
        if identity() and _usable(identity()):
            return redirect(url_for(ROLE_HOME[primary_role(identity()['roles'],identity()['permissions'])]))
        if session.get('auth_challenge'):
            return redirect(url_for('auth_bp.verify_page'))
        return page()
    check_csrf()
    email = request.form.get('email','').strip().lower()
    if len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
        return page(error='Enter a valid email address.'),400
    try:
        user = users.find_by_email(email)
        if not _usable(user):
            return page(error='No active account is available for this email. Check your address or create an account.'),400
        error = send_code(email,user['id'])
        if error:
            return page(error=error),429 if '60 seconds' in error else 503
    except Exception:
        current_app.logger.exception('Email sign-in unavailable')
        return page(error='Sign-in is temporarily unavailable. Please try again shortly.'),503
    return redirect(url_for('auth_bp.verify_page'))


def authorized_next(value, user):
    target = safe_next(value)
    if not target:
        return None
    try:
        endpoint,args = current_app.url_map.bind('localhost').match(urlsplit(target).path,method='GET')
        permission = endpoint_permission(endpoint,args)
        return target if not permission or permission in user['permissions'] else None
    except Exception:
        return None


def verify(role=None):
    pending = session.get('auth_challenge')
    if not pending:
        return redirect(url_for('auth_bp.login_page'))
    if request.method == 'GET':
        return page(verifying=True)
    check_csrf()
    code = request.form.get('otp','').strip()
    try:
        if not repo.consume(pending['id'],'login',pending['email'],digest(pending['id'],'login',pending['email'],code)):
            return page(verifying=True,error='Invalid or expired code. Codes expire after 10 minutes or 5 attempts. Request a new code to try again.'),400
        user = users.find_by_email(pending['email'])
        if not _usable(user) or str(user['id']) != str(pending['account_id']):
            session.pop('auth_challenge',None)
            return page(error='This account is no longer available.'),403
        users.mark_verified(user['id'])
    except Exception:
        current_app.logger.exception('Email verification unavailable')
        return page(verifying=True,error='Verification is temporarily unavailable. Please request a new code and try again.'),503
    role = primary_role(user['roles'],user['permissions'])
    target = authorized_next(session.get('auth_next_url'),user) or url_for(ROLE_HOME[role])
    cv_transfer_failed = False
    if 'candidate' in user['roles'] and session.get('guest_resume_token'):
        from app.services.site_activity_service import claim_guest
        try:
            claim_guest(session['guest_resume_token'],user['id'])
        except Exception:
            current_app.logger.exception('Guest resume transfer failed')
            cv_transfer_failed = True
    session.clear()
    session.permanent = True
    session['user_id'] = user['id']
    session['active_role'] = role
    g.identity = user
    sync_session(user)
    if cv_transfer_failed:
        flash('Signed in. Please upload your CV again to save it to your profile.','warning')
    return redirect(target)


def resend(role=None):
    check_csrf()
    pending = session.get('auth_challenge')
    if not pending:
        return redirect(url_for('auth_bp.login_page'))
    try:
        user = users.find_by_email(pending['email'])
        if not _usable(user) or str(user['id']) != str(pending['account_id']):
            session.pop('auth_challenge',None)
            return page(error='This account is no longer available.'),403
        error = send_code(pending['email'],pending['account_id'])
    except Exception:
        current_app.logger.exception('Sign-in code resend unavailable')
        error = 'We could not send a code. Please try again shortly.'
    return page(verifying=True,error=error,success=None if error else 'A new code is on its way. Use the most recent email.'), (429 if error and '60 seconds' in error else 503 if error else 200)


@auth_bp.route('/login',methods=['GET','POST'])
def login_page():
    return login()


@auth_bp.route('/verify',methods=['GET','POST'])
def verify_page():
    return verify()


@auth_bp.route('/resend-otp',methods=['GET','POST'])
def resend_page():
    if request.method != 'POST':
        abort(405)
    return resend()


@auth_bp.route('/logout',methods=['GET','POST'])
def logout_page():
    if request.method == 'POST':
        check_csrf()
    session.clear()
    return redirect(url_for('auth_bp.login_page'))


@auth_bp.get('/workspace/<role>')
def switch_workspace(role):
    user = identity()
    if not user:
        return redirect(url_for('auth_bp.login_page'))
    if not role_available_from_user(user,role):
        abort(403)
    session['active_role'] = role
    return redirect(url_for(ROLE_HOME[role]))


@admin_bp.route('/login',methods=['GET','POST'])
def login_admin():
    return login()


@admin_bp.route('/verify',methods=['GET','POST'])
def verify_admin():
    return verify()


@admin_bp.post('/resend-otp')
def resend_admin_otp():
    return resend()


@admin_bp.get('/')
@admin_bp.get('/dashboard')
def dashboard():
    from app.services.job_service import get_all_jobs
    try:
        from app.services.admin_service import get_platform_activity
        from datetime import datetime
        employers = get_all_employers()
        jobs = get_all_jobs(hide_expired=False)
        from app.blueprints.jobs_bp import _job_is_public
        active_jobs = sum(1 for job in jobs if _job_is_public(job) and (not job.get('deadline') or job['deadline']>datetime.now()))
        return render_template('admin/dashboard.html', employers=employers, jobs=jobs,
                               active_jobs=active_jobs, activity=get_platform_activity())
    except Exception:
        current_app.logger.exception('Admin dashboard unavailable')
        return render_template('admin/dashboard.html', employers=[], jobs=[], active_jobs=0, activity={'totals': {}, 'statuses': [], 'recent': []}, error='The database is temporarily unavailable.'), 503


@admin_bp.post('/logout')
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for('admin_bp.login_admin'))


@admin_bp.app_context_processor
def auth_context():
    return {'auth_csrf_token': csrf_token}


@admin_bp.after_app_request
def prevent_auth_caching(response):
    if request.path.startswith(('/admin','/staff','/employers','/candidates','/login','/verify','/resend-otp','/workspace')) or session.get('user_id'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@admin_bp.get('/data/<kind>')
def data_directory(kind):
    from app.services.admin_service import DIRECTORIES, get_directory
    if kind not in DIRECTORIES:
        abort(404)
    page_number = max(1, request.args.get('page', 1, type=int))
    return render_template('admin/directory.html', directory=get_directory(kind, page_number, request.args.get('q', '')[:200]))


@admin_bp.get('/analytics')
def analytics():
    from app.services.admin_service import get_growth
    from app.services.site_activity_service import activity_summary
    try:
        return dict(growth=get_growth(), website=activity_summary())
    except Exception:
        current_app.logger.exception('Analytics unavailable')
        return {'error': 'Analytics are temporarily unavailable.'}, 503


@admin_bp.get('/resumes/<candidate_id>')
def admin_resume(candidate_id):
    from app.services.candidate_service import get_candidate_by_id
    from app.services.candidate_resume_service import cv_directory, find_profile_cv
    from flask import send_from_directory
    candidate = get_candidate_by_id(candidate_id)
    if not candidate or not candidate.get('cv_filename'):
        abort(404)
    path = find_profile_cv(candidate['cv_filename'], cv_directory())
    if not path:
        abort(404, description='The CV file is unavailable. Ask the candidate to upload it again or restore it from backup.')
    response = send_from_directory(path.parent, path.name, as_attachment=True,
                                   download_name=candidate.get('cv_name') or 'resume.pdf')
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@auth_bp.get('/staff/dashboard')
def staff_dashboard():
    from app.repository.review_repository import ReviewRepository
    queues=ReviewRepository().queues()
    if not can('kyc.review'): queues['kyc']=[]
    if not can('jobs.review'): queues['jobs']=[]
    queues['events']=[event for event in queues['events'] if can('kyc.review' if event['target_kind']=='kyc' else 'jobs.review')]
    return render_template('staff/dashboard.html',**queues)


@auth_bp.get('/admin/users')
def manage_users():
    return render_template('admin/users.html',accounts=users.list_users(request.args.get('q','')[:200]),
                           matrix=users.permission_matrix(),roles=ROLE_LABELS,permissions=PERMISSIONS)


@auth_bp.post('/admin/users/<user_id>/roles')
def update_user_roles(user_id):
    check_csrf()
    try:
        users.set_roles(user_id,request.form.getlist('roles'))
    except ValueError as error:
        flash(str(error),'warning')
    else:
        flash('Account roles updated. Changes take effect on the next request.','success')
    return redirect(url_for('auth_bp.manage_users'))


@auth_bp.post('/admin/roles/<role>/permissions')
def update_role_permissions(role):
    check_csrf()
    try:
        users.set_permissions(role,request.form.getlist('permissions'))
    except ValueError as error:
        flash(str(error),'warning')
    else:
        flash('Role permissions updated.','success')
    return redirect(url_for('auth_bp.manage_users')+'#permissions')
