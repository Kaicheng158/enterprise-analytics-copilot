"""Only a previously issued, matching ledger may serve the persistent practice account."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import practice_access as access
from backend.local_tables.live_studio import owner_tag
from backend.local_tables.reader import Stop
from tests import test_model_access as fixture


class DurablePracticeAllowance(TestCase):
    def test_existing_binding_reopens_without_reset_or_path_substitution(self):
        base = fixture.ModelAccessTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        root = base.profile.root
        profile = SimpleNamespace(root=root, origin="http://127.0.0.1:18854", signing=base.profile.signing)
        account = owner_tag(profile, base.user.user_id)
        secret = root / ".env"
        secret.write_text("DEEPSEEK_API_KEY=" + base.host)
        secret.chmod(0o600)
        path = root / "deepseek.json"
        settings = dict(ledger_root=str(root), credentials_file=str(secret), account=account)
        path.write_text(json.dumps(settings))
        path.chmod(0o600)
        with (patch.object(access, "PRACTICE_HOME", root),
              patch.object(access.StudioProfile, "load", return_value=profile),
              patch.object(access, "profile_port", return_value=18854),
              patch.object(access, "ALLOWANCE", base.path)):
            before = base.path.stat().st_ino
            base.ask()
            for _ in range(2):
                session = access.load_access(profile)
                self.addCleanup(session.close)
                self.assertEqual(session.budget(base.user).remaining(), 4)
            self.assertEqual(before, base.path.stat().st_ino)
            self.assertEqual(len(base.requests), 1)
            other = root / "other"
            other.mkdir(mode=0o700)
            path.write_text(json.dumps(dict(settings, ledger_root=str(other))))
            with self.assertRaises(ValueError):
                access.load_access(profile)
            path.write_text(json.dumps(settings))
            base.path.rename(base.path.with_suffix(".moved"))
            with self.assertRaisesRegex(Stop, "live_off"):
                access.load_access(profile)
            self.assertFalse(base.path.exists())
