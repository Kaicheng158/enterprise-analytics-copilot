"""SP1. Retain SG's actual signed API, Chrome rendering and export checks."""
from scripts.verify_scope_generalization import run


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False, True):
        run(narrow, planned=True)
