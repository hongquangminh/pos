"""ZaloPay signatures. Pure functions, no Odoo import, so they can be tested alone.

Formulas follow the ZaloPay "APIs Integration Document" (Create Order, Callback, Query Order, redirect of the
Payment Gateway); `tests/test_utils.py` holds vectors computed with `openssl dgst -sha256 -hmac`.
Same code as `pos_payment_vn_zalopay.utils` on purpose: the two apps are sold separately and must not depend on
each other.
"""
import hashlib
import hmac
from datetime import timedelta


def _utf8(text: str) -> bytes:
    """Bytes for `compare_digest` and the HMAC: JSON allows a lone surrogate and non-ASCII text, and `str.encode()`
    or `compare_digest` on them raise instead of failing the signature check."""
    return text.encode('utf-8', 'surrogatepass')


def _hmac(data: str, key: str) -> str:
    return hmac.new(key.encode(), _utf8(data), hashlib.sha256).hexdigest()


def sign_create(app_id, app_trans_id, app_user, amount, app_time, embed_data, item, key1) -> str:
    """`mac` of a Create Order request (signed with key1)."""
    return _hmac('|'.join(str(v) for v in (app_id, app_trans_id, app_user, amount, app_time, embed_data, item)), key1)


def sign_query(app_id, app_trans_id, key1) -> str:
    """`mac` of a Query Order request (signed with key1)."""
    return _hmac(f"{app_id}|{app_trans_id}|{key1}", key1)


def sign_refund(app_id, zp_trans_id, amount, description, timestamp, key1) -> str:
    """`mac` of a Refund request (signed with key1; no `refund_fee_amount`)."""
    return _hmac('|'.join(str(v) for v in (app_id, zp_trans_id, amount, description, timestamp)), key1)


def sign_query_refund(app_id, m_refund_id, timestamp, key1) -> str:
    """`mac` of a Query Refund Status request (signed with key1)."""
    return _hmac(f"{app_id}|{m_refund_id}|{timestamp}", key1)


def verify_callback(data, mac, key2) -> bool:
    """Check the `mac` of a callback body: HMAC-SHA256 of the raw `data` string with key2."""
    if not isinstance(data, str) or not isinstance(mac, str) or not key2:
        return False
    return hmac.compare_digest(_utf8(_hmac(data, key2)), _utf8(mac.lower()))


def sign_redirect(params: dict, key2) -> str:
    """`checksum` of the redirect back from the ZaloPay payment gateway (signed with key2)."""
    keys = ('appid', 'apptransid', 'pmcid', 'bankcode', 'amount', 'discountamount', 'status')
    return _hmac('|'.join(str(params.get(k, '')) for k in keys), key2)


def verify_redirect(params: dict, key2) -> bool:
    received = params.get('checksum')
    if not isinstance(received, str) or not key2:
        return False
    return hmac.compare_digest(_utf8(sign_redirect(params, key2)), _utf8(received.lower()))


def vn_day(utc_datetime) -> str:
    """`yymmdd` in GMT+7, the prefix ZaloPay requires on `app_trans_id`, from a naive UTC datetime."""
    return (utc_datetime + timedelta(hours=7)).strftime('%y%m%d')
