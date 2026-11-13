"""MoMo signatures. Pure functions, no Odoo import, so they can be tested alone.

Formulas follow the field order of MoMo's official samples (github.com/momo-wallet/payment, `captureWallet`
create request and the IPN / return check): HMAC-SHA256 over `key=value` pairs joined by `&`, keys in
alphabetical order, with the `accessKey` of the partner added by the receiver. Same code as
`pos_payment_vn_momo.utils` on purpose: the two apps are sold separately and must not depend on each other;
`tests/test_utils.py` holds the same vectors.
"""
import hashlib
import hmac

CREATE_KEYS = (
    'accessKey', 'amount', 'extraData', 'ipnUrl', 'orderId', 'orderInfo', 'partnerCode', 'redirectUrl',
    'requestId', 'requestType')
RESULT_KEYS = (
    'accessKey', 'amount', 'extraData', 'message', 'orderId', 'orderInfo', 'orderType', 'partnerCode', 'payType',
    'requestId', 'responseTime', 'resultCode', 'transId')
QUERY_KEYS = ('accessKey', 'orderId', 'partnerCode', 'requestId')
REFUND_KEYS = ('accessKey', 'amount', 'description', 'orderId', 'partnerCode', 'requestId', 'transId')


def _utf8(text: str) -> bytes:
    """Bytes for `compare_digest` and the HMAC: JSON allows a lone surrogate and non-ASCII text, and `str.encode()`
    or `compare_digest` on them raise instead of failing the signature check."""
    return text.encode('utf-8', 'surrogatepass')


def _hmac(data: str, secret: str) -> str:
    return hmac.new(secret.encode(), _utf8(data), hashlib.sha256).hexdigest()


def _raw(keys, data: dict, access_key: str) -> str:
    values = {**data, 'accessKey': access_key}
    return '&'.join(f"{key}={'' if values.get(key) is None else values[key]}" for key in keys)


def sign_create(data: dict, access_key: str, secret: str) -> str:
    """Signature of a `/v2/gateway/api/create` body (without its `signature`)."""
    return _hmac(_raw(CREATE_KEYS, data, access_key), secret)


def sign_query(data: dict, access_key: str, secret: str) -> str:
    """Signature of a `/v2/gateway/api/query` body."""
    return _hmac(_raw(QUERY_KEYS, data, access_key), secret)


def sign_refund(data: dict, access_key: str, secret: str) -> str:
    """Signature of a `/v2/gateway/api/refund` body."""
    return _hmac(_raw(REFUND_KEYS, data, access_key), secret)


def sign_result(data: dict, access_key: str, secret: str) -> str:
    return _hmac(_raw(RESULT_KEYS, data, access_key), secret)


def verify_result(data: dict, access_key: str, secret: str) -> bool:
    """Check the `signature` of an IPN body or a return URL query (same fields, same signature)."""
    received = data.get('signature')
    if not isinstance(received, str) or not secret or not access_key:
        return False
    return hmac.compare_digest(_utf8(sign_result(data, access_key, secret)), _utf8(received.lower()))
