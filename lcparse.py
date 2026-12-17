"""Parsing helpers: README examples -> structured inputs, Solution.py -> starter code."""
import ast
import html
import re

TOKEN_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\b(?:true|false|null)\b')
_LIT = {"true": "True", "false": "False", "null": "None"}


def parse_value(s):
    """Parse a LeetCode-style literal (JSON-ish, may use null/true/false)."""
    s = s.strip().rstrip(",").strip()
    if not s:
        raise ValueError("empty value")
    py = TOKEN_RE.sub(lambda m: _LIT.get(m.group(0), m.group(0)), s)
    v = ast.literal_eval(py)
    _check(v)
    return v


def _check(v):
    if isinstance(v, (list, tuple)):
        for x in v:
            _check(x)
    elif not (v is None or isinstance(v, (bool, int, float, str))):
        raise ValueError("unsupported literal type %s" % type(v).__name__)


def split_assignments(s):
    """'nums = [1,2], target = 9' -> [('nums','[1,2]'), ('target','9')]"""
    parts, depth, cur, i, quote = [], 0, [], 0, None
    while i < len(s):
        c = s[i]
        if quote:
            cur.append(c)
            if c == "\\" and i + 1 < len(s):
                cur.append(s[i + 1]); i += 2; continue
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c; cur.append(c)
        elif c in "[({":
            depth += 1; cur.append(c)
        elif c in "])}":
            depth -= 1; cur.append(c)
        elif c == "," and depth == 0 and re.match(r"\s*[A-Za-z_]\w*\s*=", s[i + 1:]):
            parts.append("".join(cur)); cur = []
        else:
            cur.append(c)
        i += 1
    parts.append("".join(cur))
    out = []
    for p in parts:
        m = re.match(r"\s*([A-Za-z_]\w*)\s*=\s*(.*)$", p, re.S)
        if not m:
            raise ValueError("not an assignment: %r" % p)
        out.append((m.group(1), m.group(2).strip()))
    return out


def html_to_text(h):
    h = re.sub(r"<br\s*/?>", "\n", h, flags=re.I)
    h = re.sub(r"</(p|pre|div|li)>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", "", h)
    return html.unescape(h).replace("\xa0", " ")


EX_RE = re.compile(
    r"Input:?[ \t]*\n?(.*?)\n?\s*Output:?[ \t]*\n?(.*?)"
    r"(?=\n\s*(?:Explanation|Example|Constraints|Note|Input)\b|\n\s*\n|\Z)",
    re.S,
)


def parse_examples(desc_html):
    """Return list of {'kind': 'func'|'design', 'input_text', 'args'/'ops', 'expected' (or None)}."""
    text = html_to_text(desc_html)
    examples = []
    for m in EX_RE.finditer(text):
        inp, out = m.group(1).strip(), m.group(2).strip()
        ex = {"input_text": inp, "output_text": out, "expected": None, "has_expected": False}
        try:
            if inp.startswith("["):  # design problem: two arrays on separate lines
                lines = [l for l in inp.splitlines() if l.strip()]
                if len(lines) < 2:
                    raise ValueError("design input needs 2 lines")
                ex["kind"] = "design"
                ex["ops"] = parse_value(lines[0])
                ex["op_args"] = parse_value(" ".join(lines[1:]))
            else:
                ex["kind"] = "func"
                ex["args"] = [[k, parse_value(v)] for k, v in split_assignments(inp)]
        except Exception as e:  # noqa
            ex["kind"] = "bad"
            ex["error"] = str(e)
        try:
            ex["expected"] = parse_value(out)
            ex["has_expected"] = True
        except Exception:
            try:
                ex["expected"] = parse_value(out.splitlines()[0])
                ex["has_expected"] = True
            except Exception:
                pass
        examples.append(ex)
    return examples


def parse_custom_input(text, kind):
    text = text.strip()
    if kind == "design":
        lines = [l for l in text.splitlines() if l.strip()]
        return {"kind": "design", "input_text": text, "ops": parse_value(lines[0]),
                "op_args": parse_value(" ".join(lines[1:])), "has_expected": False, "expected": None}
    return {"kind": "func", "input_text": text, "has_expected": False, "expected": None,
            "args": [[k, parse_value(v)] for k, v in split_assignments(text)]}


def make_starter(src, entry_class, entry_method, allowed=None):
    """Strip method bodies from the reference solution, keeping signatures and header comments."""
    tree = ast.parse(src)
    lines = src.splitlines()
    header = []
    for l in lines:
        if l.startswith("#") or not l.strip():
            header.append(l)
        else:
            break
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == entry_class), None)
    if cls is None:
        return None
    out = header + [lines[cls.lineno - 1 if not cls.decorator_list else cls.decorator_list[0].lineno - 1]]
    for fn in cls.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if entry_method and fn.name != entry_method:
            continue
        if not entry_method and fn.name.startswith("_") and fn.name != "__init__":
            continue
        if allowed and fn.name != "__init__" and fn.name not in allowed:
            continue
        start = (fn.decorator_list[0].lineno if fn.decorator_list else fn.lineno) - 1
        body0 = fn.body[0]
        first = min([body0.lineno] + [d.lineno for d in getattr(body0, "decorator_list", [])])
        end = first - 1
        sig = lines[start:end]
        indent = " " * (fn.col_offset + 4)
        out += sig + [indent + "pass", ""]
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + "\n"
