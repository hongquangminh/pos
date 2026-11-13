# Live and sandbox host of the SePay API v2: same format, but a Test Mode token only works on the sandbox.
SEPAY_API = {'live': 'https://userapi.sepay.vn/v2', 'test': 'https://userapi-sandbox.sepay.vn/v2'}

# The only currency a Vietnamese bank account receives, in whole dong.
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider. Not `vietqr`: `payment_vn_payos` owns that one.
DEFAULT_PAYMENT_METHOD_CODES = {'vietqr_sepay'}

# shortcut: fixed lifetime of a pending payment, make it a provider field if shops need different values.
# Money that arrives after it still confirms the transaction.
PENDING_LIFETIME_HOURS = 24

# The transactions API is only a fallback for a lost webhook: ask from the transaction's creation (minus a margin)
# and read at most this many pages.
QUERY_MARGIN_MINUTES = 5
QUERY_PAGES = 5  # x 100 transactions
# shortcut: the cron reads the transfers once per provider for all its pending payments, oldest first, from the oldest
# pending payment (up to 24 h back). Past this many pages (2,000 transfers) it never reads the newest ones: a shop with
# that many incoming transfers a day relies on the webhook and the "I have paid" button, which reads from the
# payment's own creation time. Make the window follow the newest page first if such a shop appears.
CRON_QUERY_PAGES = 20

# "I have paid, check now" on the QR page asks SePay at most once per transaction in this many seconds: the page
# is public, and SePay limits how often the API may be called.
CHECK_INTERVAL_SECONDS = 30
