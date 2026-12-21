"""Sign-in with an access key (passkey, WebAuthn): Face ID / Touch ID / fingerprint, the key is stored in the Apple keychain or in Chrome.

A small verification of our own without extra packages (only cryptography is needed, and it is already installed):
  - registration: we check clientDataJSON (type, challenge, origin) and authenticatorData (our site, finger/face confirmed),
    and extract the public key. We do not request the manufacturer attestation ("none"): what matters is that the key was created by the user
    in their own already open session.
  - sign-in: the same clientDataJSON and authenticatorData check plus a signature check with the key from the database.
A key with identity confirmation (UV: face, fingerprint or phone code) replaces the password and the 2FA code, as with Google and Apple.
"""
import base64
import hashlib
import json
import secrets
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from services.i18n import tr

CHALLENGE_TTL = 300
_challenges = {}                 # ticket -> (challenge bytes, purpose, user_id, expires)
_lock = threading.Lock()


class PasskeyError(Exception):
    pass


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    if not isinstance(text, str) or len(text) > 20000:
        raise PasskeyError("bad base64")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except Exception:
        raise PasskeyError("bad base64")


# ---------- one-time challenges ----------

def new_challenge(purpose, user_id=None):
    ticket, challenge = secrets.token_urlsafe(24), secrets.token_bytes(32)
    now = time.time()
    with _lock:
        for k in [k for k, v in _challenges.items() if v[3] < now]:
            _challenges.pop(k, None)
        if len(_challenges) > 2000:
            _challenges.clear()
        _challenges[ticket] = (challenge, purpose, user_id, now + CHALLENGE_TTL)
    return ticket, challenge


def take_challenge(ticket, purpose, user_id=None):
    with _lock:
        item = _challenges.pop(ticket, None) if isinstance(ticket, str) else None
    if not item or item[3] < time.time() or item[1] != purpose or (user_id is not None and item[2] != user_id):
        raise PasskeyError(tr("The request has expired. Try again."))
    return item[0]


# ---------- a tiny CBOR (only what WebAuthn needs) ----------

def _cbor(data, i=0, depth=0):
    if depth > 16 or i >= len(data):
        raise PasskeyError("bad cbor")
    head = data[i]; i += 1
    major, info = head >> 5, head & 31
    if info < 24:
        val = info
    elif info in (24, 25, 26, 27):
        n = 1 << (info - 24)
        if i + n > len(data):
            raise PasskeyError("bad cbor")
        val = int.from_bytes(data[i:i + n], "big"); i += n
    else:
        raise PasskeyError("bad cbor")
    if major == 0:
        return val, i
    if major == 1:
        return -1 - val, i
    if major in (2, 3):
        if i + val > len(data):
            raise PasskeyError("bad cbor")
        raw = data[i:i + val]
        return (raw if major == 2 else raw.decode("utf-8")), i + val
    if major == 4:
        out = []
        for _ in range(val):
            v, i = _cbor(data, i, depth + 1); out.append(v)
        return out, i
    if major == 5:
        out = {}
        for _ in range(val):
            k, i = _cbor(data, i, depth + 1)
            v, i = _cbor(data, i, depth + 1)
            out[k] = v
        return out, i
    if major == 7:
        return {20: False, 21: True, 22: None}.get(info), i
    raise PasskeyError("bad cbor")


def _cose_to_key(cose):
    """COSE key -> (DER of the public key, algorithm). Supports ES256 (-7) and RS256 (-257): enough for Apple, Google, Windows."""
    kty, alg = cose.get(1), cose.get(3)
    if kty == 2 and alg == -7 and cose.get(-1) == 1:
        x, y = cose.get(-2), cose.get(-3)
        if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == 32 and len(y) == 32):
            raise PasskeyError("bad key")
        key = ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
    elif kty == 3 and alg == -257:
        n, e = cose.get(-1), cose.get(-2)
        if not (isinstance(n, bytes) and isinstance(e, bytes)):
            raise PasskeyError("bad key")
        key = rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big")).public_key()
    else:
        raise PasskeyError(tr("This key type is not supported."))
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return der, alg


def _client_data(raw, kind, challenge, origin):
    try:
        cd = json.loads(raw.decode("utf-8"))
    except Exception:
        raise PasskeyError("bad clientData")
    if cd.get("type") != kind:
        raise PasskeyError("bad type")
    if not secrets.compare_digest(str(cd.get("challenge", "")), b64u(challenge)):
        raise PasskeyError(tr("The request has expired. Try again."))
    if cd.get("origin") != origin:
        raise PasskeyError(tr("The key was created for another site."))
    if cd.get("crossOrigin"):
        raise PasskeyError("bad origin")


