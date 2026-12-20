"""Opt-in local Studio. Never adopt a legacy profile or override a directory."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import studio_state as state


@contextmanager
def isolated(*, persistent=False):
    os.umask(0o077)
    prefix, port = ("eac-studio-tables-", 8846) if persistent else ("eac-studio-p1-", 8836)
    with TemporaryDirectory(prefix=prefix) as directory:
        root = Path(directory).resolve()
        state.require(state.profile_port(root) == port)
        profile = state.initialize(root)
        try:
            yield profile
        finally:
            state.require(profile.root == root and state.profile_port(root) == port)
            state.require((root / "owner").read_text() == profile.instance)
            if state.check_container(profile) == "running":
                state.docker("stop", profile.container)
            state.require(state.check_container(profile) == "exited")
            state.docker("rm", profile.container)
            state.docker("volume", "rm", profile.volume)


def serve(profile):
    import uvicorn

    os.umask(0o077)
    port = state.profile_port(profile.root)
    state.require(port in (8836, 8846) and state.StudioProfile.load(profile.root) == profile)
    with state.exclusive(profile.root):
        state.free(port)
        if state.check_container(profile) == "exited":
            state.docker("start", profile.container)
        state.require(state.check_container(profile) == "running")
        state.wait_database(profile)
        app = state.application(profile, local_tables=True)
        print(f"Private session · http://127.0.0.1:{port}/studio/ · Ctrl+C to end", flush=True)
        uvicorn.run(
            app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False, log_level="critical"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for action in ("temporary", "init", "serve"):
        mode.add_argument("--" + action, action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if args.temporary:
        with isolated() as instance:
            serve(instance)
    else:
        instance = (
            state.initialize(state.TABLE_HOME)
            if args.init
            else state.StudioProfile.load(state.TABLE_HOME)
        )
        serve(instance)
