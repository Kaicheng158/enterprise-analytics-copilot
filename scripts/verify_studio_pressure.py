"""Bounded loopback-only pressure and isolation checks using a disposable Studio."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import io
import json
from math import ceil
from pathlib import Path
import sqlite3
from tempfile import gettempdir
from threading import Event, Lock, Thread
from time import monotonic, sleep, time
from unittest.mock import patch
from uuid import uuid4

import uvicorn

from backend.local_tables import hybrid_budget, live_studio, model_access
from backend.local_tables.hybrid_budget import create
from backend.local_tables.live_evidence import catalog
from scripts.local_tables import isolated, state
from scripts.verify_studio_hybrid import ACCESS, DEMAND, prepared
from scripts.verify_tables import LocalSession, project
from tests.test_studio_live import PLAN, fixture

PORT = 18837
ORIGIN = f"http://127.0.0.1:{PORT}"
USERS = 8


def question(i, turn):
    return f"{DEMAND} {i * 10 + turn}"


class Provider:
    """Gate the first wave so all eight reservations overlap deterministically."""

    def __init__(self, source):
        self.key = "sk-" + uuid4().hex
        self.catalog = catalog(fixture(source))
        self.sent = []
        self.lock = Lock()
        self.full = Event()
        self.release = Event()

    def open(self, request, timeout):
        assert request.full_url == live_studio.ENDPOINT and timeout == 30
        assert request.get_header("Authorization") == "Bearer " + self.key
        system, user = json.loads(request.data)["messages"]
        assert system == dict(role="system", content=live_studio.PROMPT)
        assert set(user) == {"role", "content"} and user["role"] == "user"
        payload = json.loads(user["content"])
        q = payload["question"]
        assert payload == dict(question=q, catalog=self.catalog)
        assert q in {question(i, n) for i in range(USERS) for n in range(1, 6)}
        assert self.key.encode() not in request.data
        with self.lock:
            self.sent.append(q)
            assert len(self.sent) <= 20 and self.sent.count(q) == 1
            if len(self.sent) == USERS:
                self.full.set()
        assert self.release.wait(15)
        choice = dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(PLAN)))
        usage = dict(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        return io.BytesIO(json.dumps(dict(model="deepseek-flash", id="mock",
                                          choices=[choice], usage=usage)).encode())


def ledger(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT owner,state,personal FROM attempts").fetchall()
        assert not any(personal for _, _, personal in rows)
        return Counter(status for _, status, _ in rows), sorted(Counter(owner for owner, _, _ in rows).values())


def timings(label, values):
    ordered = sorted(values)
    median, p95 = [ordered[ceil(p * len(ordered)) - 1] for p in (.5, .95)]
    print(f"{label}: n={len(values)} p50={median:.1f} p95={p95:.1f} max={ordered[-1]:.1f} ms", flush=True)


@contextmanager
def observe_transactions():
    """Observe the ledger without altering lock behavior or recording user IDs."""
    original = hybrid_budget._transaction
    samples = defaultdict(list)
    lock = Lock()

    @contextmanager
    def observed(*args, **kwargs):
        start = monotonic()
        entered = None
        try:
            with original(*args, **kwargs) as pair:
                entered = monotonic()
                yield pair
        finally:
            end = monotonic()
            with lock:
                if entered is None:
                    samples["ledger-entry-failed"].append((end - start) * 1000)
                else:
                    samples["ledger-entry"].append((entered - start) * 1000)
                    samples["ledger-held"].append((end - entered) * 1000)

    try:
        with patch.object(hybrid_budget, "_transaction", observed):
            yield
    finally:
        for label, values in sorted(samples.items()):
            timings(label, values)


def verify(source, provider, access):
    clients = [LocalSession("qa-" + uuid4().hex[:15] + "@example.com") for _ in range(USERS)]
    versions = [c.call(ACCESS)["version"] for c in clients]
    paths = [prepared(c, f"Trial {i}", source, versions[i]) for i, c in enumerate(clients)]
    assert ledger(access.path) == ({}, [])
    print("Eight synthetic files ready", flush=True)
    samples = defaultdict(list)
    lock = Lock()

    def measure(label, client, path, body, statuses):
        start = monotonic()
        try:
            reply = client.call(path, body, expected=statuses)
            assert provider.key not in str(reply)
        except Exception:
            print("Failed phase", label, "mock count", len(provider.sent),
                  "reservations", ledger(access.path), flush=True)
            raise
        elapsed = (monotonic() - start) * 1000
        with lock:
            samples[label].append(elapsed)
        return reply

    def body(i, n):
        return dict(live=True, previous=None, funding="platform", access_version=versions[i], text=question(i, n))

    def ask(i, n, phase="new", code=None):
        statuses = {"live_busy": (429,), "live_quota": (503,), "race": (200, 429)}
        r = measure(phase, clients[i], paths[i] + "/ask", body(i, n), statuses.get(code, (200,)))
        if code == "race":
            code = "site_quota" if "detail" in r else None
        if code:
            assert r == {"detail": code}
            return None
        assert set(r["planning"]) == {"provider", "model", "specialist"} and r["context"] == {}
        assert r["rows"] == 144 and r["panels"][0]["metric"] == "units"
        assert "C (720.00)" in r["insights"][0][0]
        return r["turn"]

    with ThreadPoolExecutor(max_workers=2 * USERS) as pool:
        def wave(n, phase, indices=range(USERS), code=None):
            jobs = [pool.submit(ask, i, n, phase, code) for i in indices]
            return [job.result(timeout=25) for job in jobs]

        waiting = [pool.submit(ask, i, 1, "held") for i in range(USERS)]
        try:
            if not provider.full.wait(12):
                print("Provider arrival count", len(provider.sent), ledger(access.path), flush=True)
                for job in waiting:
                    if job.done():
                        job.result()
                raise TimeoutError("incomplete provider wave")
            assert ledger(access.path) == ({"pending": USERS}, [1] * USERS)
            wave(1, "overlap", code="live_busy")
            assert ledger(access.path) == ({"pending": USERS}, [1] * USERS)
        finally:
            provider.release.set()
        turns = [job.result(timeout=25) for job in waiting]
        assert len(set(turns)) == USERS
        assert wave(1, "replay") == turns
        assert len(provider.sent) == USERS
        print("Eight overlapping reservations, busy denials and completed replays passed", flush=True)

        # Same bytes, distinct owners and project IDs. Try a known turn with
        # a different account and a different project under the right account.
        alternate = project(clients[0], "Separate scope")
        wrong = f"/product-api/v2/projects/{alternate}/tables/" + paths[0].rsplit("/", 1)[1]
        reads = ("", "/preview", "/preview?view=cleaned", "/cleaned.csv?sheet=0",
                 "/cleaned.tsv?sheet=0", "/cleaned.xlsx", "/cleaned.json", "/cleaned.csv.zip",
                 "/cleaned.tsv.zip", "/history", "/history?turn=" + turns[0])
        with ThreadPoolExecutor(max_workers=USERS) as readers:
            jobs = []
            for i, path in ((1, paths[0]), (0, wrong)):
                checks = [(suffix, None) for suffix in reads]
                checks.extend([("/presentation", dict(keys=[turns[0]])), ("/ask", body(i, 2))])
                for suffix, request in checks:
                    jobs.append(readers.submit(measure, "isolated", clients[i], path + suffix, request, (404,)))
            for job in jobs:
                error = job.result(timeout=25)
                assert set(error) == {"detail"} and turns[0] not in str(error) and DEMAND not in str(error)
        assert len(jobs) == 26 and len(provider.sent) == USERS
        assert ledger(access.path) == ({"ready": USERS}, [1] * USERS)
        assert clients[0].call(wrong.rsplit("/", 1)[0])["ids"] == []
        print("26 account and project denials without reservation passed", flush=True)

        expected = [[[turn, question(i, 1)]] for i, turn in enumerate(turns)]
        for n in range(2, 6):
            expected[0].append([ask(0, n), question(0, n)])
        ask(0, 6, "account-limit", "live_quota")
        assert len(provider.sent) == 12
        rest = range(1, USERS)
        for i, turn in enumerate(wave(2, "new", rest), 1):
            expected[i].append([turn, question(i, 2)])
        assert ledger(access.path) == ({"ready": 19}, [2] * 7 + [5])
        race = wave(3, "site-race", rest, "race")
        assert race.count(None) == 6
        for i, turn in enumerate(race, 1):
            if turn:
                expected[i].append([turn, question(i, 3)])
        assert ask(0, 1, "replay") == turns[0]
        assert not access.inflight
        for i, c in enumerate(clients):
            assert c.call(ACCESS)["platform"] == {"status": "site_quota", "remaining": 0}
            base, uid = paths[i].rsplit("/", 1)
            assert c.call(base)["ids"] == [uid]
            history = c.call(paths[i] + "/history")
            assert history["turns"] == expected[i] and history["reply"]["turn"] == expected[i][-1][0]
        assert ledger(access.path) == ({"ready": 20}, [2] * 6 + [3, 5])
        assert sorted(provider.sent) == sorted(q for rows in expected for _, q in rows)
        assert provider.key.encode() not in access.path.read_bytes()

    assert sum(map(len, samples.values())) == 44 + 26
    for phase, values in sorted(samples.items()):
        timings(phase, values)
    print("44 asks, 20 mock sends, 9 replays, 15 controlled denials, 26 isolation checks, 0 spills")


@contextmanager
def disposable():
    # Keep the fixture's temporary-profile identity, changing only its web port.
    original = state.free

    def origin(profile):
        assert profile.root.parent == Path(gettempdir()).resolve()
        assert profile.root.name.startswith("eac-studio-p1-") and state.profile_port(profile.root) == 8836
        return ORIGIN

    with (patch.object(state, "free", lambda n: original(PORT if n == 8836 else n)),
          patch.object(state.StudioProfile, "origin", property(origin)),
          patch.object(LocalSession, "port", PORT), patch.object(LocalSession, "origin", ORIGIN),
          isolated() as p, state.exclusive(p.root)):
        assert p.origin == LocalSession.origin == ORIGIN
        yield p


def main():
    if not __debug__:
        raise RuntimeError("Checks must be enabled")
    with disposable() as p:
        path = p.root / "qa" / "usage.sqlite"
        create(path, p.root, expires=int(time()) + 3600, daily=20, total=50)
        source = p.root / "trial.xlsx"
        provider = Provider(source)
        settings = live_studio.DeepSeekPlannerSettings(enabled=True, api_key=provider.key)
        access = model_access.ModelAccess(p, settings, path)
        with (patch.object(live_studio, "build_opener", return_value=provider),
              patch.object(model_access, "configured_access", return_value=access)):
            app = state.application(p, local_tables=True)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                proxy_headers=False, access_log=False, log_level="error"))
            worker = Thread(target=server.run, daemon=True)
            worker.start()
            try:
                for _ in range(120):
                    if server.started:
                        break
                    sleep(.05)
                assert server.started and worker.is_alive()
                with observe_transactions():
                    verify(source, provider, access)
            finally:
                server.should_exit = True
                worker.join(15)
                assert not worker.is_alive()


if __name__ == "__main__":
    main()
