"""Security hardening checks as tests (production security release conditions, engineering side).

1. Security headers on *every* response: every route in the API surface, every status class
   (2xx, 401, 404, 405, 422, 429, 500, 503), and CORS preflights.
2. CORS: exact-origin allow-list, never ``*``, restricted methods and headers.
3. Rate limits on every public credential route, with a guard that fails when a new credential
   route is added without one.
4. No stack traces or exception text in error responses (production and development), no echo
   of rejected credential values in validation errors, no API docs in production.
5. The metrics the authentication alerts read are emitted.

See docs/03-security-privacy/THREAT_MODEL_2026-12.md for the threats these pin.
"""

from __future__ import annotations

import re
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.main import create_app
from taleem_core.platform import metrics as metrics_module
from taleem_core.platform.config import Environment, Settings
from taleem_core.platform.metrics import Registry, registry
from taleem_core.platform.security_headers import SECURITY_HEADERS

_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)
_ORIGIN = "https://app.taleem.example"
_MARKER = "boom-secret-detail-7f3a"


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics_module, "_REGISTRY", Registry())


def _dev_app(**overrides: Any) -> Any:
    base: dict[str, Any] = {
        "database_url": "",
        "kdf_iterations": 1_000,
        "jwt_dev_secret": _SECRET,
        "client_ip_header": "x-real-ip",
        "cors_allowed_origins_csv": _ORIGIN,
    }
    return create_app(Settings(**{**base, **overrides}))


def _prod_app() -> Any:
    return create_app(
        Settings(
            environment=Environment.PRODUCTION,
            data_kek_hex="5c" * 32,  # a real (non-development) data KEK (alembic 0035)
            jwt_signing_seed_hex="22" * 32,
            jwt_signing_kid="kid-prod",
            database_url="",  # in-memory SQLite for the harness; create_app does not re-check
            offline_signing_seed_hex="11" * 32,
            kdf_iterations=1_000,
            cors_allowed_origins_csv=_ORIGIN,
        )
    )


def _bearer(role: str, sub: str) -> dict[str, str]:
    token = sign_hs256({"sub": sub, "role": role, "exp": int(time.time()) + 3600}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


def _assert_hardened(response: Any, what: str) -> None:
    for name, value in SECURITY_HEADERS.items():
        assert name in response.headers, f"{what}: missing {name}"
        if name != "Cache-Control":  # a route may set its own cache policy
            assert response.headers[name] == value, f"{what}: {name}"
    assert response.headers.get("x-correlation-id"), f"{what}: no correlation id"


# ---------------------------------------------------------------------------- 1. headers everywhere


def _surface(app: Any) -> list[tuple[str, str]]:
    paths: dict[str, dict[str, Any]] = app.openapi()["paths"]
    out: list[tuple[str, str]] = []
    for path, operations in paths.items():
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        out.extend((method.upper(), concrete) for method in operations)
    return out


def test_every_route_answers_unauthenticated_requests_with_the_hardening_headers() -> None:
    app = _dev_app()
    client = TestClient(app)
    surface = _surface(app)
    assert len(surface) > 100  # the whole API, not a sample
    for method, path in surface:
        if path == "/v1/ops/kill-switch:engage":
            continue  # would halt the rest of the sweep (covered in test_security_headers.py)
        response = client.request(method, path, json={})
        assert response.status_code < 500, f"{method} {path} -> {response.status_code}"
        _assert_hardened(response, f"{method} {path}")


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", "/health", 200),
        ("GET", "/.well-known/jwks.json", 200),
        ("GET", "/v1/no/such/route", 404),
        ("DELETE", "/health", 405),
        ("GET", "/v1/learning/students/x/today", 401),
        ("POST", "/v1/identity/learners:signin", 422),
    ],
)
def test_each_status_class_is_hardened(method: str, path: str, expected: int) -> None:
    response = TestClient(_dev_app()).request(method, path, json={"familyCode": ""})
    assert response.status_code == expected
    _assert_hardened(response, f"{method} {path}")


