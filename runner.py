"""Runs in a subprocess. Reads a JSON job on stdin, runs the user's code and the reference
solution on each test, prints a JSON result on stdout."""
import contextlib
import copy
import inspect
import io
import json
import math
import re
import sys
import time
import traceback

sys.setrecursionlimit(100000)

PRELUDE = r'''
from typing import *
import collections, heapq, bisect, math, functools, itertools, string, re, random, operator, sys
from collections import *
from heapq import *
from bisect import *
from math import *
from functools import *
from itertools import *
from string import *
from operator import *
try:
    from sortedcontainers import SortedList, SortedDict, SortedSet
except ImportError:
    pass
inf = float("inf")

class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right
'''

PRELUDE_CODE = compile(PRELUDE, "<prelude>", "exec")


def load(code, filename):
    ns = {"__name__": "solution"}
    exec(PRELUDE_CODE, ns)
    exec(compile(code, filename, "exec"), ns)
    return ns


# ---------- conversions ----------
def to_ll(ns, vals):
    if vals is None:
        return None
    dummy = cur = ns["ListNode"]()
    for v in vals:
        cur.next = ns["ListNode"](v)
        cur = cur.next
    return dummy.next


def to_tree(ns, vals):
    if not vals or vals[0] is None:
        return None
    T = ns["TreeNode"]
    root = T(vals[0])
    q, i = [root], 1
    qi = 0
    while qi < len(q) and i < len(vals):
        node = q[qi]; qi += 1
        if i < len(vals) and vals[i] is not None:
            node.left = T(vals[i]); q.append(node.left)
        i += 1
        if i < len(vals) and vals[i] is not None:
            node.right = T(vals[i]); q.append(node.right)
        i += 1
    return root


def to_plain(x, depth=0):
    """Convert results (ListNode/TreeNode/tuples/sets) into JSON-comparable values."""
    if depth > 50:
        return repr(x)
    name = type(x).__name__
    if name == "ListNode" and hasattr(x, "next"):
        out, seen = [], 0
        while x is not None and seen < 100000:
            out.append(x.val); x = x.next; seen += 1
        return out
    if name == "TreeNode" and hasattr(x, "left"):
        out, q, qi = [], [x], 0
        while qi < len(q):
            n = q[qi]; qi += 1
            if n is None:
                out.append(None); continue
            out.append(n.val); q.append(n.left); q.append(n.right)
        while out and out[-1] is None:
            out.pop()
        return out
    if isinstance(x, (list, tuple)):
        return [to_plain(v, depth + 1) for v in x]
    if isinstance(x, (set, frozenset)):
        try:
            return sorted(to_plain(v, depth + 1) for v in x)
        except TypeError:
            return [to_plain(v, depth + 1) for v in x]
    if isinstance(x, dict):
        return {str(k): to_plain(v, depth + 1) for k, v in x.items()}
    if isinstance(x, float) and (math.isinf(x) or math.isnan(x)):
        return str(x)
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    return repr(x)


def ann_str(ann):
    return ann if isinstance(ann, str) else repr(ann)


def node_kind(ann):
    a = ann_str(ann)
    kind = "ll" if "ListNode" in a else "tree" if "TreeNode" in a else None
    is_list = bool(kind) and bool(re.match(r"(typing\.)?(List|list)\[", a.strip()))
    return kind, is_list


def convert_arg(ns, ann, val):
    kind, is_list = node_kind(ann)
    conv = to_ll if kind == "ll" else to_tree if kind == "tree" else None
    if conv is None or not isinstance(val, list):
        return val
    if is_list:
        return [conv(ns, v) for v in val]
    return conv(ns, val)


def plain_node(ann, x):
    """to_plain, but an empty linked list / tree comes back as [] instead of null."""
    if x is None and node_kind(ann)[0]:
        return []
    return to_plain(x)


# ---------- comparison ----------
def equal(a, b, tol=1e-5):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, float) or isinstance(b, float):
            return math.isclose(a, b, rel_tol=tol, abs_tol=tol)
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y, tol) for x, y in zip(a, b))
    return a == b


def canon(x):
    if isinstance(x, list):
        items = [canon(v) for v in x]
        try:
            return sorted(items, key=lambda v: json.dumps(v, sort_keys=True))
        except Exception:
            return items
    return x


def equal_unordered(a, b):
    return isinstance(a, list) and isinstance(b, list) and equal(canon(a), canon(b))


