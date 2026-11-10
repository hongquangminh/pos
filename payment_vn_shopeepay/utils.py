"""ShopeePay request signature and amount units. Pure functions, no Odoo import, so they can be tested alone.

Rule from the ShopeePay "Get Started" page: HMAC-SHA256 of the request body with the secret key, Base64, sent in the
`X-Airpay-Req-H` header. The page's prose and its worked example disagree on one point (plain SHA-256 or HMAC);
the code samples use HMAC, so that is what is implemented. Same code as `pos_payment_vn_shopeepay.utils` on purpose:
the two apps are sold separately and must not depend on each other.
"""
import base64
import hashlib
import hmac


def sign(body: str, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()).decode()


def to_units(amount) -> int:
    """ShopeePay amounts are in 1/100 of the currency unit, also for VND (1 VND = 100)."""
    return int(round(amount)) * 100


def from_units(units) -> int:
    return int(units or 0) // 100
