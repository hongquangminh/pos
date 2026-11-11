{
    'name': 'Payment Provider: ShopeePay (Beta)',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Payment Providers',
    'sequence': 356,
    'summary': 'Beta: Pay website, customer portal and invoice links with ShopeePay Checkout (Vietnam)',
    'description': " ",  # Non-empty string to avoid loading the README file.
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['payment'],
    'data': [
        'views/payment_shopeepay_templates.xml',
        'views/payment_provider_views.xml',
        'data/payment_method_data.xml',
        'data/payment_provider_data.xml',
        'data/ir_cron.xml',
    ],
    'images': ['static/description/banner.png'],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'price': 29.0,
    'currency': 'EUR',
    'license': 'OPL-1',
    # No ShopeePay sandbox to test with (credentials come only with a merchant agreement): not installable until
    # one real transaction has run. Set to True then.
    'installable': False,
}
