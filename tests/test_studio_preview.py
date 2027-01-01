"""Offline checks of the disposable PG17 launch contract. Never contact a service."""
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
import csv
from decimal import Decimal
from io import StringIO
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from scripts import studio_preview as preview


class PreviewGateTests(TestCase):
    def setUp(self):
        self.events = []
        self.profile = object()

        @contextmanager
        def isolated():
            self.events.append("enter")
            try:
                yield self.profile
            finally:
                self.events.append("cleanup")

        self.probe = self.enterContext(patch.object(preview.probe, "check",
                                                   side_effect=lambda: self.events.append("check")))
        self.free = self.enterContext(patch.object(preview.sync.state, "free",
                                                  side_effect=lambda port: self.events.append(port)))
        self.create = self.enterContext(patch.object(preview.sync, "disposable", side_effect=isolated))

        def step(name):
            def run(profile):
                self.assertIs(profile, self.profile)
                self.events.append(name)
            return run

        self.database = self.enterContext(patch.object(preview, "database", side_effect=step("database")))
        self.sync = self.enterContext(patch.object(preview.sync, "exercise", side_effect=step("projects")))
        self.login = self.enterContext(patch.object(preview, "check_login", side_effect=step("login")))
        self.serve = self.enterContext(patch.object(preview, "preview", side_effect=step("serve")))

    def invoke(self, *args, status):
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            actual = preview.main(list(args))
        self.assertEqual(actual, status)
        self.assertNotIn("private-diagnostic", stream.getvalue())
        return stream.getvalue()

    def test_denied_docker_creates_nothing(self):
        self.probe.side_effect = preview.probe.Blocked("daemon: permission denied")
        self.assertIn("BLOCKED", self.invoke("--serve", status=1))
        self.free.assert_not_called()
        self.create.assert_not_called()
        self.serve.assert_not_called()

    def test_occupied_port_is_not_replaced(self):
        self.free.side_effect = OSError("private-diagnostic")
        self.assertIn("FAILED", self.invoke("--serve", status=1))
        self.free.assert_called_once_with(18847)
        self.create.assert_not_called()
        self.serve.assert_not_called()

    def test_registration_preview_is_local_and_brevo_fails_closed_before_docker(self):
        from backend.local_tables import brevo_delivery as api
        with patch.object(api, "load_config", side_effect=api.BrevoConfigError()) as load:
            self.invoke("--registration-preview", "--serve", status=0)
            self.free.assert_called_once_with(18852)
            load.assert_not_called()
            self.assertIn("BLOCKED", self.invoke("--brevo-preview", "--serve", status=1))
            load.assert_called_once_with()
            self.free.assert_called_once_with(18852)

    def test_decision_preview_uses_only_its_local_inbox_and_fixed_port(self):
        def inspect(profile):
            self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18854")
            self.assertEqual(preview.sync.Browser.port, 18854)
            self.assertEqual(preview.sync.PORT, 18854)

        self.serve.side_effect = inspect
        with patch("backend.local_tables.brevo_delivery.load_config") as load:
            self.invoke("--decision-preview", "--serve", status=0)
            self.free.assert_called_once_with(18854)
            self.free.side_effect = OSError("occupied")
            self.invoke("--decision-preview", "--serve", status=1)
            self.serve.assert_called_once_with(self.profile)
            self.create.assert_called_once()
            load.assert_not_called()
        self.assertEqual(preview.sync.PORT, 18847)
        self.assertEqual(preview.sync.Browser.port, 18847)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
            preview.main(["--decision-preview", "--brevo-preview", "--serve"])
        self.assertEqual(exc.exception.code, 2)

    def test_product_inquiry_uses_separate_port_and_cleans_up_on_failure(self):
        from scripts import verify_product_inquiry as inquiry

        def inspect(profile):
            self.assertIs(profile, self.profile)
            self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18855")
            self.assertEqual(preview.sync.Browser.port, 18855)
            self.assertEqual(preview.sync.PORT, 18855)
            raise RuntimeError("private-diagnostic")

        with patch.object(inquiry, "exercise", side_effect=inspect) as verify, redirect_stdout(StringIO()) as log:
            self.assertEqual(inquiry.main(), 1)
            self.assertEqual(self.events, ["check", 18855, "enter", "database", "cleanup"])
            self.assertIn("RuntimeError", log.getvalue())
            self.assertNotIn("private-diagnostic", log.getvalue())
            self.free.side_effect = OSError("occupied")
            self.assertEqual(inquiry.main(), 1)
            verify.assert_called_once_with(self.profile)
            self.create.assert_called_once()
            self.serve.assert_not_called()
        self.assertEqual(preview.sync.PORT, 18847)
        self.assertEqual(preview.sync.Browser.port, 18847)

    def test_mail_preview_has_its_own_fixed_port_and_never_replaces_an_occupied_server(self):
        def inspect(profile):
            self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18851")
            self.assertEqual(preview.sync.Browser.port, 18851)
        self.serve.side_effect = inspect
        self.invoke("--mail-preview", "--serve", status=0)
        self.free.assert_called_once_with(18851)
        self.free.side_effect = OSError("occupied")
        self.invoke("--mail-preview", "--serve", status=1)
        self.serve.assert_called_once()
        self.assertEqual(preview.sync.PORT, 18847)

    def test_secondary_preview_uses_a_separate_fixed_port_and_restores_context(self):
        def inspect(profile):
            self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18848")
            self.assertEqual(preview.sync.Browser.port, 18848)
            self.assertEqual(profile, self.profile)
        self.serve.side_effect = inspect
        self.invoke("--secondary", "--serve", status=0)
        self.free.assert_called_once_with(18848)
        self.assertEqual(self.events, ["check", 18848, "enter", "database", "projects", "login", "cleanup"])
        self.serve.assert_called_once()
        self.assertEqual(preview.sync.PORT, 18847)
        self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18847")
        self.free.side_effect = OSError("private-diagnostic")
        self.invoke("--secondary", "--serve", status=1)
        self.serve.assert_called_once()
        self.assertEqual(preview.sync.PORT, 18847)

    def test_import_preview_uses_only_18849_and_restores_context_on_interrupt(self):
        def check(port):
            for client, origin in ((preview.sync.PORT, preview.sync.ORIGIN),
                                   (preview.sync.Browser.port, preview.sync.Browser.origin)):
                self.assertEqual((client, origin), (port, f"http://127.0.0.1:{port}"))

        def interrupt(profile):
            self.assertIs(profile, self.profile)
            check(18849)
            raise KeyboardInterrupt

        self.serve.side_effect = interrupt
        self.invoke("--import-preview", "--serve", status=130)
        self.free.assert_called_once_with(18849)
        self.assertEqual(self.events, ["check", 18849, "enter", "database", "projects", "login", "cleanup"])
        check(18847)

    def test_occupied_import_preview_never_falls_back(self):
        self.free.side_effect = OSError("private-diagnostic")
        self.assertIn("FAILED", self.invoke("--import-preview", "--serve", status=1))
        self.free.assert_called_once_with(18849)
        self.create.assert_not_called()
        self.serve.assert_not_called()
        self.assertEqual(preview.sync.PORT, 18847)
        self.assertEqual(preview.sync.Browser.origin, "http://127.0.0.1:18847")

    def test_import_preview_rejects_conflicting_mode_or_custom_port_before_preflight(self):
        for options in (["--secondary"], ["--port", "8846"], ["--import-preview=8846"]):
            with self.subTest(options=options), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                preview.main(["--import-preview", "--serve", *options])
            self.assertEqual(exc.exception.code, 2)
        self.probe.assert_not_called()
        self.free.assert_not_called()
        self.create.assert_not_called()

    def test_gate_failures_prevent_serving_and_do_not_echo_diagnostics(self):
        for stage in (self.database, self.sync, self.login):
            with self.subTest(stage=stage):
                self.events.clear()
                action = stage.side_effect
                stage.side_effect = AssertionError("private-diagnostic")
                message = self.invoke("--serve", status=1)
                stage.side_effect = action
                self.assertIn("FAILED", message)
                self.assertNotIn("READY", message)
                self.assertEqual(self.events[-1], "cleanup")
                self.serve.assert_not_called()

    def test_default_verifies_then_disposes_without_serving(self):
        self.invoke(status=0)
        self.assertEqual(self.events, ["check", 18847, "enter", "database", "projects", "login", "cleanup"])

    def test_serve_only_after_acceptance_and_dispose_on_interrupt(self):
        self.serve.side_effect = KeyboardInterrupt
        self.invoke("--serve", status=130)
        self.serve.assert_called_once_with(self.profile)
        self.assertEqual(self.events, ["check", 18847, "enter", "database", "projects", "login", "cleanup"])

    def test_cleanup_error_is_not_reported_as_success(self):
        @contextmanager
        def broken():
            yield self.profile
            raise RuntimeError("private-diagnostic")

        self.create.side_effect = broken
        message = self.invoke(status=1)
        self.assertIn("cleanup", message)
        self.assertNotIn("PASS disposable", message)


