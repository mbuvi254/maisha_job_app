import unittest
from decimal import Decimal
from datetime import datetime
from unittest.mock import MagicMock,patch
from app.services.advert_pricing_service import quote_advert
from app.services.posting_service import activate_ready

RATE=dict(standard_price=Decimal('50'),duration_days=7,extra_day_price=Decimal('5'),maximum_days=120,discount_7=10,discount_14=20,discount_30=30)

class AdvertPricingTests(unittest.TestCase):
    def test_approved_casual_examples(self):
        for days,total in [(7,50),(10,65),(14,82),(21,106),(30,142),(45,183),(60,236),(90,341)]:
            with self.subTest(days=days):self.assertEqual(quote_advert(RATE,days)['total'],Decimal(total))
    def test_only_extension_is_discounted(self):
        q=quote_advert(RATE,14)
        self.assertEqual(q['base_price'],50);self.assertEqual(q['discount_amount'],Decimal('3.5'))
        self.assertEqual(q['total'],82)
    def test_thresholds_and_bounds(self):
        for extra,percent in [(6,0),(7,10),(13,10),(14,20),(29,20),(30,30)]:
            self.assertEqual(quote_advert(RATE,7+extra)['discount_percent'],percent)
        for days in [6,121,7.5,True]:
            with self.assertRaises(ValueError):quote_advert(RATE,days)
    def test_free_categories_and_extension_only(self):
        self.assertEqual(quote_advert({**RATE,'standard_price':0,'extra_day_price':0},120)['total'],0)
        q=quote_advert(RATE,7,extension_only=True)
        self.assertEqual(q['base_price'],0);self.assertEqual(q['extra_days'],7);self.assertEqual(q['total'],32)
    def test_extension_adds_time_without_resetting_original_start(self):
        cursor=MagicMock();cursor.fetchone.return_value=dict(id='invoice',posting_kind='extension',duration_days=14,previous_live_from=datetime(2026,11,1),previous_live_until=datetime(2026,12,20))
        with patch('app.services.posting_service.utcnow',return_value=datetime(2026,12,6)):activate_ready(cursor,'job')
        self.assertEqual(cursor.execute.call_args_list[1].args[1],(datetime(2026,11,1),datetime(2027,1,3),'job'))
