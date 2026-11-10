# shortcut: hosts built from the pattern on ShopeePay's Get Started page (api.gw.uat.airpay.<region>); ShopeePay
# does not print the Vietnam ones. Each provider can override them (field "API URL").
SANDBOX_API_URL = 'https://api.gw.uat.airpay.vn'
PRODUCTION_API_URL = 'https://api.gw.airpay.vn'

# The only currency of ShopeePay Vietnam, in whole dong (sent to ShopeePay in hundredths).
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'shopeepay'}

# shortcut: fixed checkout lifetime (ShopeePay allows up to 24 h), make it a provider field if shops need others.
CHECKOUT_LIFETIME = 30 * 60

# Status of a checkout session (Get Checkout Status), compared in lower case: the page does not fix the case.
PENDING_STATUSES = ('active',)
PAID_STATUSES = ('successful', 'settled')
CANCELLED_STATUSES = ('expired', 'cancelled')