class DatabaseContractTests(TestCase):
    def setUp(self):
        state = preview.sync.state
        self.info = SimpleNamespace(server_version=170012, user=state.ROLE, dbname="synthetic")
        self.vector = [("0.8.7",)]
        self.roles = (False, False, False)
        self.applied = [(name, digest) for name, _, digest in state.migration_files(state.ROOT / "migrations")]
        self.conn = SimpleNamespace(info=self.info, execute=self.query)
        self.profile = SimpleNamespace(root=object(), origin=preview.sync.ORIGIN, container="synthetic-id",
                                       database="synthetic", connections=lambda: nullcontext(self.conn))
        self.enterContext(patch.object(state.StudioProfile, "load", return_value=self.profile))
        self.container = self.enterContext(patch.object(state, "check_container", return_value="running"))
        self.docker = self.enterContext(patch.object(state, "docker", return_value=preview.probe.image_pin()))

    def query(self, sql):
        if "pg_extension" in sql:
            return SimpleNamespace(fetchall=lambda: self.vector)
        if "pg_roles" in sql:
            return SimpleNamespace(fetchone=lambda: self.roles)
        if "app_migrations.applied" in sql:
            return SimpleNamespace(fetchall=lambda: self.applied)
        if "pg_postmaster_start_time()" in sql:
            return SimpleNamespace(fetchone=lambda: (30,))
        self.fail("Unexpected verification query")

    def test_only_pinned_runtime_and_checked_project_migrations(self):
        self.assertTrue(self.applied)
        self.assertEqual(preview.database(self.profile), 30)
        self.docker.assert_called_once_with("inspect", "--type=container", "--format",
                                            "{{.Config.Image}}", self.profile.container)
        self.docker.return_value = "untested-image"
        with self.assertRaises(AssertionError):
            preview.database(self.profile)
        self.docker.reset_mock()
        self.container.return_value = "exited"
        with self.assertRaises(AssertionError):
            preview.database(self.profile)
        self.docker.assert_not_called()

    def test_wrong_server_database_or_user_is_refused(self):
        for key, value in (("server_version", 160012), ("server_version", 180000),
                           ("user", "postgres"), ("dbname", "other")):
            with self.subTest(key=key, value=value), patch.object(self.info, key, value):
                with self.assertRaises(AssertionError):
                    preview.database(self.profile)

    def test_import_database_requires_exact_loopback_origin_and_fixed_port(self):
        for port in (18849, 18854, 18855, 8846, 18850, 18856, 18857, 18858):
            origin = f"http://127.0.0.1:{port}"
            with self.subTest(port=port), patch.multiple(preview.sync, PORT=port, ORIGIN=origin):
                with self.assertRaises(AssertionError):
                    preview.database(self.profile)
                with patch.object(self.profile, "origin", origin):
                    if port in (18849, 18854, 18855):
                        self.assertEqual(preview.database(self.profile), 30)
                    else:
                        with self.assertRaises(AssertionError):
                            preview.database(self.profile)
        self.assertEqual(self.container.call_count, 3)

    def test_wrong_extension_privilege_or_migration_is_refused(self):
        for key, value in (("vector", []), ("vector", [("0.8.6",)]),
                           ("roles", (True, False, False)), ("roles", (False, True, False)),
                           ("roles", (False, False, True)), ("applied", self.applied[:-1]),
                           ("applied", [(self.applied[0][0], "wrong"), *self.applied[1:]])):
            with self.subTest(key=key, value=value), patch.object(self, key, value):
                with self.assertRaises(AssertionError):
                    preview.database(self.profile)


