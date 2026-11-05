{
    'name': 'POS Vietnam QR Payment (base)',
    'version': '19.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Webhook-confirmed bank QR payments in POS for Vietnamese providers',
    'depends': ['point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron.xml',
        'views/vn_payment_account_views.xml',
        'views/pos_payment_method_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_payment_vn_base/static/src/**/*',
        ],
    },
    'license': 'LGPL-3',
}
