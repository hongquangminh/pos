{
    'name': 'Payment Provider: VNPay',
    'version': '19.0.1.1.10',
    'category': 'Accounting/Payment Providers',
    'sequence': 353,
    'summary': 'Pay website, customer portal and invoice links with VNPay: VNPAY-QR, domestic bank, international card (Vietnam)',
    'description': " ",  # Non-empty string to avoid loading the README file.
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['payment'],
    'data': [
        'views/payment_vnpay_templates.xml',
        'views/payment_provider_views.xml',
        'data/payment_method_data.xml',
        'data/payment_provider_data.xml',
        'data/ir_cron.xml',
    ],
    # Browser tour of the website checkout (tests only: the bundle is loaded when Odoo runs tests).
    'assets': {'web.assets_tests': ['payment_vn_vnpay/static/tests/tours/*.js']},
    'images': ['static/description/banner.png'],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'price': 29.0,
    'currency': 'EUR',
    'license': 'OPL-1',
}
