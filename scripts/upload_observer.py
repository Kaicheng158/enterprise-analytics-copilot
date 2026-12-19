"""U1. Local serial test fixtures only. Keep child imports limited to the standard library."""
from contextlib import contextmanager
from http.client import HTTPException
import json
import multiprocessing as mp
import resource
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch


PUBLIC = frozenset("""
product_validation_unavailable product_persistence_parse_unavailable product_file_invalid
product_cross_site product_authorization_changed product_resource_unavailable
product_quota_exceeded product_idempotency_conflict dataset_validation_required
auth_required auth_csrf_invalid product_request_invalid product_contract_invalid product_origin_required
product_reconciliation_required product_authorization_unavailable product_storage_unavailable
product_file_limit product_dataset_upload_disabled product_idempotency_invalid
""".split())
PARSE = frozenset("""
worker_failure parse_timeout memory_guard_unavailable resource_limit result_limit invalid_result
parsing_disabled invalid_file invalid_text unsupported_encoding invalid_csv invalid_contract invalid_input file_limit
""".split())
STAGES = frozenset("spawn liveness memory_probe memory_sample poll receive decode".split())
REASONS = frozenset("timeout eof os value other".split())


def closed(value, allowed):
    return value if type(value) is str and value in allowed else "other"


def classify(raw):
    try:
        return closed(json.loads(raw)["detail"]["code"], PUBLIC)
    except (KeyError, TypeError, ValueError, RecursionError):
        return "unclassified"


def elapsed(start):
    return round((time.monotonic() - start) * 1000)


def rss_kib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 if sys.platform == "darwin" else 1)


class SampledProcess(mp.context.SpawnProcess):
    """Observe the original spawn target. A parent cleanup signal need not indicate failure."""

    def run(self):
        self.samples[0] = round(time.process_time() * 1000)
        self.samples[1] = rss_kib()
        try:
            super().run()
        finally:
            self.samples[2] = round(time.process_time() * 1000)
            self.samples[3] = rss_kib()

    def terminate(self):
        self.samples[4] = 1
        super().terminate()

    def kill(self):
        self.samples[4] = 2
        super().kill()

    def close(self):
        self.samples[5] = self.exitcode
        super().close()


def parser(original, phase, event):
    from backend.datasets import service
    from backend.datasets.parser import ParseFailure

    def measured(*args, **kwargs):
        start = time.monotonic()
        item = dict(phase=phase, result="interrupted")
        event["parses"].append(item)
        samples = mp.get_context("spawn").RawArray("q", [-1, -1, -1, -1, 0, -999])

        def context(method):
            assert method == "spawn"
            ctx = mp.get_context(method)

            def process(**opts):
                child = SampledProcess(**opts)
                child.samples = samples
                return child

            return SimpleNamespace(Pipe=ctx.Pipe, Process=process)

        try:
            with patch.object(service, "mp", SimpleNamespace(get_context=context)):
                value = original(*args, **kwargs)
            item["result"] = "ok"
            return value
        except ParseFailure as exc:
            item["result"] = closed(exc.code, PARSE)
            for name, allowed in (("worker_stage", STAGES), ("worker_reason", REASONS)):
                if hasattr(exc, name):
                    item[name] = closed(getattr(exc, name), allowed)
            raise
        finally:
            item["ms"] = elapsed(start)
            for key, val in zip(("entry_cpu_ms", "entry_kib", "end_cpu_ms", "peak_kib"), samples):
                if val >= 0:
                    item[key] = val
            if samples[5] != -999:
                item.update(exit=samples[5], cleanup=("none", "terminate", "kill")[samples[4]])

    return measured


@contextmanager
def upload(row, revision):
    """One serial setup POST per scope. Never read a successful body or replay a request."""
    from backend.datasets import persistence
    from backend.product_facade import datasets
    from scripts import verify_regions

    event = dict(revision=revision, status=None, result="prepare", parses=[])
    row.setdefault("uploads", []).append(event)
    start = time.monotonic()

    class Connection(verify_regions.HTTPConnection):
        def request(self, *args, **kwargs):
            event["result"] = "send"
            super().request(*args, **kwargs)
            event["result"] = "response"

        def getresponse(self):
            response = super().getresponse()
            event.update(status=response.status, headers_ms=elapsed(start), result="contract")
            if response.status not in (200, 201):
                # The caller rejects this status before consuming the body.
                event["result"] = "unclassified"
                try:
                    event["result"] = classify(response.read(4096))
                except (OSError, HTTPException):
                    event["result"] = "unreadable"
            return response

    try:
        with patch.object(verify_regions, "HTTPConnection", Connection), \
                patch.object(datasets, "parse_file", parser(datasets.parse_file, "validation", event)), \
                patch.object(persistence, "parse_file", parser(persistence.parse_file, "persistence", event)):
            yield
            event["result"] = "ok"
    finally:
        event["ms"] = elapsed(start)
