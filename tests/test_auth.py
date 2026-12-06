import time
import unittest
from unittest.mock import patch
from app import app
from app.blueprints import auth_bp as auth
from app.services.rbac_policy import ROLE_PERMISSIONS


class MemoryChallenges:
    def __init__(self): self.rows={}
    def issue(self,ident,role,email,code_hash):
        now=time.time()
        if any(r['role']==role and r['email']==email and now-r['issued_at']<60 for r in self.rows.values()): return False
        for row in self.rows.values():
            if (row['role'],row['email'])==(role,email): row['consumed']=True
        self.rows[ident]=dict(role=role,email=email,code_hash=code_hash,issued_at=now,attempts=0,consumed=False)
        return True
    def discard(self,ident): self.rows.pop(ident,None)
    def consume(self,ident,role,email,code_hash):
        row=self.rows.get(ident)
        if not row or (row['role'],row['email'])!=(role,email) or row['consumed'] or row['attempts']>=5 or time.time()-row['issued_at']>=600:return False
        row['attempts']+=1
        valid=row['code_hash']==code_hash
        row['consumed']=valid or row['attempts']>=5
        return valid


class AuthTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True,SECRET_KEY='test-secret')
        self.client=app.test_client();self.store=MemoryChallenges()
        self.people={}
        for role in ROLE_PERMISSIONS:
            email=role+'@example.invalid'
            self.people[email]=dict(id=role+'-1',email=email,is_active=True,first_name=role.title(),last_name='',roles=[role],permissions=list(ROLE_PERMISSIONS[role]))
        self.patches=[patch.object(auth,'repo',self.store),patch.object(auth,'generate_otp',return_value='123456'),
            patch.object(auth,'send_verification_email',return_value=True),
            patch.object(auth.users,'find_by_email',side_effect=lambda email:self.people.get(email)),
            patch.object(auth.users,'mark_verified'),
            patch('app.services.rbac_service.repo.find_by_id',side_effect=lambda ident:next((u for u in self.people.values() if u['id']==ident),None))]
        self.mocks=[p.start() for p in self.patches]
        self.addCleanup(lambda:[p.stop() for p in reversed(self.patches)])
    def token(self):
        with self.client.session_transaction() as s:return s['auth_csrf']
    def start(self,role='candidate',email=None,next_url='',extra=None):
        self.client.get('/login'+next_url)
        return self.client.post('/login',data=dict(csrf_token=self.token(),email=email or role+'@example.invalid',**(extra or {})))
    def verify(self,code='123456',path='/verify'):
        return self.client.post(path,data={'csrf_token':self.token(),'otp':code})
    def test_all_four_roles_use_one_email_only_login(self):
        homes={'candidate':'/candidates/profile','hiring':'/employers/dashboard','admin':'/admin/dashboard','staff':'/staff/dashboard'}
        for role,home in homes.items():
            with self.subTest(role=role):
                self.client=app.test_client();self.assertEqual(self.start(role).status_code,302)
                with self.client.session_transaction() as s:
                    self.assertNotIn('user_id',s);self.assertNotIn('123456',str(dict(s)))
                self.assertEqual(self.verify().location,home)
                with self.client.session_transaction() as s:
                    self.assertEqual(s['user_id'],role+'-1');self.assertEqual(s['active_role'],role);self.assertNotIn('auth_challenge',s)
    def test_login_has_no_role_selector_and_legacy_entries_share_it(self):
        for path in ['/login','/candidates/login','/employers/login','/admin/login']:
            result=self.client.get(path)
            self.assertEqual(result.status_code,200);self.assertIn(b'action="/login"',result.data)
            self.assertNotIn(b'class="role-tabs"',result.data);self.assertNotIn(b'name="role"',result.data)
    def test_caller_cannot_choose_or_escalate_a_role(self):
        self.start(extra={'role':'admin','roles':'admin','permission':'users.manage'})
        self.verify()
        with self.client.session_transaction() as s:
            self.assertEqual(s['active_role'],'candidate');self.assertNotIn('admin_id',s)
        self.assertEqual(self.client.get('/admin/users').status_code,403)
    def test_unknown_disabled_and_roleless_accounts_receive_no_code(self):
        self.people['disabled@example.invalid']=dict(self.people['candidate@example.invalid'],is_active=False)
        self.people['empty@example.invalid']=dict(self.people['candidate@example.invalid'],roles=[])
        for email in ['unknown@example.invalid','disabled@example.invalid','empty@example.invalid']:
            self.assertEqual(self.start(email=email).status_code,400)
        self.mocks[2].assert_not_called()
    def test_csrf_required(self):
        self.assertEqual(self.client.post('/login',data={'email':'candidate@example.invalid'}).status_code,400)
    def test_wrong_expired_and_malformed_codes_count_toward_limit(self):
        self.start();self.assertEqual(self.verify('nonsense').status_code,400)
        next(iter(self.store.rows.values()))['issued_at']-=601
        self.assertEqual(self.verify().status_code,400)
    def test_five_attempt_limit(self):
        self.start()
        for _ in range(5):self.assertEqual(self.verify('000000').status_code,400)
        self.assertEqual(self.verify().status_code,400)
    def test_otp_is_single_use(self):
        self.start();self.verify()
        self.assertEqual(self.client.post('/verify',data={'otp':'123456'}).location,'/login')
    def test_resend_throttles_and_invalidates_old_code(self):
        self.start();data={'csrf_token':self.token()}
        self.assertEqual(self.client.post('/resend-otp',data=data).status_code,429)
        old=next(iter(self.store.rows.values()));old['issued_at']-=61;self.mocks[1].return_value='654321'
        self.assertEqual(self.client.post('/resend-otp',data=data).status_code,200);self.assertTrue(old['consumed'])
        self.assertEqual(self.verify().status_code,400);self.assertEqual(self.verify('654321').status_code,302)
    def test_failed_delivery_can_retry(self):
        self.mocks[2].return_value=False;self.assertEqual(self.start().status_code,503)
        with self.client.session_transaction() as s:self.assertNotIn('auth_challenge',s)
        self.assertFalse(self.store.rows);self.mocks[2].return_value=True;self.assertEqual(self.start().status_code,302)
    def test_next_preserved_and_forbidden_target_ignored(self):
        self.start(next_url='?next=/candidates/profile');self.assertEqual(self.verify().location,'/candidates/profile')
        self.store.rows.clear();self.client=app.test_client();self.start(next_url='?next=/admin/users');self.assertEqual(self.verify().location,'/candidates/profile')
        for value in ['//evil.example','/\\evil.example','https://evil.example','/\nevil']:
            self.assertIsNone(auth.safe_next(value))
    def test_restart_allows_email_change(self):
        self.start();self.assertEqual(self.client.get('/login?restart=1').status_code,200)
        with self.client.session_transaction() as s:self.assertNotIn('auth_challenge',s)
    def test_roles_rechecked_at_verification_and_every_request(self):
        self.start('admin');self.people['admin@example.invalid']['roles']=[]
        self.assertEqual(self.verify().status_code,403)
        self.client=app.test_client();self.start();self.verify()
        self.people['candidate@example.invalid']['permissions']=[]
        self.assertEqual(self.client.get('/candidates/profile').status_code,403)
    def test_admin_allowlist_does_not_override_database_roles(self):
        app.config['ADMIN_EMAILS']=['candidate@example.invalid'];self.start();self.verify()
        self.assertEqual(self.client.get('/admin/users').status_code,403)
    def test_multi_role_default_and_authorized_workspace_switching(self):
        user=self.people['candidate@example.invalid'];user['roles']=['candidate','hiring']
        user['permissions']=list(ROLE_PERMISSIONS['candidate']|ROLE_PERMISSIONS['hiring'])
        self.start();self.assertEqual(self.verify().location,'/employers/dashboard')
        self.assertEqual(self.client.get('/workspace/candidate').location,'/candidates/profile')
        self.assertEqual(self.client.get('/workspace/admin').status_code,403)
    def test_legacy_sessions_do_not_grant_access(self):
        with self.client.session_transaction() as s:s['admin_id']='forged';s['admin_email']='admin@example.invalid'
        self.assertEqual(self.client.get('/admin/dashboard').status_code,302)
    def test_sessions_rotate_after_verification(self):
        self.start()
        with self.client.session_transaction() as s:s['employer_id']='old';s['untrusted_data']='old'
        self.verify()
        with self.client.session_transaction() as s:self.assertNotIn('untrusted_data',s);self.assertNotIn('employer_id',s)
    def test_authenticated_pages_are_not_cached(self):
        self.assertEqual(self.client.get('/login').headers['Cache-Control'],'no-store')
    def test_resend_is_post_only(self):self.assertEqual(self.client.get('/resend-otp').status_code,405)
    def test_staff_cannot_open_people_cv_or_access_management(self):
        self.start('staff');self.verify()
        for path in ['/admin/users','/admin/data/candidates','/admin/data/resumes','/admin/data/applications','/admin/resumes/somebody']:
            self.assertEqual(self.client.get(path).status_code,403)
    def test_registration_templates_and_csrf(self):
        for base in ['candidates','employers']:
            r=self.client.get('/'+base+'/register');self.assertEqual(r.status_code,200);self.assertIn(b'csrf_token',r.data)
            self.assertEqual(self.client.post('/'+base+'/register',data={}).status_code,400)
    def test_all_templates_compile(self):
        for template in app.jinja_env.list_templates():app.jinja_env.get_template(template)