def test_a_cors_preflight_is_hardened() -> None:
    response = TestClient(_dev_app()).options(
        "/v1/learning/students/x/today",
        headers={"Origin": _ORIGIN, "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    for name in ("X-Content-Type-Options", "Strict-Transport-Security"):
        assert name in response.headers


# ---------------------------------------------------------------------------- 2. CORS allow-list


def test_cors_allows_only_the_exact_configured_origin() -> None:
    client = TestClient(_prod_app())
    ok = client.get("/health", headers={"Origin": _ORIGIN})
    assert ok.headers.get("access-control-allow-origin") == _ORIGIN
    assert ok.headers.get("access-control-allow-credentials") == "true"
    assert "origin" in ok.headers.get("vary", "").lower()  # caches must key on Origin
    for origin in (
        "https://evil.example",
        "https://app.taleem.example.evil.example",
        "http://app.taleem.example",  # downgrade
        "null",
    ):
        r = client.get("/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in r.headers, origin
        pre = client.options(
            "/v1/identity/guardians:signin",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        assert pre.status_code == 400, origin
        assert "access-control-allow-origin" not in pre.headers, origin


def test_cors_restricts_methods_and_headers() -> None:
    client = TestClient(_prod_app())
    pre = client.options(
        "/v1/identity/guardians:signin",
        # DELETE/PUT/PATCH are allowed for the Studio's draft edits; anything else is refused.
        headers={"Origin": _ORIGIN, "Access-Control-Request-Method": "TRACE"},
    )
    assert pre.status_code == 400
    pre = client.options(
        "/v1/identity/guardians:signin",
        headers={
            "Origin": _ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-forwarded-for",
        },
    )
    assert pre.status_code == 400
    good = client.options(
        "/v1/identity/guardians:signin",
        headers={
            "Origin": _ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert good.status_code == 200
    assert good.headers["access-control-allow-origin"] == _ORIGIN
    assert "*" not in good.headers.get("access-control-allow-methods", "")


# ---------------------------------------------------------------------------- 3. auth rate limits

# Every public route that accepts or issues a credential, with a body that passes validation (so
# the request reaches the limiter) and the number of attempts after which it must refuse.
_CREDENTIAL_ROUTES: dict[str, tuple[dict[str, Any], int, bool]] = {
    # path: (body, attempts that must be allowed before a 429, needs a guardian bearer)
    "/v1/identity/guardians": (
        {"email": "a@example.com", "passphrase": "pp-long-enough-1", "displayName": "A"},
        10,
        False,
    ),
    "/v1/identity/guardians:signin": (
        {"email": "a@example.com", "passphrase": "wrong"},
        10,
        False,
    ),
    "/v1/identity/guardians:recover": (
        {"email": "a@example.com", "code": "NOPE-NOPE", "newPassphrase": "pp-long-enough-2"},
        5,
        False,
    ),
    "/v1/identity/learners:roster": ({"familyCode": "ABCD1234"}, 20, False),
    "/v1/identity/learners:signin": (
        {"familyCode": "ABCD1234", "displayName": "Child", "pin": "0000"},
        10,
        False,
    ),
    "/v1/identity/sessions:refresh": ({"refreshToken": "not-a-token"}, 10, False),
    "/v1/identity/guardians/me/recovery-codes": ({"passphrase": "wrong"}, 10, True),
    "/v1/identity/staff:signin": ({"email": "s@example.com", "passphrase": "wrong"}, 10, False),
    "/v1/school/teachers:signin": ({"email": "t@example.com", "passphrase": "wrong"}, 10, False),
}

_CREDENTIAL_PATH = re.compile(r"(:signin|:recover|:roster|:refresh)$|/recovery-codes$")


def test_every_public_credential_route_is_in_the_rate_limit_table() -> None:
    """Adding a sign-in, recovery or token route without a limit (and a row here) fails."""
    paths = _dev_app().openapi()["paths"]
    credential = {
        path
        for path, ops in paths.items()
        if "post" in ops and (_CREDENTIAL_PATH.search(path) or path == "/v1/identity/guardians")
    }
    assert credential == set(_CREDENTIAL_ROUTES)


@pytest.mark.parametrize("path", sorted(_CREDENTIAL_ROUTES))
def test_credential_routes_are_rate_limited_per_client(path: str) -> None:
    body, allowed, needs_bearer = _CREDENTIAL_ROUTES[path]
    client = TestClient(_dev_app())
    headers = {"X-Real-IP": "203.0.113.50"}
    if needs_bearer:
        headers.update(_bearer("guardian", "gdn_ratelimit"))
    statuses = [client.post(path, json=body, headers=headers).status_code for _ in range(allowed)]
    assert 429 not in statuses, (path, statuses)
    refused = client.post(path, json=body, headers=headers)
    assert refused.status_code == 429, (path, refused.status_code)
    assert refused.json()["code"] == "RATE_LIMITED"
    _assert_hardened(refused, path)
    # Another client is unaffected (no platform-wide lockout an attacker could trigger). Recovery
    # is also limited per *account*, so the other client asks about another account.
    other = {**headers, "X-Real-IP": "198.51.100.60"}
    other_body = {**body, "email": "b@example.com"} if "email" in body else body
    assert client.post(path, json=other_body, headers=other).status_code != 429
    assert (
        registry().counter_value(
            "taleem_problem_responses_total", status="429", code="RATE_LIMITED"
        )
        >= 1
    )


# ---------------------------------------------------------------------------- 4. error disclosure


@pytest.mark.parametrize("production", [True, False], ids=["production", "development"])
def test_unhandled_errors_never_leak_a_stack_trace(production: bool) -> None:
    app = _prod_app() if production else _dev_app()

    @app.get("/boom-for-hardening")
    def boom() -> None:
        raise RuntimeError(f"{_MARKER} at /srv/app/secret_path.py with learner stu_123")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/boom-for-hardening", headers={"X-Correlation-Id": "corr-500-test"})
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    text = response.text
    for leak in (_MARKER, "Traceback", 'File "', "RuntimeError", "secret_path", "stu_123"):
        assert leak not in text, leak
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR" and body["status"] == 500
    assert body["traceId"] == "corr-500-test"  # the support handle, not the cause
    _assert_hardened(response, "500")
    assert registry().counter_value("taleem_errors_total", kind="server") == 1


def test_validation_errors_do_not_echo_rejected_credentials() -> None:
    client = TestClient(_prod_app())
    secret_pin = "9876543"  # noqa: S105 (test fixture; too long, so validation rejects it)
    r = client.post(
        "/v1/identity/learners:signin",
        json={"familyCode": "ABCD1234", "displayName": "Child", "pin": secret_pin},
    )
    assert r.status_code == 422
    assert secret_pin not in r.text
    assert r.json()["detail"][0]["loc"] == ["body", "pin"]
    passphrase = "x" * 2000  # over the 1024 limit
    r = client.post(
        "/v1/identity/staff:signin", json={"email": "s@example.com", "passphrase": passphrase}
    )
    assert r.status_code == 422 and passphrase not in r.text


def test_production_publishes_no_api_description() -> None:
    client = TestClient(_prod_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


def test_auth_failures_and_errors_carry_no_internal_detail() -> None:
    client = TestClient(_prod_app())
    r = client.get("/v1/learning/students/x/today", headers={"Authorization": "Bearer not.a.token"})
    assert r.status_code == 401
    assert set(r.json()) <= {"type", "title", "status", "code", "detail", "instance", "traceId"}
    assert "Traceback" not in r.text


# ---------------------------------------------------------------------------- 5. alert metrics


def test_auth_failures_are_counted_for_the_auth_alerts() -> None:
    client = TestClient(_dev_app())
    client.get("/v1/learning/students/x/today")  # no token
    client.get("/v1/learning/students/x/today", headers={"Authorization": "Bearer x.y.z"})
    assert (
        registry().counter_value(
            "taleem_problem_responses_total", status="401", code="UNAUTHORIZED"
        )
        == 2
    )
