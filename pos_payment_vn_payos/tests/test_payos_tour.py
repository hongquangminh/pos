import itertools
from unittest.mock import MagicMock, patch

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.addons.pos_payment_vn_payos import utils
from odoo.exceptions import UserError
from odoo.tests import tagged

CHECKSUM_KEY = 'checksum-key'


@tagged('post_install', '-at_install')
class TestPayosTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'payos'

    @classmethod
    def _account_values(cls):
        return {'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': CHECKSUM_KEY}

    def _gateway(self):
        # The order code is the millisecond clock: a clock that ticks a second per call gives codes 1762000000000, ...
        clock = MagicMock()
        clock.time.side_effect = itertools.count(1762000000.0, 1.0)
        self.enterContext(patch('odoo.addons.pos_payment_vn_payos.models.vn_payment_account.time', clock))

        def fake_request(account, method, path, payload=None, signed=False):
            if method == 'POST' and path == '/v2/payment-requests':
                self._issue(str(payload['orderCode']))
                return {'checkoutUrl': 'https://pay.test/checkout', 'qrCode': '00020101021238570010A000000727'}
            if path.endswith('/cancel'):
                if self.cancel_refused:
                    raise UserError('refused')
                return {}
            paid = self._paid_amount(path.rsplit('/', 1)[-1])
            return {'status': 'PAID' if paid else 'PENDING', 'amountPaid': paid}

        self.patch(self.env.registry['vn.payment.account'], '_payos_request', fake_request)

    def _webhook(self):
        data = {'orderCode': 1762000000000, 'amount': 2000, 'reference': self.TXN_ID, 'code': '00', 'desc': 'ok'}
        body = {'code': '00', 'desc': 'success', 'success': True, 'data': data,
                'signature': utils.sign_webhook_data(data, CHECKSUM_KEY)}
        return self._json_webhook(f'/vn_pay/payos/{self.account.id}/webhook', body)
