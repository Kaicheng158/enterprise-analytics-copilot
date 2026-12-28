"""Explicitly pair one practice identity with an existing Studio allowance.

No provisioning here. The regular 8846 feature flags, registration, and synthetic
weekly mail remain independent. The pairing file contains no provider secret.
"""
import hmac
import json
from pathlib import Path

from dotenv import dotenv_values

from backend.planning.deepseek_planner_adapter import DeepSeekPlannerSettings
from backend.product_facade.studio_profile import (
    HOST, PRACTICE_HOME, PRACTICE_PORT, StudioProfile, private, profile_port, require,
)
from .hybrid_budget import HybridBudget
from .live_studio import owner_tag, unique
from .model_access import ALLOWANCE, KEY, VERSION, ModelAccess
from .reader import Stop


class PracticeAccess(ModelAccess):
    """Keep account and session identities local, but reserve from the original pool."""

    def __init__(self, profile, platform, ledger_root, account):
        super().__init__(profile, platform, ALLOWANCE)
        self.ledger_root = ledger_root
        self.account = account

    def budget(self, user, personal=False):
        tag = owner_tag(self.profile, user.user_id)
        if not personal and not hmac.compare_digest(tag, self.account):
            raise Stop("live_off")
        return HybridBudget(self.path, self.ledger_root, tag, byok=personal)


def platform_settings(path):
    private(path)
    require(path.name == ".env")
    key = dotenv_values(path, interpolate=False).get("DEEPSEEK_API_KEY")
    require(bool(key and KEY.fullmatch(key)))
    return DeepSeekPlannerSettings(enabled=True, api_key=key)


def load_access(profile):
    require(profile.root == PRACTICE_HOME and profile.origin == f"http://{HOST}:{PRACTICE_PORT}")
    require(StudioProfile.load(PRACTICE_HOME) == profile)
    location = profile.root / "deepseek.json"
    private(location)
    require(location.stat().st_size <= 4096)
    data = json.loads(location.read_text(), object_pairs_hook=unique)
    require(set(data) == {"account", "ledger_root", "credentials_file"})
    account = data["account"]
    require(isinstance(account, str) and VERSION.fullmatch(account))
    source = Path(data["ledger_root"])
    private(source, True)
    # Accept the exact durable practice profile only when the existing
    # ledger is already bound to it. Never create, repair or rebind on load.
    require(source == profile.root or profile_port(source) == 8846)
    # The SQLite transaction rechecks the source directory and file binding
    # for every reservation. No copied balance, new grant, or automatic renewals.
    try:
        HybridBudget(ALLOWANCE, source, account).remaining()
    except Stop as exc:
        if str(exc) != "site_quota":
            raise
    platform = platform_settings(Path(data["credentials_file"]))
    return PracticeAccess(profile, platform, source, account)
