{
    'name': 'POS Vietnam QR Pay',
    'version': '19.0.1.5.3',
    'category': 'Sales/Point of Sale',
    'summary': 'Bank QR payments in POS, confirmed by provider webhook (Vietnam)',
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['point_of_sale'],
    'external_dependencies': {'python': ['qrcode']},
    'data': [
        'security/ir.model.access.csv',
        'security/vn_payment_security.xml',
        'data/ir_cron.xml',
        'views/vn_payment_account_views.xml',
        'views/pos_payment_method_views.xml',
        'views/vn_payment_setup_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_payment_vn_base/static/src/**/*',
        ],
        # Browser tours of the POS QR flow, run by every adapter; only loaded when Odoo runs tests.
        'web.assets_tests': ['pos_payment_vn_base/static/tests/tours/*.js'],
    },
    'images': ['static/description/banner.png'],
    'license': 'OPL-1',
}
