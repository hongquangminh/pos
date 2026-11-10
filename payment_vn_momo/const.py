SANDBOX_URL = 'https://test-payment.momo.vn'
PRODUCTION_URL = 'https://payment.momo.vn'
CREATE_ENDPOINT = '/v2/gateway/api/create'
QUERY_ENDPOINT = '/v2/gateway/api/query'
REFUND_ENDPOINT = '/v2/gateway/api/refund'

# The only currency MoMo settles, in whole dong.
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'momo'}

# shortcut: the payment page of MoMo lives ~15 min by default; a transaction still open after this window is
# cancelled by the cron (money arriving later is still accepted). Make it a provider field if shops need more.
LINK_LIFETIME_MINUTES = 60

# resultCode of a create / IPN / return / query message.
RESULT_PAID = 0
# 1000 initiated, 7000 / 7002 being processed, 9000 authorized: nothing final yet.
RESULTS_PENDING = (1000, 7000, 7002, 9000)
# 1003 cancelled, 1005 expired, 1006 refused by the customer.
RESULTS_CANCELLED = (1003, 1005, 1006)