def _auth_data_head(ad, rp_id):
    if len(ad) < 37:
        raise PasskeyError("bad authData")
    if not secrets.compare_digest(ad[:32], hashlib.sha256(rp_id.encode()).digest()):
        raise PasskeyError(tr("The key was created for another site."))
    flags = ad[32]
    if not flags & 0x01:
        raise PasskeyError(tr("User presence was not confirmed."))
    if not flags & 0x04:
        raise PasskeyError(tr("You need to confirm sign-in with your face, fingerprint or device code."))
    return flags, int.from_bytes(ad[33:37], "big")


# ---------- parameters for the browser ----------

def registration_options(rp_id, rp_name, user_id, username, challenge, exclude_ids):
    return {
        "rp": {"id": rp_id, "name": rp_name},
        "user": {"id": b64u(user_handle(user_id)), "name": username, "displayName": username},
        "challenge": b64u(challenge),
        "pubKeyCredParams": [{"type": "public-key", "alg": -7}, {"type": "public-key", "alg": -257}],
        "timeout": CHALLENGE_TTL * 1000,
        "attestation": "none",
        "authenticatorSelection": {"residentKey": "required", "requireResidentKey": True, "userVerification": "required"},
        "excludeCredentials": [{"type": "public-key", "id": c} for c in exclude_ids],
    }


def login_options(rp_id, challenge, allow_ids=None):
    opts = {"rpId": rp_id, "challenge": b64u(challenge), "timeout": CHALLENGE_TTL * 1000, "userVerification": "required"}
    if allow_ids:
        opts["allowCredentials"] = [{"type": "public-key", "id": c} for c in allow_ids]
    return opts


def user_handle(user_id):
    """A permanent opaque user ID for the key (neither the login nor the database number in plain form)."""
    from . import store
    return hmac_sha256(store._pepper(), b"passkey-user:" + str(user_id).encode())[:32]


def hmac_sha256(key, msg):
    import hmac as _h
    return _h.new(key if isinstance(key, bytes) else str(key).encode(), msg, hashlib.sha256).digest()


# ---------- verification of browser responses ----------

def verify_registration(cred, challenge, origin, rp_id):
    """Returns (credential_id b64u, public_key_der, alg, sign_count)."""
    resp = cred.get("response") if isinstance(cred, dict) else None
    if not isinstance(resp, dict) or cred.get("type") != "public-key":
        raise PasskeyError("bad credential")
    _client_data(unb64u(resp.get("clientDataJSON", "")), "webauthn.create", challenge, origin)
    att, _ = _cbor(unb64u(resp.get("attestationObject", "")))
    if not isinstance(att, dict) or not isinstance(att.get("authData"), bytes):
        raise PasskeyError("bad attestation")
    ad = att["authData"]
    flags, count = _auth_data_head(ad, rp_id)
    if not flags & 0x40 or len(ad) < 55:
        raise PasskeyError("bad authData")
    n = int.from_bytes(ad[53:55], "big")
    if n < 16 or n > 1023 or len(ad) < 55 + n:
        raise PasskeyError("bad credential id")
    cred_id = ad[55:55 + n]
    cose, _ = _cbor(ad, 55 + n)
    if not isinstance(cose, dict):
        raise PasskeyError("bad key")
    der, alg = _cose_to_key(cose)
    if b64u(cred_id) != cred.get("id"):
        raise PasskeyError("bad credential id")
    return b64u(cred_id), der, alg, count


def verify_login(cred, challenge, origin, rp_id, public_key_der, alg, stored_count):
    """Verifies the signature. Returns the new signature counter."""
    resp = cred.get("response") if isinstance(cred, dict) else None
    if not isinstance(resp, dict) or cred.get("type") != "public-key":
        raise PasskeyError("bad credential")
    cdj = unb64u(resp.get("clientDataJSON", ""))
    ad = unb64u(resp.get("authenticatorData", ""))
    sig = unb64u(resp.get("signature", ""))
    _client_data(cdj, "webauthn.get", challenge, origin)
    _, count = _auth_data_head(ad, rp_id)
    signed = ad + hashlib.sha256(cdj).digest()
    key = serialization.load_der_public_key(public_key_der)
    try:
        if alg == -7:
            key.verify(sig, signed, ec.ECDSA(hashes.SHA256()))
        elif alg == -257:
            key.verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise PasskeyError("bad alg")
    except InvalidSignature:
        raise PasskeyError(tr("The key signature did not match."))
    if (count or stored_count) and count <= stored_count:        # the counter did not grow: looks like a copied key
        raise PasskeyError(tr("The key was rejected: the signature counter did not increase."))
    return count
