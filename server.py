"""Offline LeetCode: a local web app over github.com/doocs/leetcode with a Python grader.

    python3 server.py                # serves http://127.0.0.1:8080
Env: LC_REPO (path to the doocs/leetcode clone), LC_DATA (index dir), LC_USER (your code + progress),
     LC_HOST, LC_PORT, LC_TIMEOUT (seconds per run, default 10)."""
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from lcparse import parse_custom_input

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("LC_REPO", os.path.join(HERE, "leetcode")))
DATA = os.path.abspath(os.environ.get("LC_DATA", os.path.join(HERE, "data")))
USER = os.path.abspath(os.environ.get("LC_USER", os.path.join(HERE, "user")))
HOST = os.environ.get("LC_HOST", "127.0.0.1")
PORT = int(os.environ.get("LC_PORT", "8080"))
TIMEOUT = float(os.environ.get("LC_TIMEOUT", "10"))
INDEX_PATH = os.path.join(DATA, "index.json")
RUNNER = os.path.join(HERE, "runner.py")
STATIC = os.path.join(HERE, "static")

LOCK = threading.Lock()


def ensure_index():
    if not os.path.exists(INDEX_PATH):
        if not os.path.isdir(os.path.join(REPO, "solution")):
            sys.exit("No problem repo at %s. Clone it first:\n  git clone --depth 1 "
                     "https://github.com/doocs/leetcode.git %s" % (REPO, REPO))
        import indexer
        indexer.build(REPO, INDEX_PATH)
    with open(INDEX_PATH, encoding="utf-8") as f:
        return json.load(f)["problems"]


PROBLEMS = ensure_index()
BY_ID = {p["id"]: p for p in PROBLEMS}
os.makedirs(os.path.join(USER, "solutions"), exist_ok=True)
PROGRESS_PATH = os.path.join(USER, "progress.json")


def load_progress():
    try:
        with open(PROGRESS_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


PROGRESS = load_progress()


def save_progress():
    tmp = PROGRESS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(PROGRESS, f, indent=1)
    os.replace(tmp, PROGRESS_PATH)


def code_path(pid):
    p = BY_ID[pid]
    slug = "".join(c if c.isalnum() else "_" for c in p["title"]).strip("_")[:60]
    return os.path.join(USER, "solutions", "%s_%s.py" % (pid.zfill(4), slug))


def saved_code(pid):
    try:
        with open(code_path(pid), encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def save_code(pid, code):
    with open(code_path(pid), "w", encoding="utf-8") as f:
        f.write(code)
    with LOCK:
        e = PROGRESS.setdefault(pid, {})
        e.setdefault("status", "attempted")
        e["updated"] = time.time()
        save_progress()


def summary(p):
    return {k: p[k] for k in ("id", "num", "title", "difficulty", "tags", "status", "paid")}


def run_job(p, code, custom_inputs):
    tests, parse_errors = [], []
    for e in p["examples"]:
        if e["kind"] in ("func", "design"):
            t = dict(e); t["source"] = "example"; tests.append(t)
    for i, text in enumerate(custom_inputs):
        if not text.strip():
            continue
        try:
            t = parse_custom_input(text, p["kind"]); t["source"] = "custom"; tests.append(t)
        except Exception as ex:
            parse_errors.append("Custom test %d: couldn't parse input (%s)" % (i + 1, ex))
    with open(os.path.join(REPO, p["dir"], "Solution.py"), encoding="utf-8") as f:
        ref = f.read()
    job = {"user_code": code, "ref_code": ref, "entry_class": p["entry_class"],
           "entry_method": p["entry_method"], "tests": tests}
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, RUNNER], input=json.dumps(job), capture_output=True,
                           text=True, timeout=TIMEOUT, cwd=HERE)
    except subprocess.TimeoutExpired:
        return {"verdict": "Time Limit Exceeded",
                "message": "Your code ran for more than %gs (all tests combined). Look for an infinite loop "
                           "or a slow algorithm." % TIMEOUT, "tests": [], "parse_errors": parse_errors}
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"verdict": "Runtime Error", "message": (r.stderr or r.stdout)[-4000:] or "The runner crashed.",
                "tests": [], "parse_errors": parse_errors}
    if "compile_error" in res:
        return {"verdict": "Compile Error", "message": res["compile_error"], "tests": [],
                "parse_errors": parse_errors}
    for t, src in zip(res["tests"], [t["source"] for t in tests]):
        t["source"] = src
    ex = [t for t in res["tests"] if t["source"] == "example"]
    verdicts = [t["verdict"] for t in res["tests"]]
    if any(v == "error" for v in verdicts):
        verdict = "Runtime Error"
    elif any(v == "fail" for v in verdicts):
        verdict = "Wrong Answer"
    elif any(v == "pass_unordered" for v in verdicts):
        verdict = "Accepted (order ignored)"
    elif verdicts and all(v == "pass" for v in verdicts):
        verdict = "Accepted"
    else:
        verdict = "Checked"
    res.update(verdict=verdict, parse_errors=parse_errors, total_ms=round((time.time() - t0) * 1000))
    passed_examples = ex and all(t["verdict"] in ("pass", "pass_unordered") for t in ex)
    with LOCK:
        e = PROGRESS.setdefault(p["id"], {})
        e["runs"] = e.get("runs", 0) + 1
        e["updated"] = time.time()
        if passed_examples and verdict.startswith("Accepted"):
            e["status"] = "solved"
            e.setdefault("solved_at", time.time())
        else:
            e.setdefault("status", "attempted")
        save_progress()
    res["progress"] = PROGRESS.get(p["id"])
    return res


