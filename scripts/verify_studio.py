"""Keep the spawned parser independent of the HTTP/PG and Chrome test harness."""


def main():
    from scripts.studio_checks import main as run_checks

    run_checks()


if __name__ == "__main__":
    main()
