"""Local Studio UAT commands. Keep the spawned parser independent of the server."""

import argparse
import os
from pathlib import Path


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "start", "stop", "status", "serve", "verify", "check-web"))
    parser.add_argument("path", type=Path, nargs="?")
    args = parser.parse_args()
    from scripts import studio_state as state

    if args.action in {"verify", "check-web"}:
        if args.path is None:
            parser.error("Specify a new verification log or private test directory")
        if args.action == "verify":
            from scripts.studio_restart_checks import verify
            verify(args.path)
        else:
            if state.profile_port(args.path) != 8836:
                parser.error("Temporary profile only")
            state.serve(args.path)
    elif args.path is not None:
        parser.error("The persistent location is fixed")
    elif args.action == "init":
        state.initialize(state.HOME)
    elif args.action == "serve":
        state.serve(state.HOME)
    else:
        state.service(args.action)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Studio UAT stopped:", type(exc).__name__, flush=True)
        if os.environ.get("STUDIO_TRACE") == "1":
            import traceback
            for frame in traceback.extract_tb(exc.__traceback__):
                print(Path(frame.filename).name, frame.lineno)
        raise SystemExit(1) from None
