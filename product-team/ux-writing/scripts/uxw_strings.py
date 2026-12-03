"""
Strings-file extractor for the ux-writing tools: a JSON object or a YAML subset (nested `key: value`,
`- item`, quoted values, `|` and `>` blocks). The kind of each string comes from its key path
(`errors.save_failed` is an error, `empty.clients.cta` a button); line numbers point at the value.

Not a command itself; uxw_extract.extract() calls these.
"""

import json
import re
from typing import Any, Dict, List, Tuple

from uxw_cli import InputError
from uxw_model import Doc, Entry, Group, EMPTY_TEXT, has_words

GENERIC_KEYS = {"empty", "no", "text", "message", "title", "body", "description", "heading", "state",
                "cta", "action", "button", "btn", "label"}


def tokens(s: str) -> List[str]:
    return [t.lower() for t in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", s)]


BTN = {"button", "btn", "cta", "action", "submit", "cancel", "confirm", "ok", "dismiss", "retry", "accept", "decline"}
CARD = {"title", "heading", "message", "body", "description", "detail", "text", "hint", "header"}


def kind_for(path: List[str], text: str) -> str:
    last = set(tokens(path[-1] if not path[-1].isdigit() or len(path) < 2 else path[-2]))
    allt = set(t for p in path for t in tokens(p))
    if "placeholder" in last:
        return "placeholder"
    if last & BTN:
        return "button"
    if last & {"link", "href", "anchor"}:
        return "link"
    if last & {"label", "field"}:
        return "label"
    if allt & {"error", "errors", "err", "invalid", "failure", "failed", "fail", "warning", "alert", "wrong"}:
        return "error"
    if allt & {"empty", "noresults", "zero", "blank"} or EMPTY_TEXT.match(text):
        return "empty"
    if last & {"title", "heading", "header", "headline", "h1", "h2", "h3"}:
        return "heading"
    return "text"


def flatten(obj: Any, path: List[str], out: List[Tuple[List[str], str]]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten(v, path + [str(k)], out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            flatten(v, path + [str(i)], out)
    elif isinstance(obj, str) and path and has_words(obj):
        out.append((path, obj))


def unq(v: str) -> str:
    v = v.strip()
    if v[:1] in "\"'":
        q, j = v[0], 1
        while j < len(v) and v[j] != q:
            j += 2 if (q == '"' and v[j] == "\\") else 1
        body = v[1:j]
        return body.replace('\\"', '"') if q == '"' else body.replace("''", "'")
    return re.sub(r"\s+#.*$", "", v)


def parse_yaml_lite(raw: str) -> Tuple[List[Tuple[List[str], str, int]], int]:
    leaves: List[Tuple[List[str], str, int]] = []
    stack: List[Tuple[int, str]] = []
    counters: Dict[Tuple[str, ...], int] = {}
    lines, bad, i = raw.splitlines(), 0, 0
    while i < len(lines):
        ln = lines[i]
        i += 1
        s = ln.strip()
        if not s or s.startswith("#") or s == "---":
            continue
        indent = len(ln) - len(ln.lstrip(" "))
        while stack and stack[-1][0] >= indent:
            stack.pop()
        path = [k for _, k in stack]
        item = re.match(r"^-\s+(.*)$", s)
        if item:
            idx = counters.get(tuple(path), 0)
            counters[tuple(path)] = idx + 1
            leaves.append((path + [str(idx)], unq(item.group(1)), i))
            continue
        kv = re.match(r"""^("[^"]+"|'[^']+'|[^:#]+?)\s*:(?:\s+(.*))?$""", s)
        if not kv:
            bad += 1
            continue
        key, val = unq(kv.group(1)), (kv.group(2) or "").strip()
        if not val:
            stack.append((indent, key))
        elif re.fullmatch(r"[|>][+-]?", val):
            block = []
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip(" ")) > indent):
                block.append(lines[i].strip())
                i += 1
            leaves.append((path + [key], " ".join(b for b in block if b), i - len(block)))
        elif not re.fullmatch(r"-?\d+(\.\d+)?|true|false|null|~", val, re.I):
            leaves.append((path + [key], unq(val), i))
    return [(p, v, n) for p, v, n in leaves if has_words(v)], bad


def json_leaves(raw: str, path_: str) -> List[Tuple[List[str], str, int]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path_} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")
    if not isinstance(data, dict):
        raise InputError(f"{path_}: a strings file must be a JSON object, got {type(data).__name__}")
    flat: List[Tuple[List[str], str]] = []
    flatten(data, [], flat)
    out, cursor = [], 0
    for path, val in flat:
        key = path[-1]
        pat = (re.escape(json.dumps(val, ensure_ascii=False)) if key.isdigit()
               else r'"%s"\s*:' % re.escape(key))
        m = re.compile(pat).search(raw, cursor)
        if m:
            cursor = m.end()
        out.append((path, val, raw.count("\n", 0, cursor) + 1))
    return out


def extract_strings(leaves: List[Tuple[List[str], str, int]], name: str, doc: Doc) -> None:
    kinds = [kind_for(p, v) for p, v, _ in leaves]
    parents: Dict[Tuple[str, ...], List[int]] = {}
    for i, (p, _, _) in enumerate(leaves):
        parents.setdefault(tuple(p[:-1]), []).append(i)
    for i, (path, val, line) in enumerate(leaves):
        kind, sib = kinds[i], parents[tuple(path[:-1])]
        group, ctx, key = None, "", ".".join(path)
        acts = [j for j in sib if kinds[j] in ("button", "link")]
        if kind == "error":
            errs = [j for j in sib if kinds[j] == "error"]
            card = all(tokens(leaves[j][0][-1])[-1:] and set(tokens(leaves[j][0][-1])) & CARD for j in errs)
            group = Group([leaves[j][1] for j in errs] if card else [val], len(acts))
        elif kind == "empty":
            mine = set(tokens(path[-1])) - GENERIC_KEYS
            related = [j for j in acts if not mine or mine & set(tokens(leaves[j][0][-1]))]
            multi = sum(1 for j in sib if kinds[j] == "empty") > 1
            group = Group([val], len(related) if multi and mine else len(acts))
        elif kind == "button":
            ctx = " ".join([leaves[j][1] for j in sib if kinds[j] not in ("button", "link")] + [" ".join(path[:-1])])
        elif kind == "placeholder":
            labelled = any(kinds[j] == "label" or tokens(leaves[j][0][-1])[-1:] == ["label"] for j in sib)
            doc.inputs.append({"line": line, "id": None, "name": None, "ph": val, "labelled": labelled,
                               "wrapped": False, "key": key})
        entry = Entry(name, line, val, kind, key=key, ctx=ctx, group=group,
                      danger=kind == "button" and bool(set(tokens(key)) & {"delete", "remove", "discard", "destroy", "erase"}))
        entry.head = next((leaves[j][1] for j in sib if kinds[j] == "heading"), "")
        doc.entries.append(entry)
