"""VNPay signatures. Pure functions, no Odoo import, so they can be tested alone.

Formulas follow the VNPay `pay` / `querydr` specification (API 2.1.0), read in the source of the open-source
`vnpay` Node.js library; `tests/test_utils.py` holds vectors computed with `openssl dgst -sha512 -hmac`.
Same code as `pos_payment_vn_vnpay.utils` on purpose: the two apps are sold separately and must not depend on
each other.
"""
import hashlib
import hmac
from datetime import timedelta
from urllib.parse import quote_plus

SECURE_HASH_KEYS = ('vnp_SecureHash', 'vnp_SecureHashType')


def _utf8(text: str) -> bytes:
    """Bytes for `compare_digest` and the HMAC: JSON allows a lone surrogate and non-ASCII text, and `str.encode()`
    or `compare_digest` on them raise instead of failing the signature check."""
    return text.encode('utf-8', 'surrogatepass')


def _hmac(data: str, secret: str) -> str:
    return hmac.new(secret.encode(), _utf8(data), hashlib.sha512).hexdigest()


def _quote(value) -> str:
    # `~` is escaped too, like PHP's urlencode and the WHATWG form encoder VNPay's own samples use.
    return quote_plus(str(value), safe='').replace('~', '%7E')


def to_query(params: dict) -> str:
    """Parameters sorted by name, empty ones dropped, URL-encoded (space as `+`): the string that is signed."""
    return '&'.join(
        f"{key}={_quote(params[key])}" for key in sorted(params)
        if key not in SECURE_HASH_KEYS and params[key] not in (None, ''))


def sign(params: dict, secret: str) -> str:
    return _hmac(to_query(params), secret)


def verify(params: dict, secret: str) -> bool:
    """Check the `vnp_SecureHash` of a return URL or IPN query."""
    received = params.get('vnp_SecureHash')
    if not isinstance(received, str) or not secret:
        return False
    return hmac.compare_digest(_utf8(sign(params, secret)), _utf8(received.lower()))


def _pipe(*values) -> str:
    return '|'.join('' if value is None else str(value) for value in values)


def sign_query_request(request_id, version, tmn_code, txn_ref, transaction_date, create_date, ip_addr,
                       order_info, secret) -> str:
    """Checksum of a `querydr` request body."""
    return _hmac(_pipe(request_id, version, 'querydr', tmn_code, txn_ref, transaction_date, create_date,
                       ip_addr, order_info), secret)


def sign_query_response(data: dict, tmn_code: str, secret: str) -> str:
    """Checksum of a `querydr` response body."""
    return _hmac(_pipe(
        data.get('vnp_ResponseId'), data.get('vnp_Command'), data.get('vnp_ResponseCode'),
        data.get('vnp_Message'), tmn_code, data.get('vnp_TxnRef'), data.get('vnp_Amount'),
        data.get('vnp_BankCode'), data.get('vnp_PayDate'), data.get('vnp_TransactionNo'),
        data.get('vnp_TransactionType'), data.get('vnp_TransactionStatus'), data.get('vnp_OrderInfo'),
        data.get('vnp_PromotionCode'), data.get('vnp_PromotionAmount')), secret)


def verify_query_response(data: dict, tmn_code: str, secret: str) -> bool:
    received = data.get('vnp_SecureHash')
    if not isinstance(received, str) or not secret:
        return False
    return hmac.compare_digest(_utf8(sign_query_response(data, tmn_code, secret)), _utf8(received.lower()))


def sign_refund_request(request_id, version, tmn_code, transaction_type, txn_ref, amount, transaction_no,
                        transaction_date, create_by, create_date, ip_addr, order_info, secret) -> str:
    """Checksum of a `refund` request body (`amount` is the x100 value sent to VNPay)."""
    return _hmac(_pipe(request_id, version, 'refund', tmn_code, transaction_type, txn_ref, amount, transaction_no,
                       transaction_date, create_by, create_date, ip_addr, order_info), secret)


def sign_refund_response(data: dict, tmn_code: str, secret: str) -> str:
    """Checksum of a `refund` response body (a shorter list than `querydr`: no promotion fields)."""
    return _hmac(_pipe(
        data.get('vnp_ResponseId'), data.get('vnp_Command'), data.get('vnp_ResponseCode'),
        data.get('vnp_Message'), tmn_code, data.get('vnp_TxnRef'), data.get('vnp_Amount'),
        data.get('vnp_BankCode'), data.get('vnp_PayDate'), data.get('vnp_TransactionNo'),
        data.get('vnp_TransactionType'), data.get('vnp_TransactionStatus'), data.get('vnp_OrderInfo')), secret)


def verify_refund_response(data: dict, tmn_code: str, secret: str) -> bool:
    received = data.get('vnp_SecureHash')
    if not isinstance(received, str) or not secret:
        return False
    return hmac.compare_digest(_utf8(sign_refund_response(data, tmn_code, secret)), _utf8(received.lower()))


def vn_date(utc_datetime) -> str:
    """`yyyyMMddHHmmss` in GMT+7 (VNPay's only time zone) from a naive UTC datetime, as Odoo stores them."""
    return (utc_datetime + timedelta(hours=7)).strftime('%Y%m%d%H%M%S')


def order_info(text: str) -> str:
    """VNPay wants Vietnamese without accents or special characters in `vnp_OrderInfo`."""
    return ''.join(c for c in text if c.isascii() and (c.isalnum() or c == ' ')).strip()[:200]
