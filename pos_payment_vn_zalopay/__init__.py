from odoo.modules.module import get_manifest

# Odoo cannot pin a minimum version of a dependency, so an adapter updated without its base would die on a bare
# ImportError. Lowest pos_payment_vn_base this module runs on; raise it when the module starts using newer base code.
BASE_MIN_VERSION = '19.0.1.4.0'
_base_version = get_manifest('pos_payment_vn_base').get('version', '0')
if [int(p) for p in _base_version.split('.')] < [int(p) for p in BASE_MIN_VERSION.split('.')]:
    raise ImportError(
        f"{__name__.rpartition('.')[2]} needs pos_payment_vn_base >= {BASE_MIN_VERSION}, found {_base_version}. "
        "Update pos_payment_vn_base to the same release as the other pos_payment_vn_* apps, then restart Odoo."
    )

from . import controllers  # noqa: E402
from . import models  # noqa: E402
