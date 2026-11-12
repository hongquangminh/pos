import importlib
import sys
from unittest.mock import patch

from odoo.tests.common import BaseCase, tagged


@tagged('post_install', '-at_install')
class TestBaseVersionGuard(BaseCase):
    """Every installed pos_payment_vn_* adapter refuses to load on a base that is too old, with a readable message."""

    def test_old_base_is_refused_with_a_clear_message(self):
        adapters = [name for name in sys.modules
                    if name.startswith('odoo.addons.pos_payment_vn_') and name.count('.') == 2
                    and not name.endswith('_base')]
        self.assertGreaterEqual(len(adapters), 2, 'the adapters installed by the test run are loaded')
        for name in adapters:
            package = sys.modules[name]
            short = name.rpartition('.')[2]
            with self.subTest(adapter=short):
                with patch('odoo.modules.module.get_manifest', return_value={'version': '19.0.1.0.0'}):
                    message = rf'{short} needs pos_payment_vn_base >= .*found 19\.0\.1\.0\.0'
                    with self.assertRaisesRegex(ImportError, message):
                        importlib.reload(package)
                importlib.reload(package)  # the real base is new enough: loads again
