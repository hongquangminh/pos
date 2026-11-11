SANDBOX_URL = 'https://test-payment.momo.vn'
PRODUCTION_URL = 'https://payment.momo.vn'
CREATE_ENDPOINT = '/v2/gateway/api/create'
QUERY_ENDPOINT = '/v2/gateway/api/query'
REFUND_ENDPOINT = '/v2/gateway/api/refund'

# The only currency MoMo settles, in whole dong.
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'momo'}

# shortcut: MoMo's docs give a default of 15 min for the payment URL (written for the token flow of the same `create`
# API, "customizable per merchant"; not confirmed for captureWallet, this module sends no `orderExpireTime`). The
# window is longer on purpose, so a merchant with a longer MoMo setting is not cancelled early: a transaction still
# open after it is cancelled by the cron, and money arriving later is still accepted. Make it a provider field if
# shops need another value.
LINK_LIFETIME_MINUTES = 60

# resultCode of a create / IPN / return / query message.
RESULT_PAID = 0
# 1000 initiated, 7000 / 7002 being processed, 9000 authorized: nothing final yet.
RESULTS_PENDING = (1000, 7000, 7002, 9000)
# 1003 cancelled, 1005 expired, 1006 refused by the customer.
RESULTS_CANCELLED = (1003, 1005, 1006)
