{
    'name': 'POS VN QR Pay: Bank Reconciliation',
    'version': '19.0.1.0.6',
    'category': 'Sales/Point of Sale',
    'summary': 'Match bank statement lines with POS Vietnam QR payments and reconcile them automatically',
    'author': 'M4X Solutions',
    'website': 'https://m4x.id.vn',
    'support': 'minhhong.erp@gmail.com',
    'depends': ['pos_payment_vn_base'],
    'data': [
        'data/ir_cron.xml',
        'views/vn_payment_intent_views.xml',
    ],
    'images': ['static/description/banner.png'],
    'license': 'OPL-1',
}
