"""Cover the dedicated local practice profile without touching the user's data."""

import os
from pathlib import Path
from tempfile import gettempdir
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend.auth.signup import Registration
from backend.local_tables import model_access, weekly_store
from backend.product_facade.studio_profile import (
    HOME, TABLE_HOME, PRACTICE_HOME, PRACTICE_PORT, StudioProfile, durable_tables, profile_port,
)
from scripts import studio_practice


class PracticeTests(TestCase):
    def test_profile_is_fixed_and_cannot_be_disposed_as_a_temporary_database(self):
        self.assertEqual(profile_port(PRACTICE_HOME), 18854)
        self.assertTrue(durable_tables(PRACTICE_HOME))
        self.assertFalse(weekly_store.disposable(PRACTICE_HOME))
        self.assertFalse(weekly_store.rehearsal(HOME))
        self.assertFalse(weekly_store.rehearsal(TABLE_HOME))
        self.assertTrue(weekly_store.rehearsal(PRACTICE_HOME))
        for path in (PRACTICE_HOME/"copy", PRACTICE_HOME.with_name("EAC-Studio-Practice2"),
                     Path(gettempdir()).resolve()/PRACTICE_HOME.name):
            with self.assertRaises(ValueError):
                profile_port(path)
            self.assertFalse(weekly_store.rehearsal(path))

    def test_lab_needs_both_location_and_origin(self):
        origin = f"http://127.0.0.1:{PRACTICE_PORT}"
        ephemeral = Path(gettempdir()).resolve()/"eac-studio-tables-12345678"
        for root in (TABLE_HOME, HOME, ephemeral, PRACTICE_HOME):
            for address in (origin, "http://127.0.0.1:18856", "http://127.0.0.1:8846", "https://example.com"):
                profile = SimpleNamespace(root=root, origin=address)
                expected = ((root == PRACTICE_HOME and address == origin)
                            or (root == ephemeral and address == "http://127.0.0.1:18856"))
                self.assertEqual(weekly_store.operating_lab(profile), expected)

    def test_no_live_model_or_sender(self):
        profile = SimpleNamespace(root=PRACTICE_HOME)
        with patch.dict(os.environ, EAC_STUDIO_HYBRID="1", EAC_STUDIO_LIVE="1"):
            self.assertIsNone(model_access.configured_access(profile))
        self.assertEqual(Registration(profile).channel, "local")
        with self.assertRaises(ValueError):
            Registration(profile, object())
        for root in (HOME, TABLE_HOME):
            with self.assertRaises(ValueError):
                Registration(SimpleNamespace(root=root))

    def test_existing_or_incomplete_profile_is_never_reprovisioned(self):
        with patch.object(studio_practice.os.path, "lexists", return_value=True), \
                patch.object(StudioProfile, "load", side_effect=ValueError), \
                patch.object(studio_practice.state, "initialize") as create:
            with self.assertRaises(ValueError):
                studio_practice.prepare()
            create.assert_not_called()

    def test_real_mail_requires_the_explicit_fixed_profile_and_separate_provider(self):
        from backend.local_tables.brevo_delivery import BrevoConfig
        provider = BrevoConfig("sender@example.com", "owner@example.com", "x"*32)
        profile = SimpleNamespace(root=PRACTICE_HOME, origin=f"http://127.0.0.1:{PRACTICE_PORT}")
        for settings in (dict(provider=provider), dict(owner_delivery=True),
                         dict(owner_delivery=True, provider=object())):
            with self.assertRaises(ValueError):
                Registration(profile, **settings)
        verified = Registration(profile, provider, owner_delivery=True)
        self.assertEqual(verified.channel, "brevo")
        for root, origin in ((HOME, profile.origin), (PRACTICE_HOME, "http://127.0.0.1:8846")):
            with self.assertRaises(ValueError):
                Registration(SimpleNamespace(root=root, origin=origin), provider, owner_delivery=True)

    def test_first_run_provisions_only_the_reserved_root(self):
        with patch.object(studio_practice.os.path, "lexists", return_value=False), \
                patch.object(StudioProfile, "load", return_value="practice"), \
                patch.object(studio_practice.state, "initialize") as create:
            self.assertEqual(studio_practice.prepare(), "practice")
            create.assert_called_once_with(PRACTICE_HOME)
