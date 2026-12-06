import unittest
from datetime import datetime
from app.database.user_migration import build_plan, MigrationError
from app.services.job_terms_service import clean_terms


class IdentityPlanTests(unittest.TestCase):
    def test_same_email_merges_roles_and_preserves_cv(self):
        candidate=dict(id='old-candidate',email='  Person@Example.invalid ',first_name='Amina',cv_filename='cv.pdf',cv_text='Python',created_at=datetime(2020,1,1))
        hiring=dict(id='old-hiring',email='person@example.invalid',firstName='Amina',verified=True,created_at=datetime(2021,1,1))
        plan=build_plan([candidate],[hiring],['person@example.invalid'])
        self.assertEqual(len(plan['users']),1)
        user=plan['users'][0]
        self.assertEqual(user['roles'],['admin','candidate','hiring'])
        self.assertEqual(user['cv_filename'],'cv.pdf');self.assertEqual(user['cv_text'],'Python')
        self.assertEqual(user['created_at'],datetime(2020,1,1));self.assertTrue(user['verified'])
        self.assertEqual(len({mapping['user_id'] for mapping in plan['mappings']}),1)
        self.assertEqual(user['id'],build_plan([candidate],[hiring])['users'][0]['id'])
    def test_multiple_distinct_cvs_require_manual_conflict_resolution(self):
        with self.assertRaises(MigrationError):
            build_plan([dict(id='1',email='a@example.invalid',cv_filename='1.pdf'),dict(id='2',email='a@example.invalid',cv_filename='2.pdf')],[])
    def test_invalid_legacy_emails_do_not_silently_merge(self):
        for email in ['',None,'invalid']:
            with self.assertRaises(MigrationError):build_plan([dict(id='1',email=email)],[])
    def test_staff_and_admin_can_be_bootstrapped_without_public_registration(self):
        plan=build_plan([],[],['admin@example.invalid'],['staff@example.invalid'])
        self.assertEqual(len(plan['users']),2)
        self.assertEqual({tuple(u['roles']) for u in plan['users']},{('admin',),('staff',)})


class EmploymentTermsTests(unittest.TestCase):
    def test_casual_daily_and_domestic_live_in_terms(self):
        terms=clean_terms(dict(employment_type='casual',pay_min='1200.00',pay_max='2000',pay_period='day',accommodation='live_out',schedule='Weekends'))
        self.assertEqual(str(terms['pay_min']),'1200.00');self.assertEqual(terms['currency'],'KES')
        self.assertEqual(clean_terms(dict(employment_type='full_time',accommodation='live_in'))['accommodation'],'live_in')
    def test_bad_terms_and_invalid_pay_rejected(self):
        for data in [dict(employment_type='unknown'),dict(pay_min='nan',pay_period='day'),dict(pay_min='-1',pay_period='day'),
                     dict(pay_min='1.001',pay_period='day'),dict(pay_min='200',pay_max='100',pay_period='day'),
                     dict(pay_min='100'),dict(currency='KES<script>'),dict(schedule='x'*256)]:
            with self.subTest(data=data),self.assertRaises(ValueError):clean_terms(data)
