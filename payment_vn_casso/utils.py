"""Casso helpers. Pure functions, no Odoo import, so they can be tested alone.

Same code as `pos_payment_vn_casso.utils` on purpose: the two apps are sold separately and must not depend on
each other; `tests/test_utils.py` holds the same vectors.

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

# Bank BIN (NAPAS) -> short name, from https://api.vietqr.io/v2/banks (banks with transferSupported only).
BANKS = [
    ('970415', 'VietinBank'), ('970436', 'Vietcombank'), ('970418', 'BIDV'), ('970405', 'Agribank'),
    ('970448', 'OCB'), ('970422', 'MBBank'), ('970407', 'Techcombank'), ('970416', 'ACB'),
    ('970432', 'VPBank'), ('970423', 'TPBank'), ('970403', 'Sacombank'), ('970437', 'HDBank'),
    ('970454', 'VietCapitalBank'), ('970429', 'SCB'), ('970441', 'VIB'), ('970443', 'SHB'),
    ('970431', 'Eximbank'), ('970426', 'MSB'), ('546034', 'CAKE'), ('546035', 'Ubank'),
    ('963388', 'Timo'), ('970400', 'SaigonBank'), ('970409', 'BacABank'), ('970412', 'PVcomBank'),
    ('970414', 'MBV'), ('970419', 'NCB'), ('970424', 'ShinhanBank'), ('970425', 'ABBANK'),
    ('970427', 'VietABank'), ('970428', 'NamABank'), ('970430', 'PGBank'), ('970433', 'VietBank'),
    ('970438', 'BaoVietBank'), ('970440', 'SeABank'), ('970446', 'COOPBANK'), ('970449', 'LPBank'),
    ('970452', 'KienLongBank'), ('668888', 'KBank'), ('970434', 'IndovinaBank'), ('422589', 'CIMB'),
    ('970444', 'CBBank'), ('970457', 'Woori'), ('970462', 'KookminHN'), ('970463', 'KookminHCM'),
]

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


def find_code(prefix: str, *texts) -> str | None:
    """The payment code inside the first text that has one."""
    pattern = re.compile(re.escape(prefix) + f'[0-9A-Z]{{{CODE_LENGTH}}}')
    for text in texts:
        found = pattern.search(normalize(text))
        if found:
            return found.group()
    return None


def _sort_keys(value):
    """Casso signs the payload with its object keys sorted (A to Z) at every level."""
    return {k: _sort_keys(v) for k, v in sorted(value.items())} if isinstance(value, dict) else value


def casso_signature(secret: str, timestamp: str, payload: dict) -> str:
    """Webhook V2 signature: HMAC-SHA512 (hex) of `<t>.<compact JSON, sorted keys>` (JS JSON.stringify style)."""
    message = f"{timestamp}.{json.dumps(_sort_keys(payload), separators=(',', ':'), ensure_ascii=False)}"
    return hmac.new(secret.encode(), message.encode(), hashlib.sha512).hexdigest()


def verify_casso_signature(secret: str, header: str, payload) -> bool:
    """`header` is `X-Casso-Signature: t=<ms>,v1=<hex>`."""
    parts = dict(p.split('=', 1) for p in (header or '').split(',') if '=' in p)
    if not secret or not isinstance(payload, dict) or not parts.get('t') or not parts.get('v1'):
        return False
    return hmac.compare_digest(
        casso_signature(secret, parts['t'], payload).encode(), parts['v1'].strip().lower().encode())
