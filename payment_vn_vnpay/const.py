# VNPay hosts the payment page and the merchant API on the same host.
SANDBOX_PAYMENT_URL = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
SANDBOX_API_URL = 'https://sandbox.vnpayment.vn/merchant_webapi/api/transaction'
# shortcut: production hosts as in VNPay's integration kit; each merchant can override them on the provider.
PRODUCTION_PAYMENT_URL = 'https://pay.vnpay.vn/vpcpay.html'
PRODUCTION_API_URL = 'https://pay.vnpay.vn/merchant_webapi/api/transaction'

API_VERSION = '2.1.0'

# The only currency VNPay settles, in whole dong (amounts are sent x100).
SUPPORTED_CURRENCY = 'VND'

# Codes of the payment methods activated with the provider.
DEFAULT_PAYMENT_METHOD_CODES = {'vnpay'}

# shortcut: fixed link lifetime, make it a provider field if shops need different values.
LINK_LIFETIME_MINUTES = 30

# vnp_ResponseCode of a return/IPN: what the customer ended up doing.
RESPONSE_PAID = '00'
RESPONSE_CANCELLED = ('24',)  # customer cancelled
RESPONSE_EXPIRED = ('11',)  # payment window elapsed
RESPONSE_SUSPECTED = '07'  # money taken, VNPay flags it: the merchant approves it in the VNPay portal

# vnp_TransactionStatus of an IPN / querydr: 00 paid, 01 not finished, 02 failed.
STATUS_PAID = '00'
STATUS_PENDING = '01'

# vnp_TransactionType of a `refund` request: 02 refunds the whole payment, 03 a part of it.
REFUND_FULL = '02'
REFUND_PARTIAL = '03'
# vnp_TransactionStatus 09 of a `refund` answer: VNPay rejected the refund (05/06: being processed or sent to the bank).
REFUND_REJECTED_STATUS = '09'

# IPN answers VNPay expects.
IPN_OK = {'RspCode': '00', 'Message': 'Confirm Success'}
IPN_NOT_FOUND = {'RspCode': '01', 'Message': 'Order not found'}
IPN_ALREADY_CONFIRMED = {'RspCode': '02', 'Message': 'Order already confirmed'}
IPN_INVALID_AMOUNT = {'RspCode': '04', 'Message': 'Invalid amount'}
IPN_INVALID_CHECKSUM = {'RspCode': '97', 'Message': 'Invalid signature'}
