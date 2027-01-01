"""Synthetic stage 0 gate. No models. Docker checks require --runtime."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(paths):
    digest = sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Include the complete offline Python suite")
    parser.add_argument("--runtime", action="store_true",
                        help="Check the browser fixture, Docker, isolated PG17 migrations and Studio login")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")

    for key, paths in (
        ("studio", [p for p in (ROOT/"frontend/studio").glob("*") if p.is_file()]),
        ("migrations", list((ROOT/"migrations").glob("*.sql"))),
        ("tables", list((ROOT/"backend/local_tables").glob("*.py"))),
    ):
        print(key, len(paths), fingerprint(paths), flush=True)
    python = [sys.executable, "-B", "-m"]
    tests = ["tests.test_weekly_journal_concurrency", "tests.test_rolling_journal", "tests.test_rolling_sales", "tests.test_rolling_routes",
             "tests.test_operating_import", "tests.test_import_adversity",
             "tests.test_operating_sales", "tests.test_operating_date_order", "tests.test_operating_detail", "tests.test_operating_preferences", "tests.test_business_pulse",
             "tests.test_governed_summary", "tests.test_weekly_actions", "tests.test_studio_practice",
             "tests.test_operating", "tests.test_enterprise_policy", "tests.test_enterprise_vault",
             "tests.test_columnar", "tests.test_product_independent", "tests.test_product_inquiry", "tests.test_demand_probe", "tests.test_studio_decisions",
             "tests.test_studio_live", "tests.test_practice_deepseek",
             "tests.test_pricing_contract", "tests.test_ranking_integrity", "tests.test_weekly",
             "tests.test_local_auth", "tests.test_brevo_delivery",
             "tests.test_weekly_mail", "tests.test_weekly_mail_render", "tests.test_weekly_smtp",
             "tests.test_weekly_feed", "tests.test_weekly_monitor",
             "tests.test_weekly_mapping", "tests.test_weekly_mapped_routes",
             "tests.test_weekly_followup", "tests.test_weekly_revisions", "tests.test_excel_date_formats",
             "tests.test_weekly_store", "tests.test_weekly_journal", "tests.test_trial_plan",
             "tests.test_import_monitor", "tests.test_table_handoff", "tests.test_import_quality",
             "tests.test_workbook_stream", "tests.test_streaming_import", "tests.test_clean_page",
             "tests.test_worker_memory", "tests.test_studio_pressure", "tests.test_table_preview", "tests.test_clean_export"]
    files = sorted((ROOT/"frontend/studio/tests").glob("*.mjs"))
    workspace = sorted((ROOT/"frontend/workspace/tests").glob("*.test.js"))
    checks = [
        ("Synthetic reconciliations", [*python, "scripts.verify_weekly"]),
        ("Pricing, ranking, weekly review, trial protocol, contention, preview and export", [*python, "unittest", *tests]),
        ("Studio and workspace", ["node", "--test", *map(str, files+workspace)]
         if files and workspace and shutil.which("node") else None),
    ]
    if args.full:
        checks.append(("All offline tests", [*python, "unittest", "discover", "-s", "tests"]))
    if args.runtime:
        checks.extend([
            ("Synthetic browser fixture and Docker preflight tests",
             [*python, "unittest", "tests.test_weekly_browser", "tests.test_studio_docker_check",
              "tests.test_studio_preview", "tests.test_studio_migrations"]),
            ("Read-only Docker preflight", [*python, "scripts.check_studio_docker"]),
        ])
    failed = []
    for name, command in checks:
        print("\n" + name, flush=True)
        if command is None or subprocess.run(command, cwd=ROOT).returncode:
            failed.append(name)
    if args.runtime:
        if failed:
            print("BLOCKED disposable PG17 checks, prerequisites failed", flush=True)
        elif subprocess.run([*python, "scripts.verify_studio_migrations"], cwd=ROOT).returncode:
            failed.append("Disposable PG17 migrations")
        elif subprocess.run([*python, "scripts.verify_weekly_journal"], cwd=ROOT).returncode:
            failed.append("Disposable weekly journal, login and restart")
        elif subprocess.run([*python, "scripts.verify_weekly_monitor"], cwd=ROOT).returncode:
            failed.append("Scheduled weekly reports, inbox and permission controls")
        elif subprocess.run([*python, "tests.weekly_schedule_pg"], cwd=ROOT).returncode:
            failed.append("Weekly timing, verified email opt-in and atomic rollback")
        elif subprocess.run([*python, "scripts.verify_weekly_actions"], cwd=ROOT).returncode:
            failed.append("Weekly actions, review and revocation")
        elif subprocess.run([*python, "scripts.verify_weekly_mail"], cwd=ROOT).returncode:
            failed.append("Verified preview mail, notifications and retry")
        elif subprocess.run([*python, "scripts.verify_registration"], cwd=ROOT).returncode:
            failed.append("Registration email proof and project subscriptions")
        elif subprocess.run([*python, "scripts.verify_product_inquiry"], cwd=ROOT).returncode:
            failed.append("Product comparison, revised goals and account isolation")
        elif subprocess.run([*python, "scripts.verify_enterprise"], cwd=ROOT).returncode:
            failed.append("Business rules, source aggregation and restore")
        elif subprocess.run([*python, "scripts.studio_preview"], cwd=ROOT).returncode:
            failed.append("Disposable Studio sync, login and restart")
        print("Interactive browser verification is separate. See docs/stage-zero.md.", flush=True)
    if failed:
        print("Failed or unavailable:", ", ".join(failed), file=sys.stderr)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
