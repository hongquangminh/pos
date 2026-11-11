# ZaloPay serves the sandbox and the production merchant API on different hosts.
SANDBOX_API_URL = 'https://sb-openapi.zalopay.vn'
PRODUCTION_API_URL = 'https://openapi.zalopay.vn'

# The only currency ZaloPay settles, in whole dong.
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'zalopay'}

# An order is valid for 15 minutes after it is created (ZaloPay Create Order / Query Order).
LINK_LIFETIME_MINUTES = 15

# return_code of Create Order / Query Order / callback.
RETURN_SUCCESS = 1
RETURN_FAILED = 2
RETURN_PROCESSING = 3

# sub_return_code of Query Refund Status that mean "not finished yet": -1 waiting for approval, -16 in progress,
# -101 refund id not found (the request may not be visible yet).
# shortcut: -101 is never turned into an error, so a refund ZaloPay lost stays pending: check it in the ZaloPay
# portal. Upgrade when it happens.
REFUND_PENDING_SUB_CODES = (-1, -16, -101)

# Answers ZaloPay expects from the callback URL: anything but 1 makes it retry (up to 3 times).
CALLBACK_OK = {'return_code': 1, 'return_message': 'success'}
CALLBACK_INVALID = {'return_code': -1, 'return_message': 'mac not equal'}
