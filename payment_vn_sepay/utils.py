"""SePay helpers. Pure functions, no Odoo import, so they can be tested alone.

- VietQR (NAPAS 247, EMVCo) payload: https://vietqr.io/ and EMV QRCPS merchant-presented mode.
- Payment code: the memo the customer's bank app pre-fills; banks upper-case it and may add spaces or dashes.

The VietQR helpers are a copy of `pos_payment_vn_base/vietqr.py` on purpose: the two apps are sold separately and
must not depend on each other; `tests/test_utils.py` holds the same vectors.
"""
import re
import secrets
from datetime import timedelta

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


def find_codes(prefix: str, *texts) -> list[str]:
    """Every payment code in the texts, in order (SePay `code`, then the raw `content`).

    Overlapping matches count: a bank tag such as `MBVCB` can look like a prefix `MB` plus a code, so the
    caller keeps the code that belongs to one of its payments.
    """
    pattern = re.compile(f'(?=({re.escape(prefix)}[{CODE_ALPHABET}]{{{CODE_LENGTH}}}))')
    return list(dict.fromkeys(code for text in texts for code in pattern.findall(normalize(text))))


def to_vn_time(naive_utc) -> str:
    """The SePay API reads and writes Vietnam local time (UTC+7, no daylight saving)."""
    return (naive_utc + timedelta(hours=7)).strftime('%Y-%m-%d %H:%M:%S')
