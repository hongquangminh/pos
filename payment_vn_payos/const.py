PAYOS_URL = 'https://api-merchant.payos.vn'

# The only currency PayOS settles, in whole dong.
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'vietqr'}

# shortcut: fixed link lifetime, make it a provider field if shops need different values.
LINK_LIFETIME = 30 * 60

# PayOS status -> what the transaction becomes.
PENDING_STATUSES = ('PENDING', 'PROCESSING')
PAID_STATUSES = ('PAID',)
CANCELLED_STATUSES = ('CANCELLED', 'EXPIRED')