# ---------- running ----------
def pick_method(ns, cls_name, method, argnames):
    cls = ns.get(cls_name)
    if cls is None:
        raise NameError("class %s is not defined" % cls_name)
    obj = cls()
    if method:
        return getattr(obj, method)
    best, score = None, -1
    for name, fn in inspect.getmembers(obj, predicate=inspect.ismethod):
        if name.startswith("_"):
            continue
        params = list(inspect.signature(fn).parameters)
        s = len(set(params) & set(argnames)) * 10 - abs(len(params) - len(argnames))
        if s > score:
            best, score = fn, s
    if best is None:
        raise NameError("no public method on %s" % cls_name)
    return best


def ann_lookup(fn, ref_fn):
    """Annotations for fn's params + return, falling back to the reference method's (by position)."""
    sig = inspect.signature(fn)
    params = list(sig.parameters.values())
    rparams, rret = [], inspect.Signature.empty
    if ref_fn is not None:
        try:
            rs = inspect.signature(ref_fn)
            rparams, rret = list(rs.parameters.values()), rs.return_annotation
        except (TypeError, ValueError):
            pass
    anns = []
    for i, p in enumerate(params):
        a = p.annotation
        if (a is inspect.Parameter.empty or not node_kind(a)[0]) and i < len(rparams):
            ra = rparams[i].annotation
            if node_kind(ra)[0]:
                a = ra
        anns.append(a)
    ret = sig.return_annotation
    if (ret is inspect.Signature.empty or not node_kind(ret)[0]) and node_kind(rret)[0]:
        ret = rret
    return params, anns, ret


def run_func(ns, job, test, ref_ns=None):
    names = [k for k, _ in test["args"]]
    fn = pick_method(ns, job["entry_class"], job.get("entry_method"), names)
    ref_fn = None
    if ref_ns is not None and ref_ns is not ns:
        try:
            ref_fn = pick_method(ref_ns, job["entry_class"], job.get("entry_method"), names)
        except Exception:
            pass
    params, anns, ret_ann = ann_lookup(fn, ref_fn)
    pann = dict(zip([p.name for p in params], anns))
    raw = copy.deepcopy([v for _, v in test["args"]])
    by_name = dict(zip(names, raw))
    if all(p.name in by_name for p in params):
        ordered = [(p, by_name[p.name]) for p in params]
    else:
        ordered = list(zip(params, raw))
    args = [convert_arg(ns, pann[p.name], v) for p, v in ordered]
    buf = io.StringIO()
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(buf):
        ret = fn(*args)
    dt = time.perf_counter() - t0
    out = plain_node(ret_ann, ret)
    mutated = [plain_node(pann[p.name], a) for (p, _), a in zip(ordered, args)]
    return {"output": out, "mutated": mutated, "stdout": buf.getvalue()[-4000:], "ms": round(dt * 1000, 2),
            "returns_none": ret is None}


def run_design(ns, job, test, ref_ns=None):
    ops, op_args = test["ops"], copy.deepcopy(test["op_args"])
    cls = ns.get(ops[0])
    if cls is None:
        raise NameError("class %s is not defined" % ops[0])
    buf = io.StringIO()
    t0 = time.perf_counter()
    outs = []
    with contextlib.redirect_stdout(buf):
        rcls = ref_ns.get(ops[0]) if ref_ns is not None and ref_ns is not ns else None
        ps, anns, _ = ann_lookup(cls.__init__, rcls.__init__ if rcls else None)
        obj = cls(*[convert_arg(ns, a, v) for a, v in zip(anns[1:], op_args[0])])
        outs.append(None)
        for op, a in zip(ops[1:], op_args[1:]):
            m = getattr(obj, op)
            ps, anns, ret_ann = ann_lookup(m, getattr(rcls, op, None) if rcls else None)
            if anns and ps and ps[0].name == "self":
                anns = anns[1:]
            a = [convert_arg(ns, an, v) for an, v in zip(anns, a)] + a[len(anns):]
            outs.append(plain_node(ret_ann, m(*a)))
    dt = time.perf_counter() - t0
    return {"output": outs, "mutated": [], "stdout": buf.getvalue()[-4000:], "ms": round(dt * 1000, 2),
            "returns_none": False}


def user_tb():
    """Traceback limited to frames in the user's file (or the reference file)."""
    et, ev, tb = sys.exc_info()
    frames = [f for f in traceback.extract_tb(tb) if f.filename in ("solution.py", "reference.py")]
    out = "Traceback (most recent call last):\n" + "".join(traceback.format_list(frames)) if frames else ""
    return (out + "".join(traceback.format_exception_only(et, ev))).strip()


