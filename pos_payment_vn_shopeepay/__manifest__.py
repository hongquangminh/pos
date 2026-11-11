{
    'name': 'POS VN QR Pay: ShopeePay (Beta)',
    'version': '19.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Beta: ShopeePay adapter for POS Vietnam QR Pay: the customer scans the QR in the ShopeePay app',
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['pos_payment_vn_base'],
    'data': ['views/vn_payment_account_views.xml'],
    'images': ['static/description/banner.png'],
    'price': 29.0,
    'currency': 'EUR',
    'license': 'OPL-1',
    # No ShopeePay sandbox to test with (credentials come only with a merchant agreement): not installable until
    # one real transaction has run. Set to True then.
    'installable': False,
}
