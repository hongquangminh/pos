import itertools
import json
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.addons.pos_payment_vn_zalopay import utils
from odoo.tests import tagged

from .test_zalopay_flow import APP_ID, KEY1, KEY2, QR


@tagged('post_install', '-at_install')
class TestZalopayTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'zalopay'
    TXN_ID = '261110000012345'
    # ZaloPay only says it received the refund request: the alert tells the cashier, the cron closes it later.
    refund_outcome, refund_states = 'pending', ['pending']
    cancel_finds_payment = False

    @classmethod
    def _account_values(cls):
        return {'zalopay_app_id': APP_ID, 'zalopay_key1': KEY1, 'zalopay_key2': KEY2}

    def _gateway(self):
        # The reference is `yymmdd_` + the millisecond clock: a clock that ticks a second per call makes the first one
        # known to `_webhook()` (the day is read the same way there; a test run across midnight would miss it).
        clock = MagicMock()
        clock.time.side_effect = itertools.count(1762000000.0, 1.0)
        self.enterContext(patch('odoo.addons.pos_payment_vn_zalopay.models.vn_payment_account.time', clock))

        def fake_api(account, label, method, url, timeout=10, **kwargs):
            payload = kwargs['data']
            if url.endswith('/v2/create'):
                self._issue(payload['app_trans_id'])
                return {'return_code': 1, 'qr_code': QR, 'order_url': 'https://qcgateway.zalopay.vn/openinapp?order=abc'}
            if url.endswith('/v2/refund'):
                return {'return_code': 1, 'return_message': 'x', 'sub_return_code': 1, 'refund_id': 261110000099}
            paid = self._paid_amount(payload['app_trans_id'])  # /v2/query
            if not paid:
                return {'return_code': 3, 'return_message': 'Processing'}
            return {'return_code': 1, 'amount': paid, 'zp_trans_id': int(self.TXN_ID)}

        self.patch(self.env.registry['vn.payment.account'], '_vn_http_json', fake_api)

    def _webhook(self):
        data = json.dumps({
            'app_id': int(APP_ID), 'app_trans_id': f"{utils.vn_day(fields.Datetime.now())}_1762000000000",
            'app_time': 1762000000000, 'app_user': 'pos', 'amount': 2000, 'embed_data': '{}', 'item': '[]',
            'zp_trans_id': int(self.TXN_ID), 'server_time': 1762000030000, 'channel': 38,
        })
        return self._json_webhook(
            f'/vn_pay/zalopay/{self.account.id}/callback', {'data': data, 'mac': utils._hmac(data, KEY2), 'type': 1})
