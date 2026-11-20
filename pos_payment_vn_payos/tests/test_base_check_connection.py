from unittest.mock import MagicMock, patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

# Tests of the "Check Connection" button of pos_payment_vn_base (see test_base_pos_rpc.py for why they live here).


@tagged('post_install', '-at_install')
class TestBaseCheckConnection(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'checksum',
        })

    def _answer(self, **kw):
        response = MagicMock(status_code=200)
        response.json.return_value = {'code': '00', 'desc': 'success', 'data': {}, **kw}
        return patch('requests.post', return_value=response)

    def _check(self, base_url, **answer):
        self.env['ir.config_parameter'].sudo().set_param('web.base.url', base_url)
        self.account.invalidate_recordset()
        with self._answer(**answer):
            self.account.action_vn_check_connection()
        return self.account.check_result

    def test_verdict_is_kept_on_the_account(self):
        result = self._check('https://pos.example.com')
        self.assertTrue(self.account.check_date)
        self.assertEqual(result.count('text-success'), 2)  # webhook URL and credentials
        self.assertNotIn('text-danger', result)

    def test_local_or_plain_http_webhook_url_is_a_warning(self):
        for url in ('http://pos.example.com', 'https://localhost:8069', 'https://192.168.1.5'):
            with self.subTest(url=url):
                result = self._check(url)
                self.assertEqual(result.count('text-warning'), 1)
                self.assertIn('not a public HTTPS address', result)

    def test_provider_refusal_is_a_failure_with_its_message(self):
        result = self._check('https://pos.example.com', code='214', desc='Gateway <not> found')
        self.assertIn('text-danger', result)
        self.assertIn('Gateway &lt;not&gt; found', result)  # the provider's text is escaped

    def test_only_administrators_can_check(self):
        manager = new_test_user(self.env, 'vn_check_manager', groups='point_of_sale.group_pos_manager')
        with self.assertRaises(AccessError):
            self.account.with_user(manager).action_vn_check_connection()
