"""Serve the Studio weekly component against the synthetic ASGI fixture on loopback.

For a browser already available to the developer. No Docker, model, live account,
or installed browser driver required. This is not the authenticated Studio gate.
"""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re

from scripts.verify_weekly import FIELDS, specimen, third_week
from tests.test_weekly import WeeklyTests
from tests.test_weekly_revisions import january_followup, set_format


STUDIO = Path(__file__).resolve().parents[1] / "frontend/studio"
PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Studio · Synthetic weekly check</title>
<link rel="stylesheet" href="/studio.css"><link rel="stylesheet" href="/practice.css">
<main class="page">
  <header class="between wrap">
    <strong>Analytics Copilot</strong>
    <nav><a href="/en">English</a> · <a href="/">中文</a></nav>
  </header>
  <section id="practice" aria-label="Synthetic practice"></section>
  <section id="localTables" class="workbench"><div class="rawTitle"></div></section>
</main>
<script type="module" src="/test.js"></script></html>"""
DRIVER = """
import {mountWeekly} from "/weekly.js";
const allowed = new Set(FIXTURE_DIGESTS);
async function known(data) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return allowed.has(Array.from(hash, n => n.toString(16).padStart(2, "0")).join(""));
}
async function request(path, options) {
  const data = await options.body.arrayBuffer();
  const split = JSON.parse(options.headers["X-Weekly"]).split;
  if (!(split ? await known(data.slice(0, split)) && await known(data.slice(split)) : await known(data))) {
    throw Object.assign(new Error(), {code:"weekly_format"});
  }
  const response = await fetch(path, {...options, credentials:"omit", cache:"no-store"});
  const payload = await response.json();
  if (!response.ok) throw Object.assign(new Error(), {code:payload.detail, status:response.status});
  return payload;
}
mountWeekly(document.getElementById("localTables"), request, () => true);
import {practice} from "/practice.js";
practice();
"""


def fixtures(case):
    paths = [case.source().rename(case.root / "six.csv")]
    for name, kind, value in (("boolean", "b", "0"), ("loss", "n", "100"),
                              ("zero", "n", "0"), ("missing", "n", "")):
        paths.append(case.typed_week(kind=kind, value=value).rename(case.root / (name + ".xlsx")))
    case.data = [FIELDS, *specimen(6, "action")]
    paths.append(case.source().rename(case.root / "practice.csv"))
    case.data = third_week()
    paths.append(case.source().rename(case.root / "next.csv"))
    for style in (14, 164):
        path = set_format(case.typed_week(), "G9", style, "46027")
        paths.append(path.rename(case.root / f"date-{style}.xlsx"))
    case.data = january_followup()
    paths.append(case.source("xlsx").rename(case.root / "gap-g5.xlsx"))
    case.data[4][6] = "11"
    paths.append(case.source("xlsx").rename(case.root / "fixed-g5.xlsx"))
    path = set_format(case.source("xlsx"), "G5", 14, "46027")
    paths.append(path.rename(case.root / "date-g5.xlsx"))
    return paths


@contextmanager
def isolated_server():
    case = WeeklyTests()
    case.setUp()
    try:
        files = fixtures(case)
        bodies = {p.read_bytes(): p.suffix[1:] for p in files}
        post, _ = case.api()
        hashes = [sha256(data).hexdigest() for data in bodies]
        assets = {
            "/": ("text/html", PAGE.encode()),
            "/en": ("text/html", PAGE.replace('lang="zh-CN"', 'lang="en"').encode()),
            "/test.js": ("text/javascript", DRIVER.replace("FIXTURE_DIGESTS", json.dumps(hashes)).encode()),
        }
        for name in ("practice.js", "practice.css"):
            mime = "text/css" if name.endswith(".css") else "text/javascript"
            assets["/" + name] = (mime, Path(__file__).with_name(name).read_bytes())
        for path in files:
            if path.name in ("practice.csv", "next.csv"):
                assets["/" + path.name] = ("text/csv", path.read_bytes())
        for name in ("weekly.js", "weekly-review.js", "weekly-journal.js", "weekly-insights.js", "weekly-fields.js", "weekly-reminder.js", "weekly-monitor.js", "views.js", "orbit.js", "art.js", "studio.css", "weekly.css",
                     "shell.css", "raw.css", "project-controls.css", "workbench.css", "collections.css"):
            mime = "text/css" if name.endswith(".css") else "text/javascript"
            assets["/" + name] = (mime, (STUDIO / name).read_bytes())

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass

            def reply(self, status, mime, body):
                self.send_response(status)
                self.send_header("Content-Type", mime + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.headers.get("Host") != host or self.path not in assets:
                    return self.send_error(404)
                self.reply(200, *assets[self.path])

            def do_POST(self):
                route = re.fullmatch(r"/weekly/(xlsx|csv)/(inspect|check|evidence|followup)", self.path)
                if (not route or self.headers.get("Host") != host or self.headers.get("Origin") != origin
                        or self.headers.get("Content-Type") != "application/octet-stream"
                        or self.headers.get("Transfer-Encoding") or len(self.headers.get_all("X-Weekly", [])) != 1):
                    return self.send_error(403)
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    options = self.headers["X-Weekly"]
                    if not 0 < length <= 2 * max(map(len, bodies)) or len(options) > 1024:
                        return self.send_error(413)
                    options = json.loads(options)
                except (ValueError, RecursionError):
                    return self.send_error(400)
                data = self.rfile.read(length)
                fmt, op = route.groups()
                if len(data) != length or not isinstance(options, dict):
                    return self.send_error(403)
                if op == "followup":
                    split = options.get("split")
                    if (type(split) is not int or not 0 < split < length or bodies.get(data[:split]) != fmt
                            or not bodies.get(data[split:]) or bodies[data[split:]] != options.get("nextFormat")):
                        return self.send_error(403)
                elif bodies.get(data) != fmt:
                    return self.send_error(403)
                result = post(op, options, data, fmt=fmt)
                print(fmt, op, result.status_code, flush=True)
                self.reply(result.status_code, "application/json", result.text.encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            # Finish in-flight work before the temporary ASGI profile is removed.
            server.daemon_threads = False
            host = f"127.0.0.1:{server.server_port}"
            origin = f"http://127.0.0.1:{server.server_port}"
            yield server, origin, files
    finally:
        case.doCleanups()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with isolated_server() as (httpd, address, inputs):
        print(address, *inputs, sep="\n", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
