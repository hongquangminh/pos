"""Casso helpers. Pure functions, no Odoo import, so they can be tested alone.

The signature helpers are the same code as `pos_payment_vn_casso.utils`, and the VietQR helpers a copy of
`pos_payment_vn_base/vietqr.py`, on purpose: the apps are sold separately and must not depend on each other;
`tests/test_utils.py` holds the same vectors.

- VietQR (NAPAS 247, EMVCo) payload: https://vietqr.io/ and EMV QRCPS merchant-presented mode.
- Payment code: the memo the customer's bank app pre-fills; banks upper-case it and may add spaces or dashes.
"""
import hashlib
import hmac
import json
import re
import secrets
from datetime import UTC
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo('Asia/Ho_Chi_Minh')
CODE_LENGTH = 8
# No 0/O/1/I: a person may have to read the code out when the transfer is checked by hand.
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def crc16_ccitt(text: str) -> str:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), 4 upper-case hex digits."""
    crc = 0xFFFF
    for byte in text.encode():
        crc ^= byte << 8
        for _bit in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def build_vietqr(bank_bin: str, account: str, amount: int, memo: str) -> str:
    """VietQR 'transfer to account' payload with amount and memo (dynamic QR, tag 01 = 12)."""
    beneficiary = _tlv('00', bank_bin) + _tlv('01', account)
    payload = (
        _tlv('00', '01') + _tlv('01', '12')
        + _tlv('38', _tlv('00', 'A000000727') + _tlv('01', beneficiary) + _tlv('02', 'QRIBFTTA'))
        + _tlv('53', '704') + _tlv('54', str(int(amount))) + _tlv('58', 'VN')
        + _tlv('62', _tlv('08', memo))
        + '6304'
    )
    return payload + crc16_ccitt(payload)


def new_code(prefix: str) -> str:
    return prefix + ''.join(secrets.choice(CODE_ALPHABET) for _i in range(CODE_LENGTH))


def normalize(text) -> str:
    return re.sub(r'[^0-9A-Z]', '', str(text or '').upper())


def to_vn_date(naive_utc) -> str:
    """The Vietnam calendar date (`YYYY-MM-DD`, what the Casso API filters on) of a naive UTC datetime."""
    return naive_utc.replace(tzinfo=UTC).astimezone(VN_TZ).strftime('%Y-%m-%d')


def find_codes(prefix: str, *texts) -> list[str]:
    """Every payment code in the texts, in order.

    Overlapping matches count: a bank tag such as `MBVCB` can look like a prefix `MB` plus a code, so the
    caller keeps the code that belongs to one of its payments.
    """
    pattern = re.compile(f'(?=({re.escape(prefix)}[{CODE_ALPHABET}]{{{CODE_LENGTH}}}))')
    return list(dict.fromkeys(code for text in texts for code in pattern.findall(normalize(text))))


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
