"""Opt-in Studio maintenance. No table changes on ordinary startup."""

import argparse
from pathlib import Path
import secrets
from scripts import studio_state as state
from backend.product_facade.studio_profile import HOME, StudioProfile, profile_port, require


def change(profile, *, enable):
    with state.exclusive(profile.root):
        state.free(profile_port(profile.root))
        require(StudioProfile.load(profile.root) == profile)
        require(state.check_container(profile) == "running")
        state.wait_database(profile)
        state.application(profile)
        with profile.connections() as conn:
            require(
                conn.execute("SELECT binding FROM product_facade.studio_instance").fetchall()
                == [(profile.binding,)]
            )
            present = conn.execute(
                "SELECT to_regclass('product_auth.saved_codes_v1') IS NOT NULL"
            ).fetchone()[0]
            require(present != enable)
        if enable:
            ddl = (Path(__file__).resolve().parents[1] / "backend/auth/recovery.sql").read_text()
            ddl += "GRANT SELECT,INSERT,UPDATE,DELETE ON product_auth.saved_codes_v1 TO studio_runtime;"
        else:
            # Quarantine instead of dropping data or reviving old codes on the next enable.
            archive = "disabled_codes_" + secrets.token_hex(12)
            ddl = (
                "REVOKE ALL ON product_auth.saved_codes_v1 FROM studio_runtime; "
                "ALTER TABLE product_auth.saved_codes_v1 RENAME TO " + archive + ";"
            )
        state.docker(
            "exec",
            "--user",
            "postgres",
            profile.container,
            "psql",
            "-X",
            "-w",
            "-U",
            "postgres",
            "-d",
            profile.database,
            "-v",
            "ON_ERROR_STOP=1",
            "-1",
            "-c",
            ddl,
        )
        with profile.connections() as conn:
            require(
                conn.execute("SELECT to_regclass('product_auth.saved_codes_v1') IS NOT NULL").fetchone()[
                    0
                ]
                == enable
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "suspend"))
    args = parser.parse_args()
    change(StudioProfile.load(HOME), enable=args.action == "enable")
    print("Offline recovery maintenance complete. Web remains stopped.")
