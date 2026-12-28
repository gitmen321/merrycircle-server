import json
import secrets
import time
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt, jwt
from google.auth.exceptions import TransportError

from app.auth import google
from app.core.errors import DomainError

CLIENT = "synthetic-web.apps.googleusercontent.com"


@pytest.fixture(scope="module")
def signing_material():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return crypt.RSASigner.from_string(private, key_id="fixture-key"), public


def credential(signer, **changes):
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT,
        "sub": "synthetic-google-subject",
        "iat": now,
        "exp": now + 300,
        "email": "synthetic-user@gmail.com",
        "email_verified": True,
        "nonce": secrets.token_urlsafe(32),
        "name": "Synthetic Google User",
        **changes,
    }
    return jwt.encode(signer, claims).decode()


def test_real_signature_and_identity_claims_are_verified(monkeypatch, signing_material):
    signer, public = signing_material
    monkeypatch.setattr(
        google,
        "_request",
        lambda *a, **kw: SimpleNamespace(status=200, data=json.dumps({"fixture-key": public}).encode()),
    )
    profile = google._verify(credential(signer), CLIENT)
    assert profile.subject == "synthetic-google-subject" and profile.authoritative_email
    assert not google._verify(
        credential(signer, email="synthetic-user@example.com"), CLIENT
    ).authoritative_email


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "another-app.apps.googleusercontent.com"},
        {"iss": "https://attacker.invalid"},
        {"exp": 1},
        {"iat": 4102444800},
        {"azp": "another-app"},
        {"email_verified": False},
        {"nonce": "wrong"},
        {"sub": ""},
    ],
)
def test_invalid_claims_fail_closed(monkeypatch, signing_material, changes):
    signer, public = signing_material
    monkeypatch.setattr(
        google,
        "_request",
        lambda *a, **kw: SimpleNamespace(status=200, data=json.dumps({"fixture-key": public}).encode()),
    )
    with pytest.raises(DomainError) as exc:
        google._verify(credential(signer, **changes), CLIENT)
    assert exc.value.status == 401


def test_tampered_and_unsigned_tokens_are_rejected(monkeypatch, signing_material):
    signer, public = signing_material
    monkeypatch.setattr(
        google,
        "_request",
        lambda *a, **kw: SimpleNamespace(status=200, data=json.dumps({"fixture-key": public}).encode()),
    )
    head, body, signature = credential(signer).split(".")
    for value in [
        "not-a-token",
        head + "." + body + ".",
        head + "." + body + "." + ("A" if signature[0] != "A" else "B") + signature[1:],
    ]:
        with pytest.raises(DomainError):
            google._verify(value, CLIENT)


def test_google_network_outage_has_safe_error(monkeypatch):
    def fail(*a, **kw):
        raise TransportError("private transport details")

    monkeypatch.setattr(google, "_request", fail)
    with pytest.raises(DomainError) as exc:
        google._verify("synthetic-proof", CLIENT)
    assert exc.value.status == 503 and "private" not in exc.value.message
