"""Explicit, disposable loopback Studio. This command never opens an existing profile."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import studio_state as state


@contextmanager
def isolated():
    os.umask(0o077)
    with TemporaryDirectory(prefix="eac-studio-p1-") as directory:
        root = Path(directory).resolve()
        state.require(state.profile_port(root) == 8836)
        profile = state.initialize(root)
        try:
            yield profile
        finally:
            state.require(profile.root == root and state.profile_port(root) == 8836)
            state.require((root / "owner").read_text() == profile.instance)
            if state.check_container(profile) == "running":
                state.docker("stop", profile.container)
            state.require(state.check_container(profile) == "exited")
            state.docker("rm", profile.container)
            state.docker("volume", "rm", profile.volume)


def serve(profile):
    import uvicorn

    state.require(state.profile_port(profile.root) == 8836)
    with state.exclusive(profile.root):
        state.free(8836)
        app = state.application(profile, local_tables=True)
        print("Private session · http://127.0.0.1:8836/studio/ · Ctrl+C to end", flush=True)
        uvicorn.run(
            app, host="127.0.0.1", port=8836, access_log=False, proxy_headers=False, log_level="critical"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporary", action="store_true", required=True)
    parser.parse_args()
    with isolated() as instance:
        serve(instance)
