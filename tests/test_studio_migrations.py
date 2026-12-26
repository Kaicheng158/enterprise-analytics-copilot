"""Offline gates for the opt-in PG17 migration check. No Docker or database calls."""

from contextlib import contextmanager, redirect_stdout
import io
from pathlib import Path
from tempfile import gettempdir
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from scripts import verify_studio_migrations as check


class MigrationGateTests(TestCase):
    def setUp(self):
        self.profile = MagicMock(root=Path(gettempdir()).resolve() / "eac-studio-p1-abcdefgh",
                                 port=49195, database="synthetic")
        self.probe = self.enterContext(patch.object(check.probe, "check"))
        self.enterContext(patch.object(check.state, "provision", return_value=None))
        self.free = self.enterContext(patch.object(check.state, "free", return_value=49195))
        self.enterContext(patch.object(check.test_storage.psycopg, "connect",
                                       side_effect=AssertionError("No database")))
        self.verify = self.enterContext(patch.object(check, "verify_instance"))
        self.run_checks = self.enterContext(patch.object(check, "run_storage", return_value=4))
        self.cleaned = False
        self.mismatch = False
        self.fail_cleanup = False

        @contextmanager
        def disposable():
            check.state.free(8836)
            check.state.provision(self.profile, "synthetic-only")
            try:
                yield object() if self.mismatch else self.profile
            finally:
                self.cleaned = True
                if self.fail_cleanup:
                    raise RuntimeError("synthetic-only")

        self.enterContext(patch.object(check, "isolated", disposable))

    def invoke(self, code):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(check.main(), code)
        self.assertNotIn("synthetic-only", out.getvalue())
        return out.getvalue()

    def test_denied_preflight_creates_nothing(self):
        self.probe.side_effect = check.probe.Blocked("local engine unavailable")
        self.assertIn("BLOCKED", self.invoke(1))
        self.free.assert_not_called()
        self.run_checks.assert_not_called()

    def test_checks_only_bound_profile_without_touching_web_port(self):
        self.assertIn("4/4", self.invoke(0))
        self.free.assert_called_once_with(0)
        self.verify.assert_called_once_with(self.profile)
        self.run_checks.assert_called_once_with(self.profile, "synthetic-only")
        self.assertTrue(self.cleaned)

    def test_wrong_profile_never_receives_credentials(self):
        self.mismatch = True
        self.assertIn("FAILED", self.invoke(1))
        self.run_checks.assert_not_called()
        self.assertTrue(self.cleaned)

    def test_failed_verification_or_suite_is_cleaned_without_echo(self):
        for step in (self.verify, self.run_checks):
            with self.subTest(step=step):
                self.cleaned = False
                step.side_effect = RuntimeError("synthetic-only")
                self.assertIn("FAILED", self.invoke(1))
                self.assertTrue(self.cleaned)
                step.side_effect = None

    def test_failed_cleanup_is_not_success(self):
        self.fail_cleanup = True
        self.assertNotIn("PASS", self.invoke(1))


class MigrationIdentityTests(TestCase):
    def setUp(self):
        self.profile = MagicMock(root=Path(gettempdir()).resolve() / "eac-studio-p1-abcdefgh",
                                 port=49195, database="synthetic")
        self.enterContext(patch.object(check.state.StudioProfile, "load", return_value=self.profile))
        self.enterContext(patch.object(check.state, "check_container", return_value="running"))
        self.docker = self.enterContext(patch.object(check.state, "docker"))
        self.docker.side_effect = [check.probe.image_pin(), "127.0.0.1:49195"]
        self.db = self.profile.connections.return_value.__enter__.return_value
        self.db.info = SimpleNamespace(server_version=170012, user=check.state.ROLE)
        self.db.execute.return_value.fetchall.return_value = [
            (name, digest) for name, _, digest in check.migrate.migration_files(check.migrate.ROOT / "migrations")
        ]

    def test_expected_image_port_role_and_manifest(self):
        check.verify_instance(self.profile)
        self.db.execute.assert_called_once()

    def test_external_profile_or_wrong_port_is_rejected_before_connecting(self):
        self.docker.side_effect = [check.probe.image_pin(), "127.0.0.1:49196"]
        with self.assertRaises(ValueError):
            check.verify_instance(self.profile)
        self.profile.root = Path("/outside/eac-studio-p1-abcdefgh")
        with self.assertRaises(ValueError):
            check.verify_instance(self.profile)
        self.profile.connections.assert_not_called()

    def test_wrong_pg_version_or_manifest_rejected(self):
        self.db.info.server_version = 180000
        with self.assertRaises(ValueError):
            check.verify_instance(self.profile)
        self.db.info.server_version = 170012
        self.db.execute.return_value.fetchall.return_value = []
        self.docker.side_effect = [check.probe.image_pin(), "127.0.0.1:49195"]
        with self.assertRaises(ValueError):
            check.verify_instance(self.profile)


class StorageSuiteTests(TestCase):
    def setUp(self):
        self.profile = SimpleNamespace(port=49195, database="synthetic")
        self.enterContext(patch.object(check.test_storage.psycopg, "connect",
                                       side_effect=AssertionError("No database")))
        self.loader = self.enterContext(patch.object(check.unittest, "TestLoader"))
        self.suite = self.loader.return_value.loadTestsFromTestCase.return_value
        self.suite.countTestCases.return_value = 4
        self.dotenv = self.enterContext(patch.object(check.migrate, "load_dotenv",
                                                    side_effect=AssertionError("No .env")))

    def test_settings_only_available_during_suite(self):
        def run(result):
            case = check.test_storage.StorageTests
            case.kwargs = check.test_storage.connect_kwargs()
            self.assertEqual(case.kwargs, dict(host="127.0.0.1", hostaddr="127.0.0.1",
                                              port=49195, dbname="synthetic", user="postgres",
                                              password="synthetic-only", connect_timeout=5))
            result.testsRun = 4

        self.suite.run.side_effect = run
        self.assertEqual(check.run_storage(self.profile, "synthetic-only"), 4)
        self.dotenv.assert_not_called()
        self.assertNotIn("kwargs", vars(check.test_storage.StorageTests))
        self.assertIs(check.test_storage.connect_kwargs, check.migrate.connect_kwargs)

    def test_failures_skips_and_partial_suites_are_rejected(self):
        for field, value in (("errors", ["error"]), ("skipped", ["skip"]),
                             ("expectedFailures", ["failure"]), ("testsRun", 3)):
            def run(result):
                result.testsRun = 4
                setattr(result, field, value)

            self.suite.run.side_effect = run
            with self.subTest(field=field), self.assertRaises(ValueError):
                check.run_storage(self.profile, "synthetic-only")