class SessionContractTests(TestCase):
    def setUp(self):
        self.profile = SimpleNamespace(cookie="synthetic", container="disposable-test")
        self.web = self.enterContext(patch.object(preview.sync, "web", side_effect=lambda p: nullcontext()))
        self.enterContext(patch.object(preview, "assets"))
        self.http = self.enterContext(patch.object(preview, "read_http", return_value=b""))
        self.database = self.enterContext(patch.object(preview, "database", side_effect=[10, 11]))
        self.docker = self.enterContext(patch.object(preview.sync.state, "docker"))
        self.wait = self.enterContext(patch.object(preview.sync.state, "wait_database"))
        self.enterContext(patch.object(preview.sync, "project", return_value="pid"))
        self.weekly = self.enterContext(patch.object(preview, "weekly"))
        self.owner, self.peer, self.fresh = (Mock() for _ in range(3))
        for client, name in zip((self.owner, self.peer, self.fresh), ("first", "second", "restored")):
            client.cookie = "synthetic=" + name
            client.csrf = name
            client.projects.return_value = [{"project_id": "pid"}]
        self.owner.another.side_effect = [self.peer, self.fresh]

        def register(email):
            view = dict(csrf_token="rotated", user=dict(account=email))
            self.owner.call.side_effect = [{}, view, {}, {}, {}]
            self.fresh.call.side_effect = [dict(view, csrf_token="new"), {}, {}]
            return self.owner

        self.enterContext(patch.object(preview.sync, "Browser", side_effect=register))

    def test_rotation_logout_peer_isolation_and_fresh_login(self):
        with redirect_stdout(StringIO()):
            preview.check_login(self.profile)
        self.assertEqual(self.web.call_count, 2)
        self.assertEqual(self.owner.call.call_args_list[0].kwargs["expected"], (401,))
        self.weekly.assert_called_once_with(self.owner, "pid", self.peer)
        self.assertEqual(self.http.call_args_list, [
            call("POST", "/auth-api/logout", code, {"Cookie": "synthetic="+name, "X-CSRF-Token": token})
            for code, name, token in [(403, "first", "first"), (204, "first", "rotated"),
                                      (204, "second", "second"), (204, "restored", "new")]
        ])
        self.docker.assert_called_once_with("restart", self.profile.container)
        self.wait.assert_called_once_with(self.profile)
        self.assertEqual(self.owner.call.call_args_list[-1], call("/auth-api/session", expected=(401,)))
        self.assertEqual(self.owner.another.call_count, 2)
        self.fresh.call.assert_any_call(preview.sync.INDEX, expected=(401,))

    def test_failed_second_login_does_not_restart_database(self):
        self.owner.another.side_effect = RuntimeError("private-diagnostic")
        with self.assertRaises(RuntimeError):
            preview.check_login(self.profile)
        self.weekly.assert_not_called()
        self.docker.assert_not_called()

    def test_unchanged_database_start_time_blocks_relogin(self):
        self.database.side_effect = [10, 10]
        with redirect_stdout(StringIO()), self.assertRaises(AssertionError):
            preview.check_login(self.profile)
        self.assertEqual(self.web.call_count, 1)
        self.assertEqual(self.owner.another.call_count, 1)


