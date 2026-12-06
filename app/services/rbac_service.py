"""Request-scoped authorization. Never trust a role supplied by the browser."""
from flask import g, session, request, redirect, url_for, abort, current_app, has_request_context
from app.repository.user_repository import UserRepository
from app.services.rbac_policy import ROLE_HOME, ROLE_ENTRY_PERMISSION, primary_role, DIRECTORY_PERMISSIONS

repo = UserRepository()
PUBLIC_AUTH_ENDPOINTS = {'login_candidate','verify_candidate','resend_candidate_otp','register_candidate',
                         'login_employer','verify_employer','resend_employer_otp','register_employer',
                         'candidate_logout','employer_logout'}
EMPLOYER_API_ENDPOINTS = {'fetch_employers','fetch_employer','fetch_employer_by_email','add_employer','edit_employer','remove_employer'}


def identity():
    if not has_request_context():
        return None
    if not hasattr(g, 'identity'):
        g.identity = None
        if session.get('user_id'):
            g.identity = repo.find_by_id(session['user_id'])
        if g.identity and not g.identity.get('is_active', True):
            g.identity = None
    return g.identity


def can(permission):
    user = identity()
    return bool(user and permission in user['permissions'])


def role_available(role):
    user = identity()
    return bool(user and role in user['roles'] and ROLE_ENTRY_PERMISSION.get(role) in user['permissions'])


def sync_session(user):
    for legacy, role in [('candidate','candidate'),('employer','hiring'),('admin','admin'),('staff','staff')]:
        for field in ('id','email'):
            session.pop(f'{legacy}_{field}', None)
        if role in user['roles'] and ROLE_ENTRY_PERMISSION[role] in user['permissions']:
            session[f'{legacy}_id'] = user['id']
            session[f'{legacy}_email'] = user['email']
    if not role_available_from_user(user, session.get('active_role')):
        session['active_role'] = primary_role(user['roles'], user['permissions'])


def role_available_from_user(user, role):
    return role in user['roles'] and ROLE_ENTRY_PERMISSION.get(role) in user['permissions']


def require(permission):
    if not identity():
        if request.endpoint in {'candidate_bp.download_cv','candidate_bp.match_preview'}:
            abort(401)
        if request.endpoint in {'admin_bp.data_directory','admin_bp.analytics','admin_bp.admin_resume'}:
            abort(403)
        if request.method == 'GET' and not request.is_json:
            return redirect(url_for('auth_bp.login_page', next=request.full_path.rstrip('?')))
        abort(401)
    if not can(permission):
        abort(403)
    return None


def endpoint_permission(endpoint, view_args=None):
    if not endpoint:
        return None
    blueprint, _, name = endpoint.partition('.')
    view_args = view_args or {}
    if blueprint == 'candidate_bp':
        if name in PUBLIC_AUTH_ENDPOINTS or name == 'resume_matches':
            return None
        return 'candidate.resume' if name in {'upload_cv','download_cv','match_preview'} else 'candidate.workspace'
    if blueprint == 'employer_bp':
        if name in PUBLIC_AUTH_ENDPOINTS or name in EMPLOYER_API_ENDPOINTS:
            return None
        if 'taxonomy' in name:
            return 'taxonomy.manage'
        if name in {'view_job_applications','view_job_application_detail','view_candidate','reanalyze_application_resume'}:
            return 'hiring.applications.read'
        if name in {'add_job','edit_job'}:
            return 'hiring.jobs.manage'
        if name in {'employer_profile','edit_employer_profile'}:
            return 'hiring.profile.manage'
        return 'hiring.workspace'
    if blueprint == 'admin_bp':
        if name in {'login_admin','verify_admin','resend_admin_otp','logout'}:
            return None
        if name == 'analytics':
            return 'platform.analytics.read'
        if name == 'data_directory':
            return DIRECTORY_PERMISSIONS.get(view_args.get('kind'), 'admin.workspace')
        if name == 'admin_resume':
            return 'platform.resumes.read'
        return 'platform.overview.read'
    if blueprint == 'auth_bp':
        return {'staff_dashboard':'staff.workspace','manage_users':'users.manage',
                'update_user_roles':'users.manage','update_role_permissions':'roles.manage'}.get(name)
    if blueprint == 'posting_bp':
        return None if name in {'stk_callback','c2b_callback'} else ('users.manage' if name=='manage_pricing' else 'hiring.jobs.manage')
    if blueprint == 'review_bp':
        return 'kyc.review' if name in {'kyc_queue','kyc_document','decide_kyc'} else ('jobs.review' if name in {'job_queue','decide_job'} else 'hiring.kyc.submit')
    if blueprint == 'jobs_bp' and name in {'toggle_saved_job','job_easy_apply','job_apply'}:
        return 'candidate.apply'
    return None


def install_rbac(app):
    @app.before_request
    def authorize_workspace():
        if request.endpoint == 'static':
            return None
        # Old per-role cookies cannot authenticate against canonical user IDs.
        if not session.get('user_id'):
            for role in ('candidate','employer','admin','staff'):
                session.pop(role + '_id', None)
                session.pop(role + '_email', None)
        else:
            try:
                user = identity()
            except Exception:
                current_app.logger.exception('Identity lookup unavailable')
                abort(503, description='Sign-in is temporarily unavailable. Please try again shortly.')
            if not user:
                session.clear()
            else:
                sync_session(user)
        permission = endpoint_permission(request.endpoint, request.view_args)
        if permission:
            response = require(permission)
            if response is not None:
                return response
        if request.blueprint == 'employer_bp' and request.method == 'POST' and request.endpoint.rsplit('.',1)[-1] not in PUBLIC_AUTH_ENDPOINTS:
            from app.blueprints.auth_bp import check_csrf
            check_csrf()

        if request.endpoint == 'candidate_bp.resume_matches' and identity() and not can('candidate.resume'):
            abort(403)
        if request.endpoint and request.endpoint.startswith('jobs_bp.') and request.method == 'POST' and identity():
            if request.endpoint.rsplit('.',1)[-1] in {'job_apply','job_interview_start','job_interview_question','job_interview_answer','job_interview_finish'} and not can('candidate.apply'):
                abort(403)

    @app.context_processor
    def rbac_context():
        return {'current_identity': identity(), 'can': can, 'role_available': role_available,
                'role_homes': ROLE_HOME}
