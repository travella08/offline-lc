"""Builds data/index.json from a clone of github.com/doocs/leetcode.

For every problem with a Python solution it parses the statement, examples and starter code, then
runs the reference solution on the examples to check the grader works for that problem."""
import ast
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from lcparse import make_starter, parse_examples

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "runner.py")


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def find_entry(src, examples):
    tree = ast.parse(src)
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    func_ex = next((e for e in examples if e.get("kind") == "func"), None)
    design_ex = next((e for e in examples if e.get("kind") == "design"), None)
    if "Solution" in classes and not (design_ex and design_ex["ops"] and design_ex["ops"][0] in classes):
        methods = [f for f in classes["Solution"].body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")]
        if not methods:
            return None, None, "func"
        names = [k for k, _ in func_ex["args"]] if func_ex else []
        def score(f):
            params = [a.arg for a in f.args.args[1:]]
            return len(set(params) & set(names)) * 10 - abs(len(params) - len(names))
        best = max(methods, key=score) if names else methods[0]
        return "Solution", best.name, "func"
    if design_ex and design_ex["ops"] and design_ex["ops"][0] in classes:
        return design_ex["ops"][0], None, "design"
    return None, None, None


def build_problem(dirpath, rel):
    readme = read(os.path.join(dirpath, "README_EN.md"))
    ref = read(os.path.join(dirpath, "Solution.py"))
    fm = re.search(r"^---\n(.*?)\n---", readme, re.S)
    meta = fm.group(1) if fm else ""
    diff = re.search(r"difficulty:\s*(\w+)", meta)
    tags = re.findall(r"^\s+-\s+(.+)$", meta, re.M)
    title_m = re.search(r"^# \[(\d+)\.\s*(.*?)\]\((.*?)\)", readme, re.M)
    if not title_m:
        return None
    desc_m = re.search(r"<!-- description:start -->(.*?)<!-- description:end -->", readme, re.S)
    desc = desc_m.group(1) if desc_m else ""
    desc = re.sub(r'https?://[^"\')\s]*?/gh/doocs/leetcode@main/(solution/[^"\')\s]+)', r"/repo/\1", desc)
    examples = parse_examples(desc)
    try:
        entry_class, entry_method, kind = find_entry(ref, examples)
    except SyntaxError:
        entry_class, entry_method, kind = None, None, None
    starter = None
    if entry_class:
        try:
            ops = {o for e in examples if e.get("kind") == "design" for o in e["ops"] if isinstance(o, str)}
            starter = make_starter(ref, entry_class, entry_method, ops or None)
        except Exception:
            starter = None
    return {
        "id": title_m.group(1), "num": int(title_m.group(1)), "title": title_m.group(2),
        "url": title_m.group(3), "difficulty": diff.group(1) if diff else "Unknown", "tags": tags,
        "dir": rel, "description": desc, "examples": examples, "kind": kind,
        "entry_class": entry_class, "entry_method": entry_method, "starter": starter or "",
        "paid": "Premium" in meta or "🔒" in readme[:500],
    }


def verify(p, repo):
    """Run the reference solution on the examples. status: verified | reference | unsupported"""
    if not p["entry_class"] or not p["examples"] or not p["starter"]:
        return "unsupported", "no runnable examples"
    good = [e for e in p["examples"] if e["kind"] in ("func", "design")]
    if not good:
        return "unsupported", "couldn't parse examples"
    job = {"ref_code": read(os.path.join(repo, p["dir"], "Solution.py")), "user_code": None,
           "entry_class": p["entry_class"], "entry_method": p["entry_method"], "tests": good}
    try:
        r = subprocess.run([sys.executable, RUNNER], input=json.dumps(job), capture_output=True,
                           text=True, timeout=20)
        res = json.loads(r.stdout)
    except Exception as e:
        return "unsupported", "reference timed out or crashed: %s" % type(e).__name__
    if "ref_error" in res:
        return "unsupported", res["ref_error"].strip().splitlines()[-1]
    stated = []
    for t in res["tests"]:
        ref = t.get("ref")
        if not ref or "error" in ref:
            return "unsupported", (ref or {}).get("error", "error").strip().splitlines()[-1]
        if "matches_stated" in t:
            stated.append(t["matches_stated"])
    if re.search(r"\brandom\b|randint|randrange|shuffle", job["ref_code"]):
        return "unsupported", "answers are random, so outputs can't be compared"
    # make sure the examples can tell a blank solution from a real one
    job2 = dict(job, user_code=p["starter"])
    try:
        r2 = json.loads(subprocess.run([sys.executable, RUNNER], input=json.dumps(job2), capture_output=True,
                                       text=True, timeout=20).stdout)
        if "compile_error" not in r2 and r2["tests"] and all(t["verdict"] in ("pass", "pass_unordered") for t in r2["tests"]):
            return "unsupported", "the examples can't tell a blank solution from a correct one"
    except Exception:
        pass
    if stated and all(stated) and len(good) == len(p["examples"]):
        return "verified", ""
    if stated and not any(stated):
        return "reference", "reference output differs from the statement's example (probably several valid answers)"
    return "reference", "graded against the reference solution"


def build(repo, out_path, workers=None):
    sol = os.path.join(repo, "solution")
    problems = []
    for bucket in sorted(os.listdir(sol)):
        bdir = os.path.join(sol, bucket)
        if not os.path.isdir(bdir):
            continue
        for name in sorted(os.listdir(bdir)):
            d = os.path.join(bdir, name)
            if os.path.isfile(os.path.join(d, "Solution.py")) and os.path.isfile(os.path.join(d, "README_EN.md")):
                try:
                    p = build_problem(d, os.path.relpath(d, repo))
                except Exception as e:  # noqa
                    print("skip", name, e, file=sys.stderr)
                    continue
                if p:
                    problems.append(p)
    print("Parsed %d problems with Python solutions. Checking the grader on each (takes a few minutes)..."
          % len(problems), flush=True)
    t0 = time.time()
    done = [0]

    def work(p):
        p["status"], p["status_note"] = verify(p, repo)
        done[0] += 1
        if done[0] % 250 == 0:
            print("  %d/%d checked" % (done[0], len(problems)), flush=True)

    with ThreadPoolExecutor(max_workers=workers or max(2, (os.cpu_count() or 2))) as ex:
        list(ex.map(work, problems))
    counts = {}
    for p in problems:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    print("Done in %.0fs: %s" % (time.time() - t0, counts), flush=True)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"problems": problems, "built": time.time()}, f)


if __name__ == "__main__":
    repo = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "leetcode")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data", "index.json")
    build(repo, out)