class PreviewSampleTests(TestCase):
    def test_decision_preview_registration_has_no_provider(self):
        profile = object()
        with patch.multiple(preview.sync, PORT=18854, ORIGIN="http://127.0.0.1:18854"), \
                patch("backend.local_tables.brevo_delivery.load_config") as load, \
                patch("backend.auth.signup.Registration") as registration, \
                patch.object(preview.sync, "web", return_value=nullcontext()) as web, \
                patch.object(preview, "assets"), patch.object(preview.time, "sleep", side_effect=KeyboardInterrupt), \
                redirect_stdout(StringIO()), self.assertRaises(KeyboardInterrupt):
            preview.preview(profile)
        registration.assert_called_once_with(profile, None)
        web.assert_called_once_with(profile, weekly_examples=preview.sample_files(),
                                    registration=registration.return_value)
        load.assert_not_called()

    def test_public_csv_files_are_comparable_with_disjoint_ids(self):
        first, third = [list(csv.DictReader(StringIO(data.decode("utf-8")))) for data in preview.sample_files()]
        self.assertEqual((len(first), len(third)), (84, 42))
        self.assertEqual(len({r["RecordID"] for r in first+third}), 126)
        self.assertEqual({r["Product"] for r in first}, {r["Product"] for r in third})
        self.assertEqual({r["Currency"] for r in first+third}, {"CNY"})
        self.assertEqual((max(r["Date"] for r in first), min(r["Date"] for r in third)),
                         ("2026-03-08", "2026-03-09"))
        for rows, expected in ((first, "1539.50"), (third, "1190.00")):
            self.assertEqual(sum(Decimal(r["SalesAmount"]) - Decimal(r["RefundAmount"])
                                 - Decimal(r["NetVariableCost"]) for r in rows), Decimal(expected))

    def test_weekly_transfer_rechecks_peer_and_splits_exact_bytes(self):
        source, nxt = preview.sample_files()
        result = {"receipt": "base", "items": []}
        owner, peer = Mock(), Mock()
        denied = {"detail": "weekly_changed"}
        closed = {"detail": {"code": "brief_unavailable", "message": "closed"}}
        peer.projects.return_value = [{"project_id": "pid", "project_version": 1}]
        peer.call.side_effect = [denied, denied, dict(trashed=True, project_version=2),
                                 dict(trashed=False, project_version=3)]
        owner.call.side_effect = [
            {"ticket": "scope", "until": 456}, result, dict(result, sourceSHA256=preview.sha256(source).hexdigest(), records=[]),
            dict(result, nextRows=42, nextRevision=preview.sha256(nxt).hexdigest()[:12], followupReceipt="review",
                 items=[dict(product=f"dev-{i:03d}", baseline=dict(contribution="-350.50"),
                             current=dict(contribution=["350.00", *(["140.00"]*4), "280.00"][i]))
                        for i in range(6)]),
            denied, denied, denied, denied, closed, closed, denied, denied,
            {"ticket": "renewed", "until": 457}, dict(result, receipt="new"), {"records": []},
        ]
        with patch.object(preview, "verify") as audit, patch.object(preview.sync, "project", return_value="other"), \
                redirect_stdout(StringIO()):
            preview.weekly(owner, "pid", peer)
        audit.assert_called_once()
        phases = [("inspect", "check", "evidence", "followup"), ("evidence", "followup")]
        for client, expected, steps in [(owner, 200, phases[0]), (peer, 409, phases[1])]:
            self.assertEqual(client.call.call_count, 15 if client is owner else 4)
            for request, op in zip(client.call.call_args_list[:len(steps)], steps, strict=True):
                data = source+nxt if op == "followup" else source
                self.assertEqual(request.args, ("/product-api/v2/projects/pid/tables/weekly/csv/"+op, data))
                self.assertEqual(request.kwargs["expected"], (expected,))
                headers = request.kwargs["headers"]
                self.assertEqual(headers["Content-Type"], "application/octet-stream")
                opts = json.loads(headers["X-Weekly"])
                if op == "followup":
                    self.assertEqual(opts["split"], len(source))
                    self.assertIs(opts["nextConfirmed"], True)
                    self.assertEqual(opts["receipt"], "base")

        for i, code in enumerate([409, 409, 404, 409]):
            for j, op in enumerate(["evidence", "followup"]):
                request = owner.call.call_args_list[4 + 2*i + j]
                pid = "other" if i == 0 else "pid"
                expected_source = source.replace(b"dev-005", b"dev-006", 1) if i == 1 else source
                self.assertEqual(request.args, (f"/product-api/v2/projects/{pid}/tables/weekly/csv/{op}",
                                                expected_source + (nxt if j else b"")))
                self.assertEqual(request.kwargs["expected"], (code,))
                self.assertEqual(json.loads(request.kwargs["headers"]["X-Weekly"])["receipt"], "base")
        for request, operation, version in zip(peer.call.call_args_list[2:], ["trash", "restore"], [1, 2], strict=True):
            self.assertEqual(request.args, ("/product-api/v2/projects/pid/" + operation, dict(expected_version=version)))
        for request in owner.call.call_args_list[-2:]:
            self.assertEqual(json.loads(request.kwargs["headers"]["X-Weekly"])["ticket"], "renewed")
        self.assertEqual(json.loads(owner.call.call_args.kwargs["headers"]["X-Weekly"])["receipt"], "new")

    def test_login_shell_and_assets_must_match_source_before_access(self):
        stale = set()

        def read(method, path, expected):
            self.assertEqual(method, "GET")
            self.assertEqual(expected, 401 if path == "/auth-api/session" else 200)
            if path in stale:
                return b"older build"
            if path == "/studio/":
                return b'<meta name="studio-projects"><meta name="local-tables" content="persistent">'
            if path.startswith("/auth-api/"):
                return b'{"enabled":true}'
            root = preview.sync.state.ROOT / "frontend"
            return (root / (path[1:] if path.startswith("/studio/") else "workspace"+path)).read_bytes()

        with patch.object(preview, "read_http", side_effect=read):
            preview.assets()
            for path in ("/studio/", "/app.js", "/auth-line.js", "/studio/weekly-review.js",
                         "/studio/weekly-journal.js", "/studio/weekly-insights.js", "/studio/weekly-monitor.js", "/studio/weekly-mail.js",
                         "/studio/weekly.css", "/studio/workbench.js",
                         "/studio/tables.js", "/studio/table-labels.js", "/studio/raw.css"):
                stale.clear()
                stale.add(path)
                with self.subTest(asset=path), self.assertRaises(AssertionError):
                    preview.assets()
