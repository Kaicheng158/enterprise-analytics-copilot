"""Controlled failures at the parent-side parser boundary."""
import subprocess
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.datasets import Column, FileSpec, ParseFailure, ParseSettings, parse_file


class ParseDiagnosticsTests(TestCase):
    def test_fixed_categories_without_source_text(self):
        secret = "synthetic-sensitive-sentinel"
        spec = FileSpec(project_id="p",dataset_id="d",filename="test.csv",columns=(Column(name="a"),))
        for stage,reason in (("spawn","os"),("memory_probe","timeout"),("memory_sample","value"),
                             ("poll","os"),("receive","eof"),("decode","value")):
            with self.subTest(stage=stage), patch("backend.datasets.service.mp.get_context") as ctx, \
                    patch("backend.datasets.service.sys.platform","darwin"), \
                    patch("backend.datasets.service.subprocess.run") as probe:
                process = ctx.return_value.Process.return_value
                receiver,sender = Mock(),Mock()
                ctx.return_value.Pipe.return_value = receiver,sender
                process.is_alive.side_effect = [True,False,False]
                probe.return_value.returncode = 0
                probe.return_value.stdout = b"100"
                if stage=="spawn":
                    process.start.side_effect = OSError(secret)
                    process.pid = None
                elif stage=="memory_probe":
                    probe.side_effect = subprocess.TimeoutExpired(secret,0.5)
                elif stage=="memory_sample":
                    probe.return_value.stdout = b""
                elif stage=="poll":
                    receiver.poll.side_effect = OSError(secret)
                elif stage=="receive":
                    receiver.recv_bytes.side_effect = EOFError(secret)
                else:
                    receiver.recv_bytes.return_value = b"+"+secret.encode()
                with self.assertRaises(ParseFailure) as caught:
                    parse_file(b"a\nvalue\n",spec,ParseSettings(enabled=True))
                error = caught.exception
                self.assertEqual((str(error),error.worker_stage,error.worker_reason),
                                 ("worker_failure",stage,reason))
                self.assertNotIn(secret,repr(vars(error)))
                self.assertTrue(error.__suppress_context__)
                receiver.close.assert_called_once()
                self.assertTrue(sender.close.called)
                if stage!="spawn":
                    process.close.assert_called_once()
