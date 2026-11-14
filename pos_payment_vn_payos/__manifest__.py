{
    'name': 'POS VN QR Pay: PayOS',
    'version': '20.0.1.1.2',
    'category': 'Sales/Point of Sale',
    'summary': 'PayOS adapter for POS Vietnam QR Pay',
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['pos_payment_vn_base'],
    'data': ['views/vn_payment_account_views.xml'],
    'demo': ['demo/vn_payment_demo.xml'],
    'assets': {
        # Browser tours of pos_payment_vn_base; only loaded when Odoo runs tests.
        'web.assets_tests': ['pos_payment_vn_payos/static/tests/tours/*.js'],
    },
    'images': ['static/description/banner.png'],
    'price': 29.0,
    'currency': 'EUR',
    'license': 'OPL-1',
}
