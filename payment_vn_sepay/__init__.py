from . import controllers
from . import models

from odoo.addons.payment import reset_payment_provider, setup_provider


def post_init_hook(env):
    setup_provider(env, 'sepay')
    for provider in env['payment.provider'].search([('code', '=', 'sepay')]):
        provider.action_sepay_generate_key()


def uninstall_hook(env):
    reset_payment_provider(env, 'sepay')
