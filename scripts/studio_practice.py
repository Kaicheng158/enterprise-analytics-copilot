"""Durable loopback rehearsal. DeepSeek requires an explicit, pre-authorized opt-in."""
import argparse
import os

import uvicorn

from backend.auth.signup import Registration
from backend.product_facade.studio_profile import HOST, PRACTICE_HOME, PRACTICE_PORT, StudioProfile, require
from scripts import check_studio_docker as probe, studio_state as state
from scripts.studio_preview import sample_files


def prepare():
    # Never reinitialize a present, incomplete, moved or symlinked profile.
    if not os.path.lexists(PRACTICE_HOME):
        state.initialize(PRACTICE_HOME)
    return StudioProfile.load(PRACTICE_HOME)


def application(profile, *, deepseek=False, brevo=False):
    require(profile.root == PRACTICE_HOME and profile.origin == f"http://{HOST}:{PRACTICE_PORT}")
    require(profile == StudioProfile.load(PRACTICE_HOME))
    with profile.connections() as conn:
        require(conn.info.server_version // 10000 == 17)
    if brevo:
        from backend.local_tables.brevo_delivery import load_config
        signup = Registration(profile, load_config(), owner_delivery=True)
    else:
        signup = Registration(profile)
    app = state.application(profile, local_tables=True, registration=signup,
                            practice_deepseek=deepseek)
    app.state.weekly_examples = sample_files()
    require(getattr(app.state, "enterprise_demo", False))
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", required=True)
    parser.add_argument("--deepseek", action="store_true", help="Use the existing account-bound local allowance")
    parser.add_argument("--brevo", action="store_true", help="Use Brevo only for the verified owner mailbox")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["EAC_STUDIO_HYBRID"] = os.environ["EAC_STUDIO_LIVE"] = "0"
    probe.check()
    state.free(PRACTICE_PORT)
    profile = StudioProfile.load(PRACTICE_HOME) if args.deepseek or args.brevo else prepare()
    with state.exclusive(profile.root):
        if state.check_container(profile) == "exited":
            state.docker("start", profile.container)
        require(state.check_container(profile) == "running")
        state.wait_database(profile)
        app = application(profile, deepseek=args.deepseek, brevo=args.brevo)
        print("Local practice", profile.origin+"/studio/", flush=True)
        uvicorn.run(app, host=HOST, port=PRACTICE_PORT, access_log=False, proxy_headers=False, log_level="critical")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Do not print connection strings, credentials or user data.
        import traceback
        from pathlib import Path
        for frame in traceback.extract_tb(exc.__traceback__):
            print(type(exc).__name__, Path(frame.filename).name, frame.lineno)
        raise SystemExit(1) from None
