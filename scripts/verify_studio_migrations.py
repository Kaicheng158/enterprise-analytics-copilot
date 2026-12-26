"""Run the existing storage suite only in a fresh local Studio PostgreSQL 17 container."""

from pathlib import Path
from tempfile import gettempdir
import unittest
from unittest.mock import patch

from scripts import check_studio_docker as probe
from scripts import migrate
from scripts.local_tables import isolated, state
from tests.db import test_storage


def verify_instance(profile):
    require = state.require
    require(profile.root.parent == Path(gettempdir()).resolve()
            and profile.root.name.startswith("eac-studio-p1-"))
    require(state.StudioProfile.load(profile.root) == profile)
    require(state.HOST == "127.0.0.1" and state.check_container(profile) == "running")
    require(state.docker("inspect", "--type=container", "--format", "{{.Config.Image}}",
                         profile.container) == probe.image_pin())
    require(state.docker("port", profile.container, "5432/tcp") == f"127.0.0.1:{profile.port}")
    # connections() also verifies the random Studio binding using the restricted role.
    with profile.connections() as conn:
        require(conn.info.server_version // 10000 == 17 and conn.info.user == state.ROLE)
        applied = conn.execute("SELECT name,sha256 FROM app_migrations.applied ORDER BY name").fetchall()
        require(applied == [(name, digest) for name, _, digest in
                            migrate.migration_files(migrate.ROOT / "migrations")])


def run_storage(profile, bootstrap):
    # The original suite creates and drops its own unique DB. Do not retain its
    # administrator connection settings on the class or print unittest tracebacks.
    def connection():
        return dict(host="127.0.0.1", hostaddr="127.0.0.1", port=profile.port,
                    user="postgres", dbname=profile.database, password=bootstrap, connect_timeout=5)

    case = test_storage.StorageTests
    suite = unittest.TestLoader().loadTestsFromTestCase(case)
    count = suite.countTestCases()
    state.require(count >= 4)
    with patch.object(test_storage, "connect_kwargs", connection), \
            patch.object(case, "kwargs", None, create=True):
        result = unittest.TestResult()
        suite.run(result)
        state.require(result.testsRun == count and result.wasSuccessful()
                      and not result.skipped and not result.expectedFailures)
    return count


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    stage = "local Docker preflight"
    try:
        probe.check()
        stage = "disposable database startup"
        captured = []
        provision = state.provision
        free = state.free

        def prepare(instance, bootstrap):
            provision(instance, bootstrap)
            captured.append((instance, bootstrap))

        # No web server. Probe ephemeral ports only, even with a live preview.
        with patch.object(state, "free", lambda port: free(0) if port == 8836 else free(port)), \
                patch.object(state, "provision", prepare), \
                patch.object(migrate, "load_dotenv", side_effect=RuntimeError("No environment file")), \
                isolated() as profile:
            stage = "isolated database identity"
            state.require(len(captured) == 1 and captured[0][0] is profile)
            verify_instance(profile)
            stage = "migration and vector storage checks"
            count = run_storage(profile, captured.pop()[1])
            stage = "disposable database cleanup"
    except probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        print("FAILED", stage, type(exc).__name__)
        return 1
    print(f"PASS PostgreSQL 17 storage {count}/{count}, migration replay, checksum refusal, "
          "failed DDL rollback, vector constraints and disposable database cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
