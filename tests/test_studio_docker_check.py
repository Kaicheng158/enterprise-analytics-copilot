"""Synthetic failures, no live Docker in the regression suite."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from subprocess import CompletedProcess, TimeoutExpired
from unittest import TestCase
from unittest.mock import patch

from scripts import check_studio_docker as probe

ENDPOINT = "unix:///synthetic/test.sock"


def response(out="", err=""):
    return CompletedProcess([], int(bool(err)), out, err)


class DockerCheckTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"DOCKER_CONTEXT": "", "DOCKER_HOST": ""}))
        self.run_cli = self.enterContext(patch.object(probe.subprocess, "run"))
        self.ready = [response("Docker version"), response(ENDPOINT), response("29.0")]

    def blocked(self, results, expected):
        self.run_cli.reset_mock()
        self.run_cli.side_effect = results
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(probe.main(), 1)
        self.assertIn(expected, out.getvalue())
        self.assertNotIn("sensitive", out.getvalue())
        self.assertNotIn(ENDPOINT, out.getvalue())
        self.assertEqual(self.run_cli.call_count, len(results))

    def test_only_read_operations_on_one_local_endpoint(self):
        self.run_cli.side_effect = self.ready + [response("sha256:" + "d"*64)]
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(probe.main(), 0)
        self.assertIn("READY", out.getvalue())
        self.assertEqual([call.args[0] for call in self.run_cli.call_args_list], [
            ["docker", "--version"],
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            ["docker", "--host", ENDPOINT, "version", "--format", "{{.Server.Version}}"],
            ["docker", "--host", ENDPOINT, "image", "inspect", "--format", "{{.Id}}", probe.image_pin()],
        ])

    def test_environment_overrides_and_remote_context_never_contact_engine(self):
        for key in ("DOCKER_CONTEXT", "DOCKER_HOST"):
            with patch.dict(os.environ, {key: "sensitive"}):
                self.blocked([], "context:")
        for endpoint in ("ssh://sensitive", "tcp://sensitive", "unix://relative", ENDPOINT+"\nsensitive"):
            self.blocked([*self.ready[:1], response(endpoint)], "context:")

    def test_malformed_or_ambiguous_pin_prevents_docker(self):
        pin = "image: " + probe.image_pin()
        with patch.object(probe, "COMPOSE") as config:
            for value in ("", pin[:-1], pin + "\n" + pin, pin + " --sensitive"):
                config.read_text.return_value = value
                self.blocked([], "compose:")

    def test_missing_cli_socket_denial_and_daemon_offline_are_distinct(self):
        self.blocked([FileNotFoundError("sensitive")], "cli:")
        for phrase in ("operation not permitted", "permission denied"):
            self.blocked([*self.ready[:2], response(err=phrase + " sensitive")], "daemon: permission denied")
        self.blocked([*self.ready[:2], response(err="connection refused sensitive")], "daemon: check")
        self.blocked([*self.ready[:2], TimeoutExpired("sensitive", 10)], "daemon: timed out")

    def test_absent_inaccessible_and_unidentified_image_fail_closed(self):
        self.blocked([*self.ready, response(err="No such image: sensitive")], "image: exact")
        self.blocked([*self.ready, response(err="access denied sensitive")], "image: permission denied")
        self.blocked([*self.ready, response("sensitive")], "image: verify")


class RuntimeGateTests(TestCase):
    def run_gate(self, *options, fail=None):
        from scripts import verify_stage_zero as gate
        steps = []

        def run(command, *, cwd):
            self.assertEqual(cwd, gate.ROOT)
            steps.append(command)
            return CompletedProcess(command, int(fail is not None and fail in command))

        with patch("sys.argv", ["verify_stage_zero", *options]), \
                patch.object(gate.shutil, "which", return_value="node"), \
                patch.object(gate.subprocess, "run", run), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            status = gate.main()
        return status, [arg for step in steps for arg in step if arg.startswith("scripts.")]

    def test_no_docker_by_default_or_on_blocked_prerequisites(self):
        self.assertEqual(self.run_gate(), (0, ["scripts.verify_weekly"]))
        for failed_step in ("scripts.verify_weekly", "tests.test_weekly_browser", "scripts.check_studio_docker"):
            status, steps = self.run_gate("--runtime", fail=failed_step)
            self.assertEqual(status, 1)
            self.assertEqual(steps, ["scripts.verify_weekly", "scripts.check_studio_docker"])

    def test_runtime_requires_disposable_sync_after_readiness(self):
        before = ["scripts.verify_weekly", "scripts.check_studio_docker", "scripts.verify_studio_migrations"]
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_weekly_journal")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_weekly_monitor")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_weekly_actions")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_weekly_mail")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_registration")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_product_inquiry")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        before.append("scripts.verify_enterprise")
        self.assertEqual(self.run_gate("--runtime", fail=before[-1]), (1, before))
        for fail in (None, "scripts.studio_preview"):
            status, steps = self.run_gate("--runtime", fail=fail)
            self.assertEqual(steps, before + ["scripts.studio_preview"])
            self.assertEqual(status, int(bool(fail)))
