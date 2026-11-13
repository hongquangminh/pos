"""PayOS signatures. Pure functions, no Odoo import, so they can be tested alone.

Formulas follow https://payos.vn/docs/api/ and the webhook signature page, and were checked against
a live PayOS payment on 2026-11-05. Same code as `pos_payment_vn_payos.utils` on purpose: the two apps are
sold separately and must not depend on each other; `tests/test_utils.py` holds the same vectors.
"""
import hashlib
import hmac
import json


def _utf8(text: str) -> bytes:
    """Bytes for `compare_digest` and the HMAC: JSON allows a lone surrogate and non-ASCII text, and `str.encode()`
    or `compare_digest` on them raise instead of failing the signature check."""
    return text.encode('utf-8', 'surrogatepass')


def _hmac(data: str, key: str) -> str:
    return hmac.new(key.encode(), _utf8(data), hashlib.sha256).hexdigest()


def _sorted(value):
    if isinstance(value, dict):
        return {k: _sorted(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_sorted(v) for v in value]
    return value


def _text(value) -> str:
    if value is None or value in ('null', 'undefined'):
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (dict, list)):
        return json.dumps(_sorted(value), separators=(',', ':'), ensure_ascii=False)
    return str(value)


def sign_payment_request(amount, cancel_url, description, order_code, return_url, checksum_key) -> str:
    data = (f"amount={amount}&cancelUrl={cancel_url}&description={description}"
            f"&orderCode={order_code}&returnUrl={return_url}")
    return _hmac(data, checksum_key)


def sign_webhook_data(data: dict, checksum_key: str) -> str:
    """HMAC-SHA256 over `key=value` pairs of the webhook `data` object, keys sorted alphabetically."""
    return _hmac('&'.join(f"{k}={_text(data[k])}" for k in sorted(data)), checksum_key)


def verify_webhook(payload: dict, checksum_key: str) -> bool:
    if not isinstance(payload, dict):
        return False
    data, signature = payload.get('data'), payload.get('signature')
    if not isinstance(data, dict) or not isinstance(signature, str) or not checksum_key:
        return False
    return hmac.compare_digest(_utf8(sign_webhook_data(data, checksum_key)), _utf8(signature))
