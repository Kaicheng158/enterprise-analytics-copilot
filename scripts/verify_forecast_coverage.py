"""Run C4 correction cases in fresh disposable profiles, English and Chinese."""

from scripts.verify_forecast_contract import run


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False, True):
        run(narrow, coverage=True)
