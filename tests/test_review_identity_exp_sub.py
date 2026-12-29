# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Review findings: identity adapters must require exp and sub and reuse one JWKS client."""
from __future__ import annotations

import time

import pytest

jwt = pytest.importorskip("jwt")
pytest.importorskip("cryptography")

from remora.adapters.identity.jwt import JWTAdapter  # noqa: E402

KEY = "k" * 32


def test_jwt_without_exp_is_rejected():
    tok = jwt.encode({"sub": "u", "roles": ["admin"]}, KEY, algorithm="HS256")
    assert JWTAdapter(KEY).validate(tok) is None


def test_jwt_without_sub_is_rejected():
    tok = jwt.encode({"exp": int(time.time()) + 60, "roles": ["admin"]}, KEY, algorithm="HS256")
    assert JWTAdapter(KEY).validate(tok) is None


def test_jwt_with_exp_and_sub_is_accepted():
    tok = jwt.encode(
        {"sub": "u", "exp": int(time.time()) + 60, "roles": ["a"]}, KEY, algorithm="HS256"
    )
    ident = JWTAdapter(KEY).validate(tok)
    assert ident is not None and ident.subject == "u"


@pytest.mark.parametrize("which", ["keycloak", "entra"])
def test_idp_adapters_require_exp_sub_and_cache_jwks_client(monkeypatch, which):
    from cryptography.hazmat.primitives.asymmetric import rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    built: list[str] = []

    class FakeClient:
        def __init__(self, url, *a, **k):
            built.append(url)

        def get_signing_key_from_jwt(self, token):
            class K:
                key = private.public_key()

            return K()

    monkeypatch.setattr("jwt.PyJWKClient", FakeClient)
    if which == "keycloak":
        from remora.adapters.identity.keycloak import KeycloakAdapter

        a = KeycloakAdapter("https://kc.invalid", "r", "cid")
    else:
        from remora.adapters.identity.entra import EntraIDAdapter

        a = EntraIDAdapter("tid", "cid")
    base = {"aud": "cid", "iss": a._issuer}

    def enc(extra):
        return jwt.encode({**base, **extra}, private, algorithm="RS256")

    exp = int(time.time()) + 60
    assert a.validate(enc({"sub": "u"})) is None  # no exp
    assert a.validate(enc({"exp": exp})) is None  # no sub
    ok = a.validate(enc({"sub": "u", "exp": exp}))
    assert ok is not None and ok.subject == "u"
    assert len(built) == 1, built


# -- claims of the wrong type ------------------------------------------------


@pytest.fixture(params=["jwt", "keycloak", "entra"])
def issue(request, monkeypatch):
    """(claims) -> the identity the adapter makes of a well-signed token."""
    exp = int(time.time()) + 60
    if request.param == "jwt":
        return lambda roles, **claims: JWTAdapter(KEY).validate(jwt.encode(
            {"sub": "u", "exp": exp, "roles": roles, **claims}, KEY, algorithm="HS256"))
    from cryptography.hazmat.primitives.asymmetric import rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Client:
        def __init__(self, url):
            pass

        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": private.public_key()})()

    monkeypatch.setattr("jwt.PyJWKClient", Client)
    if request.param == "keycloak":
        from remora.adapters.identity.keycloak import KeycloakAdapter

        adapter = KeycloakAdapter("https://kc.invalid", "r", "cid")
    else:
        from remora.adapters.identity.entra import EntraIDAdapter

        adapter = EntraIDAdapter("tid", "cid")

    def validate(roles, **claims):
        held = {"realm_access": {"roles": roles}} if request.param == "keycloak" else {
            "roles": roles}
        return adapter.validate(jwt.encode(
            {"sub": "u", "exp": exp, "aud": "cid", "iss": adapter._issuer, **held, **claims},
            private, algorithm="RS256"))

    return validate


@pytest.mark.parametrize("roles", [7, True, {"admin": 1}, ["ok", 7], ["ok", None], [["admin"]]])
def test_roles_that_are_not_names_refuse_the_token(issue, roles):
    assert issue(roles) is None


def test_null_roles_are_no_roles(issue):
    identity = issue(None)
    assert identity is not None and identity.roles == ()


def test_a_null_claim_is_absent_not_the_text_none(issue):
    """Two tokens with a null tenant were both of tenant "None"."""
    from remora.adapters.identity import AccessContext

    identity = issue(["ops"], tid=None, tenant_id="acme", clearance=None)
    assert identity is not None and "tid" not in identity.claims
    context = AccessContext.from_identity(identity)
    assert (context.tenant_id, context.clearance_level) == ("acme", "public")
