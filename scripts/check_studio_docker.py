"""Read-only checks for the Docker prerequisites of scripts.verify_studio_sync.

Studio reads the pin from compose.yaml but runs Docker directly. Do not load
Compose environment files, pull images, start containers or touch a profile.
"""
import os
from pathlib import Path
import re
import subprocess

COMPOSE = Path(__file__).resolve().parents[1] / "compose.yaml"


class Blocked(Exception):
    """Only static, actionable messages may cross the CLI boundary."""


def image_pin():
    # Follow studio_state.initialize's single-entry contract, also validate the digest.
    try:
        lines = COMPOSE.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        raise Blocked("compose: restore the readable project compose.yaml") from None
    pins = [line.strip() for line in lines if line.strip().startswith("image: pgvector/pgvector:")]
    if len(pins) != 1 or not re.fullmatch(r"image: pgvector/pgvector:[\w.-]+@sha256:[0-9a-f]{64}", pins[0]):
        raise Blocked("compose: restore the single digest-pinned pgvector image")
    return pins[0].split()[1]


def run(stage, *args):
    try:
        result = subprocess.run(["docker", *args], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=10, text=True, errors="replace")
    except FileNotFoundError:
        raise Blocked("cli: make the Docker CLI available on PATH") from None
    except subprocess.TimeoutExpired:
        raise Blocked(f"{stage}: timed out, check the local Docker runtime and retry") from None
    except OSError:
        raise Blocked("cli: verify permission to run the local Docker CLI") from None
    if result.returncode or not result.stdout.strip():
        error = result.stderr.lower()
        if any(phrase in error for phrase in ("permission denied", "operation not permitted", "access denied")):
            resource = "local Docker socket" if stage in ("daemon", "image") else "Docker CLI and context"
            raise Blocked(f"{stage}: permission denied, use an environment authorized for the {resource}")
        if stage == "image" and "no such image" in error:
            raise Blocked("image: exact pgvector image missing, provision the approved pin locally before testing")
        help_text = {
            "cli": "check Docker CLI installation",
            "context": "verify the active local Docker context",
            "daemon": "check whether the local Docker engine is running and responsive",
            "image": "verify local engine availability and access to the pinned image",
        }
        raise Blocked(f"{stage}: {help_text[stage]}")
    return result.stdout.strip()


def check():
    # Same local-only guard as studio_state.docker. Fix both requests to that
    # exact endpoint in case another process changes the context mid-check.
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise Blocked("context: use a local session without DOCKER_HOST or DOCKER_CONTEXT overrides")
    image = image_pin()
    run("cli", "--version")
    endpoint = run("context", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not re.fullmatch(r"unix:///[^\x00-\x1f?#]+", endpoint):
        raise Blocked("context: select an authorized local Unix socket context before testing")
    run("daemon", "--host", endpoint, "version", "--format", "{{.Server.Version}}")
    image_id = run("image", "--host", endpoint, "image", "inspect", "--format", "{{.Id}}", image)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise Blocked("image: verify the local pinned pgvector image identity")


def main():
    try:
        check()
    except Blocked as exc:
        print("BLOCKED", exc)
        return 1
    print("READY Docker CLI, local engine and pinned image. Database acceptance has not run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
