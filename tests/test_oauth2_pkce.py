import base64
import hashlib
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
from authlib.integrations.base_client.errors import MismatchingStateError
from authlib.integrations.httpx_client import AsyncOAuth2Client
from starlette.requests import Request


REPO_ROOT = Path(__file__).resolve().parents[1]
OAUTH2_DIR = REPO_ROOT / "rootfs/usr/share/grafana/oauth2"
MAIN_PATH = OAUTH2_DIR / "main.py"
CLIENT_ID = "grafana-test-client"
CLIENT_SECRET = "grafana-test-secret"
ISSUER_URL = "https://passport.example.test"
DISCOVERY_URL = f"{ISSUER_URL}/.well-known/openid-configuration"
AUTHORIZATION_URL = f"{ISSUER_URL}/oauth/authorize"
TOKEN_URL = f"{ISSUER_URL}/oauth/token"
USERINFO_URL = f"{ISSUER_URL}/oauth/userinfo"
AUTHORIZATION_CODE = "test-authorization-code"


class MemoryValkey:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete(self, key):
        self.values.pop(key, None)

    async def aclose(self):
        pass


async def state_changed(token, userinfo):
    return False


async def get_token():
    return "test-datasource-token"


def load_main():
    valkey = MemoryValkey()

    async def get_valkey_client():
        return valkey

    hook = types.ModuleType("hook")
    hook.state_changed = state_changed
    hook.startup_hooks = []
    hook.login_hooks = []
    hook.destroy_hooks = []

    settings = types.ModuleType("settings")
    settings.settings = SimpleNamespace(
        get_valkey_client=get_valkey_client,
        session_ttl_fallback_seconds=3600,
    )

    credentials = types.ModuleType("credentials")
    credentials.get_token = get_token

    argv = [
        "main.py",
        "--client-id", CLIENT_ID,
        "--client-secret", CLIENT_SECRET,
        "--oidc-issuer-url", ISSUER_URL,
        "--cookie-secret", "test-cookie-secret",
    ]
    runtime_modules = {
        "hook": hook,
        "settings": settings,
        "credentials": credentials,
    }
    spec = importlib.util.spec_from_file_location("grafana_oauth2_main", MAIN_PATH)
    module = importlib.util.module_from_spec(spec)
    with (
        patch.object(sys, "argv", argv),
        patch.object(sys, "path", [str(OAUTH2_DIR), *sys.path]),
        patch.dict(sys.modules, runtime_modules),
    ):
        spec.loader.exec_module(module)
    return module, valkey


MAIN, VALKEY = load_main()


def make_request(path, query, session):
    query_string = urlencode(query).encode("ascii")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string,
        "root_path": "",
        "headers": [(b"host", b"testserver")],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "app": MAIN.app,
        "router": MAIN.app.router,
        "session": session,
    }
    return Request(scope)


