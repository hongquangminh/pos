"""Casso webhook V2 signature. Pure functions, no Odoo import, so they can be tested alone.

The VietQR and payment-code helpers live in `pos_payment_vn_base.vietqr`.
"""
import hashlib
import hmac
import json


def _sort_keys(value):
    """Casso signs the payload with its object keys sorted (A to Z) at every level."""
    if isinstance(value, dict):
        return {k: _sort_keys(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_sort_keys(v) for v in value]
    return value


def _utf8(text: str) -> bytes:
    """Bytes for `compare_digest` and the HMAC: JSON allows a lone surrogate and non-ASCII text, and `str.encode()`
    or `compare_digest` on them raise instead of failing the signature check."""
    return text.encode('utf-8', 'surrogatepass')


def casso_signature(secret: str, timestamp: str, payload: dict) -> str:
    """Webhook V2 signature: HMAC-SHA512 (hex) of `<t>.<compact JSON, sorted keys>` (JS JSON.stringify style)."""
    message = f"{timestamp}.{json.dumps(_sort_keys(payload), separators=(',', ':'), ensure_ascii=False)}"
    return hmac.new(secret.encode(), _utf8(message), hashlib.sha512).hexdigest()


def verify_casso_signature(secret: str, header: str, payload) -> bool:
    """`header` is `X-Casso-Signature: t=<ms>,v1=<hex>`."""
    parts = dict(p.split('=', 1) for p in (header or '').split(',') if '=' in p)
    if not secret or not isinstance(payload, dict) or not parts.get('t') or not parts.get('v1'):
        return False
    return hmac.compare_digest(
        _utf8(casso_signature(secret, parts['t'], payload)), _utf8(parts['v1'].strip().lower()))
