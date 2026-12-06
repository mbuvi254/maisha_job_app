"""Isolated MySQL/MariaDB migration and review integration tests.

Requires CREATE/DROP DATABASE privileges. Never writes to the configured app DB.
"""
import os
import secrets
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.database.user_migration import connect_database,prepare_migration,apply_migration
from app.repository.user_repository import UserRepository
from app.repository.review_repository import ReviewRepository
from app.repository.job_repository import JobRepository


@unittest.skipUnless(os.getenv('RBAC_TEST_MYSQL')=='1','Set RBAC_TEST_MYSQL=1 for isolated database checks')
class RbacDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db='maisha_rbac_test_'+secrets.token_hex(6)
        conn=connect_database()
        with conn.cursor() as c:c.execute(f'CREATE DATABASE `{self.db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci')
        conn.close();self.addCleanup(self.drop_database)
        self.conn=connect_database(self.db);self.addCleanup(self.conn.close)
        statements=[
            '''CREATE TABLE candidates (id CHAR(36) PRIMARY KEY,first_name TEXT,last_name TEXT,email TEXT,phone TEXT,
                cv_filename VARCHAR(255),cv_name VARCHAR(255),cv_text LONGTEXT,cv_uploaded_at DATETIME,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
            '''CREATE TABLE employers (id CHAR(36) PRIMARY KEY,firstName TEXT,lastName TEXT,email TEXT,phone TEXT,
                verified BOOLEAN DEFAULT 0,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
            '''CREATE TABLE industries (id CHAR(36) PRIMARY KEY,name VARCHAR(255) UNIQUE)''',
            '''CREATE TABLE job_categories (id CHAR(36) PRIMARY KEY,industry_id CHAR(36),name VARCHAR(255),UNIQUE KEY cat_name (industry_id,name))''',
            '''CREATE TABLE jobs (id CHAR(36) PRIMARY KEY,employer_id CHAR(36),category_id CHAR(36),title TEXT,
                description TEXT,skills TEXT,experience_level TEXT,ai_enabled BOOLEAN,is_technical BOOLEAN,resume_required BOOLEAN,
                deadline DATETIME,responsibilities TEXT,requirements TEXT,who_should_apply TEXT,salary_insight TEXT,location TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY (employer_id) REFERENCES employers(id))''',
            '''CREATE TABLE applications (id CHAR(36) PRIMARY KEY,user_id CHAR(36),job_id CHAR(36),created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''',
            '''CREATE TABLE saved_jobs (id CHAR(36) PRIMARY KEY,candidate_id CHAR(36),job_id CHAR(36),UNIQUE KEY bookmark (candidate_id,job_id),FOREIGN KEY (candidate_id) REFERENCES candidates(id))''',
            '''CREATE TABLE interviews (id CHAR(36) PRIMARY KEY,candidate_id CHAR(36))''',
            '''CREATE TABLE auth_challenges (id CHAR(64) PRIMARY KEY,consumed BOOLEAN)''',
        ]
        with self.conn.cursor() as c:
            for sql in statements:c.execute(sql)
            c.execute("INSERT INTO candidates (id,email,first_name,cv_filename,cv_text) VALUES ('old-c','person@example.invalid','Amina','cv.pdf','Python')")
            c.execute("INSERT INTO employers (id,email,firstName,verified) VALUES ('old-h','PERSON@example.invalid','Amina',1)")
            c.execute("INSERT INTO jobs (id,employer_id,title) VALUES ('job','old-h','Domestic worker')")
            c.execute("INSERT INTO applications (id,user_id,job_id) VALUES ('application','old-c','job'),('orphan-app','missing-user','job')")
            c.execute("INSERT INTO saved_jobs VALUES ('bookmark','old-c','job')")
            c.execute("INSERT INTO interviews VALUES ('interview','old-c')")
            c.execute("INSERT INTO auth_challenges VALUES ('old-otp',0)")
        self.conn.commit()
        self.factory=lambda:connect_database(self.db)
        self.repo=UserRepository();self.repo.get_connection=self.factory
        self.jobs=JobRepository();self.jobs.get_connection=self.factory
        self.review_patch=patch('app.repository.review_repository.Database',side_effect=lambda:SimpleNamespace(get_connection=self.factory))
        self.review_patch.start();self.addCleanup(self.review_patch.stop)
        plan=prepare_migration(self.conn,['admin@example.invalid'],['staff@example.invalid'])
        self.assertEqual(plan['archived_orphan_accounts'],1)
        apply_migration(self.conn,plan)
        self.owner=self.repo.find_by_email('person@example.invalid')['id']
        self.staff=self.repo.find_by_email('staff@example.invalid')['id']
    def drop_database(self):
        conn=connect_database()
        with conn.cursor() as c:c.execute(f'DROP DATABASE IF EXISTS `{self.db}`')
        conn.close()
    def test_migration_merges_accounts_remaps_every_domain_and_keeps_backups(self):
        user=self.repo.find_by_email('person@example.invalid')
        self.assertEqual(set(user['roles']),{'candidate','hiring'});self.assertEqual(user['cv_filename'],'cv.pdf')
        with self.conn.cursor() as c:
            for table,column in [('jobs','employer_id'),('applications','user_id'),('saved_jobs','candidate_id'),('interviews','candidate_id')]:
                c.execute(f'SELECT `{column}` AS owner FROM `{table}` WHERE id<>\'orphan-app\'')
                self.assertEqual(c.fetchone()['owner'],self.owner)
            c.execute('SELECT COUNT(*) AS count FROM legacy_candidates_pre_rbac');self.assertEqual(c.fetchone()['count'],1)
            c.execute("SELECT consumed FROM auth_challenges WHERE id='old-otp'");self.assertTrue(c.fetchone()['consumed'])
            c.execute("SELECT user_id FROM applications WHERE id='orphan-app'")
            archived=self.repo.find_by_id(c.fetchone()['user_id']);self.assertFalse(archived['is_active'])
            c.execute('SELECT id FROM candidates');self.assertIn(self.owner,[r['id'] for r in c.fetchall()])
        self.assertTrue(prepare_migration(self.conn).get('already_applied'))
    def test_roles_and_permissions_are_persistent_and_last_admin_protected(self):
        admin=self.repo.find_by_email('admin@example.invalid')
        with self.assertRaises(ValueError):self.repo.set_roles(admin['id'],['candidate'])
        self.repo.set_roles(self.staff,['staff','candidate'])
        self.assertIn('candidate.apply',self.repo.find_by_id(self.staff)['permissions'])
        self.repo.set_permissions('staff',['staff.workspace','jobs.review'])
        self.assertNotIn('kyc.review',self.repo.find_by_id(self.staff)['permissions'])
        from app.database.rbac_schema import ensure_identity_schema
        ensure_identity_schema(self.conn)
        self.assertNotIn('kyc.review',self.repo.find_by_id(self.staff)['permissions'])
        with self.assertRaises(ValueError):self.repo.register_profile({'email':'evil@example.invalid'},'admin')
    def submit(self):
        ReviewRepository().submit_kyc(self.owner,dict(hiring_type='household',organization_name='Household',registration_number='',document_filename='proof.pdf',document_name='proof.pdf'))
    def test_kyc_then_job_approval_gates_public_visibility_and_edits_reset_review(self):
        self.assertFalse(self.jobs.fetch_all())
        self.submit()
        with self.assertRaisesRegex(ValueError,'KYC'):ReviewRepository().decide('job','job',self.staff,'approved',1,'')
        ReviewRepository().decide('kyc',self.owner,self.staff,'approved',1,'Evidence reviewed')
        self.assertFalse(self.jobs.fetch_all())
        from app.services.posting_service import PostingService
        from app import app
        posting=PostingService();posting.connect=self.factory
        with app.app_context(),patch.dict(app.config,JOB_POST_PRICE_1='1000',MPESA_PAYBILL='123456'):
            number=posting.request_post('job',self.owner,1)
            posting.settle(number,'RECEIPT123',1000,'c2b')
        ReviewRepository().decide('job','job',self.staff,'approved',2,'Terms reviewed')
        self.assertEqual([j['id'] for j in self.jobs.fetch_all()],['job'])
        first_window=self.jobs.fetch_by_id('job')['live_until']
        posting.settle(number,'RECEIPT123',1000,'c2b')
        self.assertEqual(self.jobs.fetch_by_id('job')['live_until'],first_window)
        with self.assertRaises(ValueError):posting.settle(number,'OTHERRECEIPT',999,'c2b')
        data=self.jobs.fetch_by_id('job');data.update(employment_type='casual',work_mode='on_site',currency='KES',accommodation='live_out')
        self.jobs.update('job',data)
        self.assertFalse(self.jobs.fetch_all())
        self.assertEqual(self.jobs.fetch_by_id('job')['moderation_revision'],3)
    def test_reviews_require_reasons_reject_stale_versions_and_prevent_self_review(self):
        self.submit()
        for decision,revision,reviewer,reason in [('rejected',1,self.staff,''),('approved',2,self.staff,''),('approved',1,self.owner,'')]:
            with self.subTest(decision=decision,revision=revision,reviewer=reviewer),self.assertRaises(ValueError):
                ReviewRepository().decide('kyc',self.owner,reviewer,decision,revision,reason)
        ReviewRepository().decide('kyc',self.owner,self.staff,'rejected',1,'Document unclear')
        self.assertEqual(ReviewRepository().own_kyc(self.owner)['status'],'rejected')
        self.submit()
        self.assertEqual(ReviewRepository().own_kyc(self.owner)['revision'],2)
        with self.conn.cursor() as c:c.execute('SELECT COUNT(*) AS count FROM review_events');self.assertEqual(c.fetchone()['count'],1)

    def test_day_invoice_snapshot_and_active_extension(self):
        from app import app
        from app.services.posting_service import PostingService
        posting=PostingService();posting.connect=self.factory
        self.submit();ReviewRepository().decide('kyc',self.owner,self.staff,'approved',1,'Checked')
        with app.app_context(),patch.dict(app.config,MPESA_PAYBILL='123456'):
            number=posting.request_days('job',self.owner,'casual','standard',14)
            invoice=posting.invoice(number,self.owner)
            self.assertEqual(invoice['amount'],82);self.assertEqual(invoice['duration_days'],14)
            from decimal import Decimal
            self.assertEqual(Decimal(invoice['quote']['discount_amount']),Decimal('3.5'))
            ReviewRepository().decide('job','job',self.staff,'approved',2,'Checked')
            posting.settle(number,'INITIALPAY',82,'c2b')
            before=self.jobs.fetch_by_id('job')
            extension=posting.request_days('job',self.owner,'professional','standard',7,extension_only=True)
            invoice=posting.invoice(extension,self.owner)
            self.assertEqual(invoice['rate_code'],'casual');self.assertEqual(invoice['amount'],32)
            self.assertEqual(invoice['quote']['base_price'],'0')
            posting.settle(extension,'EXTENSIONPAY',32,'c2b')
            after=self.jobs.fetch_by_id('job')
            from datetime import timedelta
            self.assertEqual(after['live_from'],before['live_from'])
            self.assertEqual(after['live_until'],before['live_until']+timedelta(days=7))