class OAuth2PKCETests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        VALKEY.values.clear()

    def provider_transport(self, provider_requests):
        def provider_http(request):
            provider_requests.append(request)
            url = str(request.url)
            if url == DISCOVERY_URL:
                return httpx.Response(200, json={
                    "issuer": ISSUER_URL,
                    "authorization_endpoint": AUTHORIZATION_URL,
                    "token_endpoint": TOKEN_URL,
                    "userinfo_endpoint": USERINFO_URL,
                    "token_endpoint_auth_methods_supported": ["client_secret_basic"],
                })
            if url == TOKEN_URL:
                return httpx.Response(200, json={
                    "access_token": "test-access-token",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                })
            if url == USERINFO_URL:
                return httpx.Response(200, json={
                    "sub": "test-user-id",
                    "preferred_username": "test-user",
                    "email": "test-user@example.test",
                })
            raise AssertionError(f"Unexpected provider request: {request.method} {url}")

        return httpx.MockTransport(provider_http)

    def patch_provider(self, transport):
        original_client_init = AsyncOAuth2Client.__init__

        def client_init_with_mock_transport(client, *args, **kwargs):
            kwargs["transport"] = transport
            original_client_init(client, *args, **kwargs)

        return patch.object(
            AsyncOAuth2Client, "__init__", new=client_init_with_mock_transport
        )

    async def begin(self, session):
        request = make_request("/oauth2/sign_in", {"redirect": "/after/login"}, session)
        response = await MAIN.oauth2_sign_in(request)
        self.assertEqual(302, response.status_code)
        authorization_url = urlparse(response.headers["location"])
        self.assertEqual(AUTHORIZATION_URL, authorization_url.geturl().split("?", 1)[0])
        return parse_qs(authorization_url.query, keep_blank_values=True)

    async def callback(self, session, state):
        request = make_request(
            "/oauth2/callback",
            {"code": AUTHORIZATION_CODE, "state": state},
            session,
        )
        return await MAIN.oauth2_callback(request)

    def token_requests(self, provider_requests):
        return [request for request in provider_requests if str(request.url) == TOKEN_URL]

    async def test_authorization_code_round_trip_uses_s256_pkce(self):
        provider_requests = []
        transport = self.provider_transport(provider_requests)
        session = {}

        with self.patch_provider(transport):
            authorization_query = await self.begin(session)
            self.assertIn("code_challenge", authorization_query)
            challenge = authorization_query["code_challenge"][0]
            self.assertTrue(challenge)
            self.assertEqual(["S256"], authorization_query["code_challenge_method"])
            self.assertNotIn("code_verifier", authorization_query)

            state = authorization_query["state"][0]
            self.assertTrue(state)
            redirect_uri = authorization_query["redirect_uri"][0]
            callback_response = await self.callback(session, state)

            self.assertEqual(307, callback_response.status_code)
            self.assertEqual("/", callback_response.headers["location"])

            token_requests = self.token_requests(provider_requests)
            self.assertEqual(1, len(token_requests))
            token_request = token_requests[0]
            self.assertEqual("POST", token_request.method)
            token_body = parse_qs(
                token_request.content.decode("ascii"), keep_blank_values=True
            )
            self.assertEqual(["authorization_code"], token_body["grant_type"])
            self.assertEqual([AUTHORIZATION_CODE], token_body["code"])
            self.assertEqual([redirect_uri], token_body["redirect_uri"])
            verifier = token_body["code_verifier"][0]
            self.assertTrue(verifier)
            expected_challenge = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode("ascii")).digest()
            ).decode("ascii").rstrip("=")
            self.assertEqual(expected_challenge, challenge)

            expected_basic = base64.b64encode(
                f"{CLIENT_ID}:{CLIENT_SECRET}".encode("ascii")
            ).decode("ascii")
            self.assertEqual(f"Basic {expected_basic}", token_request.headers["Authorization"])
            self.assertNotIn("client_secret", token_body)

            session_values = list(VALKEY.values.values())
            self.assertEqual(1, len(session_values))
            saved_session = json.loads(session_values[0])
            self.assertEqual("test-user", saved_session["user"]["preferred_username"])

            with self.assertRaises(MismatchingStateError):
                await self.callback(session, state)

            self.assertEqual(1, len(self.token_requests(provider_requests)))
            self.assertEqual(1, len(VALKEY.values))

    async def test_callback_with_empty_session_is_rejected_without_side_effects(self):
        provider_requests = []
        transport = self.provider_transport(provider_requests)
        session = {}

        with self.patch_provider(transport):
            with self.assertRaises(MismatchingStateError):
                await self.callback(session, "state-from-another-flow")

        self.assertEqual([], self.token_requests(provider_requests))
        self.assertNotIn("sid", session)
        self.assertEqual({}, VALKEY.values)

    async def test_callback_from_different_browser_session_is_rejected(self):
        provider_requests = []
        transport = self.provider_transport(provider_requests)
        original_browser = {}
        different_browser = {}

        with self.patch_provider(transport):
            authorization_query = await self.begin(original_browser)
            state = authorization_query["state"][0]
            with self.assertRaises(MismatchingStateError):
                await self.callback(different_browser, state)

        self.assertEqual([], self.token_requests(provider_requests))
        self.assertNotIn("sid", different_browser)
        self.assertEqual({}, VALKEY.values)


if __name__ == "__main__":
    unittest.main()
