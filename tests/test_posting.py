import unittest
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from app import app
from app.services.posting_service import add_months,prices
from app.services.mpesa_service import phone_number
from app.blueprints.jobs_bp import _job_is_public
from auth_support import enable_rbac


class PostingTests(unittest.TestCase):
    def setUp(self):
        enable_rbac(self);app.config.update(TESTING=True,SECRET_KEY='test')
        self.client=app.test_client()
    def test_catalog_matches_proposed_prices_and_free_categories(self):
        from app.database.pricing_schema import JOB_RATES,SUBSCRIPTIONS,ADDONS
        self.assertEqual(len(JOB_RATES),19)
        self.assertEqual({row[0] for row in JOB_RATES if row[2]==0},{'internship','attachment','government','volunteer'})
        self.assertEqual(next(row for row in JOB_RATES if row[0]=='casual')[2:],(50,150,7))
        self.assertEqual(len(SUBSCRIPTIONS),7);self.assertEqual(len(ADDONS),11)

    def test_calendar_months_clamp_end_of_month(self):
        self.assertEqual(add_months(datetime(2028,1,31),1),datetime(2028,2,29))
        self.assertEqual(add_months(datetime(2026,12,31),4),datetime(2027,4,30))
    def test_prices_require_positive_whole_kes(self):
        with app.app_context(),patch.dict(app.config,JOB_POST_PRICE_1='1000',JOB_POST_PRICE_2='-5',JOB_POST_PRICE_3='NaN',JOB_POST_PRICE_4='1.5'):
            self.assertEqual(prices(),{1:Decimal('1000')})
    def test_phone_normalization(self):
        self.assertEqual(phone_number('0712345678'),'254712345678')
        self.assertEqual(phone_number('+254 112345678'),'254112345678')
        with self.assertRaises(ValueError):phone_number('254999999999')
    def test_visibility_requires_paid_live_window_and_both_approvals(self):
        job=dict(moderation_status='approved',employer_kyc_status='approved',posting_status='live',live_from=datetime(2020,1,1),live_until=datetime(2099,1,1))
        self.assertTrue(_job_is_public(job))
        for changes in [dict(posting_status='draft'),dict(posting_status='awaiting_payment'),dict(live_until=datetime(2020,2,1)),dict(employer_kyc_status='pending'),dict(moderation_status='pending')]:
            self.assertFalse(_job_is_public({**job,**changes}))
    def test_callbacks_require_secret_and_confirmation_is_not_payment(self):
        with patch.dict(app.config,MPESA_CALLBACK_TOKEN='x'*40):
            self.assertEqual(self.client.post('/payments/callback/wrong/c2b',json={}).status_code,404)
        with self.client.session_transaction() as s:s['user_id']='employer';s['auth_csrf']='csrf'
        with patch('app.blueprints.posting_bp.service.invoice',return_value={'status':'unpaid'}),patch('app.blueprints.posting_bp.service.settle') as settle:
            self.assertEqual(self.client.post('/employers/invoices/MJ123/confirm',data={'csrf_token':'csrf'}).status_code,302)
            settle.assert_not_called()
    def test_owner_invoice_route_and_csrf(self):
        with self.client.session_transaction() as s:s['user_id']='employer'
        with patch('app.blueprints.posting_bp.service.invoice',side_effect=LookupError):
            self.assertEqual(self.client.get('/employers/invoices/OTHER').status_code,404)
        self.assertEqual(self.client.post('/employers/invoices/OTHER/confirm').status_code,400)

class AdjustableDayTests(unittest.TestCase):
    def test_category_minimum_is_enforced_on_server(self):
        from unittest.mock import MagicMock
        from app.services.posting_service import PostingService
        service=PostingService();conn=MagicMock();cursor=conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect=[dict(posting_status='draft'),dict(duration_days=14)]
        with app.app_context(),patch.object(service,'connect',return_value=conn):
            with self.assertRaisesRegex(ValueError,'at least 14'):service.request_days('job','owner','domestic','standard',7)
        conn.rollback.assert_called_once()
    def test_selected_days_are_used_after_approval(self):
        from unittest.mock import MagicMock
        from app.services.posting_service import activate_ready
        cursor=MagicMock();cursor.fetchone.return_value=dict(id='invoice',duration_days=21,months=0)
        with patch('app.services.posting_service.utcnow',return_value=datetime(2026,12,6)):
            self.assertTrue(activate_ready(cursor,'job'))
        self.assertEqual(cursor.execute.call_args_list[1].args[1],(datetime(2026,12,6),datetime(2026,12,27),'job'))
