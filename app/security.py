import hashlib
import hmac

PREFIX = "sha256="


# True only if header is "sha256=<hex>" and <hex> is the HMAC-SHA256 of the exact raw body; constant-time compare.
def verify_signature(raw_body: bytes, header: str | None, secret: str) -> bool:
    if not header or not header.startswith(PREFIX):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header[len(PREFIX):].strip().lower().encode())