class Handler(BaseHTTPRequestHandler):
    server_version = "OfflineLC/1.0"

    def log_message(self, fmt, *args):
        if "/api/run" in (args[0] if args else ""):
            sys.stderr.write("%s\n" % (fmt % args))

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def serve_file(self, root, rel):
        path = os.path.realpath(os.path.join(root, rel))
        if not path.startswith(os.path.realpath(root) + os.sep) or not os.path.isfile(path):
            return self.send(404, {"error": "not found"})
        with open(path, "rb") as f:
            self.send(200, f.read(), mimetypes.guess_type(path)[0] or "application/octet-stream")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self.serve_file(STATIC, "index.html")
        if path == "/api/problems":
            return self.send(200, {"problems": [summary(p) for p in PROBLEMS], "progress": PROGRESS})
        if path.startswith("/api/problem/"):
            parts = path.split("/")
            pid = parts[3]
            p = BY_ID.get(pid)
            if not p:
                return self.send(404, {"error": "no such problem"})
            if len(parts) > 4 and parts[4] == "solution":
                with open(os.path.join(REPO, p["dir"], "Solution.py"), encoding="utf-8") as f:
                    return self.send(200, {"code": f.read()})
            out = dict(p)
            out["examples"] = [{"input_text": e["input_text"], "kind": e["kind"]} for e in p["examples"]]
            out["code"] = saved_code(pid)
            out["code_file"] = code_path(pid)
            out["progress"] = PROGRESS.get(pid)
            return self.send(200, out)
        if path.startswith("/repo/solution/"):
            return self.serve_file(os.path.join(REPO, "solution"), path[len("/repo/solution/"):])
        if path.startswith("/static/"):
            return self.serve_file(STATIC, path[len("/static/"):])
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            b = self.body()
        except Exception:
            return self.send(400, {"error": "bad json"})
        p = BY_ID.get(str(b.get("id")))
        if not p:
            return self.send(404, {"error": "no such problem"})
        if path == "/api/save":
            save_code(p["id"], b.get("code", ""))
            return self.send(200, {"ok": True, "progress": PROGRESS.get(p["id"])})
        if path == "/api/run":
            if p["status"] == "unsupported":
                return self.send(200, {"verdict": "Unsupported", "message": "The grader can't run this problem "
                                       "(%s). You can still solve it and compare with the reference solution."
                                       % p["status_note"], "tests": []})
            save_code(p["id"], b.get("code", ""))
            return self.send(200, run_job(p, b.get("code", ""), b.get("custom", [])))
        if path == "/api/reset":
            with LOCK:
                PROGRESS.pop(p["id"], None)
                save_progress()
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    n = sum(1 for p in PROBLEMS if p["status"] != "unsupported")
    print("Offline LeetCode: %d problems (%d with a working grader)" % (len(PROBLEMS), n))
    print("Open http://localhost:%d  (Ctrl+C to stop)" % PORT, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
