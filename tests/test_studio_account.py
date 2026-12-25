"""Offline profile boundary checks. Database and cross-account journeys run separately."""

import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

from fastapi import FastAPI, HTTPException, Request

from backend.auth.models import AuthServiceError
from backend.auth.store import PostgresAuthStore
from backend.local_product_facade_app import _service_error, app
from backend.product_facade.studio_account import mount_profile


class StudioAccountTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Mock(spec=PostgresAuthStore)
        self.writer = Mock()
        self.host = FastAPI()
        mount_profile(self.host, self.store, "session", self.writer, _service_error)
        self.path = "/product-api/v2/profile"
        self.endpoint, = (route.endpoint for route in self.host.routes if route.path == self.path)
        self.body = {"display_name": "  Ａlex   小白 ", "expected_display_name": "Original"}

    async def send(self, body, media=b"application/json", query=b""):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()

        async def receive():
            return {"type": "http.request", "body": data}

        request = Request({"type": "http", "path": self.path, "query_string": query,
                           "headers": [(b"content-type", media)]}, receive)
        return await self.endpoint(request, "session-cookie", "csrf")

    async def test_studio_only_current_user_and_normalization(self):
        self.assertNotIn(self.path, {route.path for route in app.routes})
        self.store.update_display_name.return_value = "Alex 小白"
        answer = await self.send(self.body, b"application/json; charset=utf-8")
        self.assertEqual(answer, {"display_name": "Alex 小白"})
        self.writer.assert_called_once_with("session-cookie", "csrf")
        self.store.update_display_name.assert_called_once_with(
            self.writer.return_value, "csrf", "Original", "Alex 小白"
        )

    async def test_invalid_edits_fail_closed_without_echo(self):
        for invalid in (None, 5, [], {}, "", " ", "A" * 81, "ﬃ" * 27, "\x00A", "\ud800"):
            with self.subTest(value=repr(invalid)), self.assertRaises(HTTPException) as ctx:
                await self.send(dict(self.body, display_name=invalid))
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (422, "profile_invalid"))
        for args in [
            (self.body, b"text/plain"), (self.body, b"application/json", b"account=other"),
            (dict(self.body, user_id="foreign"),), (dict(self.body, account="replacement"),),
            ({"display_name": "New"},), (None,), ([self.body],), (b"\xff",), (b" " * 4097,),
            (b'{"display_name":"A","display_name":"B","expected_display_name":"Original"}',),
        ]:
            with self.assertRaises(HTTPException) as ctx:
                await self.send(*args)
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (422, "profile_invalid"))
        self.store.update_display_name.assert_not_called()

    async def test_denied_or_conflicting_write_never_retries(self):
        self.writer.side_effect = HTTPException(403, "forbidden")
        with self.assertRaises(HTTPException) as ctx:
            await self.send(self.body)
        self.assertEqual(ctx.exception.status_code, 403)
        self.store.update_display_name.assert_not_called()
        self.writer.side_effect = None
        self.store.update_display_name.side_effect = [None, AuthServiceError("auth_required"),
                                                     AuthServiceError("auth_csrf_invalid")]
        for status in (409, 401, 403):
            with self.assertRaises(HTTPException) as ctx:
                await self.send(self.body)
            self.assertEqual(ctx.exception.status_code, status)
        self.assertEqual(self.store.update_display_name.call_count, 3)