def run_one(ns, job, test, filename, ref_ns=None):
    try:
        if test["kind"] == "design":
            return run_design(ns, job, test, ref_ns)
        return run_func(ns, job, test, ref_ns)
    except RecursionError:
        return {"error": "RecursionError: maximum recursion depth exceeded"}
    except Exception:
        return {"error": user_tb()[-4000:]}


def judge(test, user, ref):
    """Decide pass/fail. Returns (verdict, note, expected)."""
    expected = ref.get("output") if ref and "error" not in ref else None
    if "error" in user:
        return "error", "", expected
    candidates = []
    if ref and "error" not in ref:
        r_out, u_out = ref["output"], user["output"]
        if ref.get("returns_none") and test["kind"] == "func":
            # in-place problem: compare mutated arguments
            if equal(user["mutated"], ref["mutated"]):
                return "pass", "", ref["mutated"][0] if ref["mutated"] else None
            if test.get("has_expected") and user["mutated"] and equal(user["mutated"][0], test["expected"]):
                return "pass", "", test["expected"]
            return "fail", "Compared the arguments your function modified in place.", \
                ref["mutated"][0] if ref["mutated"] else None
        if equal(u_out, r_out):
            # return k + first k elements of an in-place array (e.g. remove duplicates)
            if isinstance(r_out, int) and not isinstance(r_out, bool) and ref["mutated"] and \
                    isinstance(ref["mutated"][0], list) and test["kind"] == "func":
                um, rm = user["mutated"][0], ref["mutated"][0]
                if isinstance(um, list) and len(um) == len(rm) and um != rm:
                    if equal(um[:r_out], rm[:r_out]):
                        return "pass", "", r_out
                    if equal_unordered(um[:r_out], rm[:r_out]):
                        return "pass_unordered", "First k elements match, in a different order.", r_out
                    return "fail", "Return value is right, but the first k elements of the array are wrong: " \
                        "got %s, expected %s." % (json.dumps(um[:r_out]), json.dumps(rm[:r_out])), r_out
            return "pass", "", r_out
        candidates.append(r_out)
    if test.get("has_expected"):
        if equal(user["output"], test["expected"]):
            return "pass", "", test["expected"]
        candidates.append(test["expected"])
        if expected is None:
            expected = test["expected"]
    if not candidates:
        return "unknown", "No reference output available to compare against.", None
    for c in candidates:
        if equal_unordered(user["output"], c):
            return "pass_unordered", ("Matches if order doesn't matter. Check the problem statement: "
                                      "most problems that say 'any order' are fine."), c
    return "fail", "", expected


def main():
    job = json.load(sys.stdin)
    result = {"tests": []}
    ref_ns = user_ns = None
    if job.get("ref_code"):
        try:
            ref_ns = load(job["ref_code"], "reference.py")
        except Exception:
            result["ref_error"] = traceback.format_exc()[-2000:]
    if job.get("user_code") is not None:
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                user_ns = load(job["user_code"], "solution.py")
        except Exception:
            result["compile_error"] = user_tb()[-4000:]
            print(json.dumps(result)); return
    for test in job["tests"]:
        if test.get("kind") == "bad":
            result["tests"].append({"verdict": "skipped", "note": "Couldn't parse this example: " + test.get("error", "")})
            continue
        ref = run_one(ref_ns, job, test, "reference.py") if ref_ns else None
        if user_ns is None:  # reference-only run (used for verification / custom expected)
            entry = {"ref": ref}
            if ref and "error" not in ref and test.get("has_expected"):
                out = ref["output"]
                if ref.get("returns_none") and test["kind"] == "func" and ref["mutated"]:
                    out = ref["mutated"][0]
                entry["matches_stated"] = equal(out, test["expected"]) or equal_unordered(out, test["expected"])
            result["tests"].append(entry)
            continue
        user = run_one(user_ns, job, test, "solution.py", ref_ns)
        verdict, note, expected = judge(test, user, ref)
        shown_out = user.get("output")
        if "error" not in user and ref and "error" not in ref and ref.get("returns_none") and test["kind"] == "func":
            shown_out = user["mutated"][0] if user["mutated"] else None
        result["tests"].append({
            "verdict": verdict, "note": note, "input": test["input_text"],
            "output": shown_out, "expected": expected, "stdout": user.get("stdout", ""),
            "error": user.get("error"), "ms": user.get("ms"),
            "ref_error": ref.get("error") if ref else None,
        })
    print(json.dumps(result, default=repr))


if __name__ == "__main__":
    main()
