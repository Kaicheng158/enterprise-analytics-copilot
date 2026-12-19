"""Keep the spawned parser independent of the HTTP/PG and Chrome test harness."""


def main():
    import sys
    if len(sys.argv) == 3 and sys.argv[1] in {"auth", "baseline"}:
        from pathlib import Path
        from scripts.studio_auth_checks import verify

        return verify(Path(sys.argv[2]), sys.argv[1] == "baseline")
    from scripts.studio_checks import main as run_checks

    run_checks()


if __name__ == "__main__":
    main()
