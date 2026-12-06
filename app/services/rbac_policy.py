"""Default permissions. The database remains the runtime source of truth."""
ROLE_PRIORITY = ('admin', 'staff', 'hiring', 'candidate')
ROLE_LABELS = {'candidate': 'Candidate', 'hiring': 'Hiring', 'admin': 'Administrator', 'staff': 'Staff'}
ROLE_PERMISSIONS = {
    'candidate': {'candidate.workspace', 'candidate.apply', 'candidate.resume'},
    'hiring': {'hiring.workspace', 'hiring.jobs.manage', 'hiring.applications.read', 'hiring.profile.manage', 'hiring.kyc.submit'},
    'staff': {'staff.workspace', 'platform.overview.read', 'platform.analytics.read', 'platform.jobs.read', 'kyc.review', 'jobs.review'},
    'admin': {'admin.workspace', 'platform.overview.read', 'platform.analytics.read', 'platform.jobs.read',
              'platform.people.read', 'platform.applications.read', 'platform.resumes.read',
              'users.manage', 'roles.manage', 'taxonomy.manage', 'kyc.review', 'jobs.review'},
}
PERMISSIONS = sorted(set().union(*ROLE_PERMISSIONS.values()))
ROLE_HOME = {'candidate': 'candidate_bp.candidate_profile', 'hiring': 'employer_bp.employer_dashboard',
             'admin': 'admin_bp.dashboard', 'staff': 'auth_bp.staff_dashboard'}
ROLE_ENTRY_PERMISSION = {'candidate': 'candidate.workspace', 'hiring': 'hiring.workspace',
                         'admin': 'admin.workspace', 'staff': 'staff.workspace'}
DIRECTORY_PERMISSIONS = {'candidates': 'platform.people.read', 'employers': 'platform.people.read',
                         'jobs': 'platform.jobs.read', 'applications': 'platform.applications.read',
                         'interviews': 'platform.applications.read', 'resumes': 'platform.resumes.read',
                         'submitted-resumes': 'platform.resumes.read'}


def primary_role(roles, permissions):
    return next((role for role in ROLE_PRIORITY if role in roles and ROLE_ENTRY_PERMISSION[role] in permissions), None)
