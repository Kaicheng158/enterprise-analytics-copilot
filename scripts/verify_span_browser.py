"""SP2. Same signed and visual checks as SG, with PostgreSQL quota observations."""
from scripts.verify_scope_generalization import run


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False, True):
        run(narrow, planned=True, spans=True)
