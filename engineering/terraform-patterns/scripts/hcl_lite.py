#!/usr/bin/env python3
"""hcl_lite - a small, brace-aware reader for Terraform (.tf) files.

Shared by tf_module_analyzer.py and tf_security_scanner.py. It is a structural reader, not a
full HCL parser: it finds blocks and attributes with their line numbers, ignores comments and
braces inside strings, and skips heredoc bodies. Expressions are never evaluated.
"""

import re
from pathlib import Path

HEREDOC = re.compile(r"<<-?\s*([A-Za-z_]\w*)\s*$")
HEADER = re.compile(r'^\s*([A-Za-z_][\w-]*)((?:\s+(?:"[^"]*"|[A-Za-z_][\w-]*))*)\s*\{(.*)$')
ATTR = re.compile(r"^\s*([A-Za-z_][\w-]*)\s*=(?![=>])\s*(.*)$")


class HclError(Exception):
    """Raised when a file cannot be read as Terraform (unbalanced braces, no blocks)."""


class Attr:
    def __init__(self, name, line, value, text):
        self.name, self.line, self.value, self.text = name, line, value.strip(), text.strip()

    def literal(self):
        """Unquoted value when it is a plain string/number/bool literal, else None."""
        v = self.value
        if re.fullmatch(r'"[^"$%]*"', v):
            return v[1:-1]
        if re.fullmatch(r"-?\d+(\.\d+)?|true|false", v):
            return v
        return None


class Block:
    def __init__(self, kind, labels, line, end, lines, body):
        self.kind, self.labels, self.line, self.end = kind, labels, line, end
        self.lines = lines      # [(lineno, text)] including header and closing brace
        self.body = body        # [(lineno, text)] inside the braces
        self._parsed = None

    def _parse(self):
        if self._parsed is None:
            self._parsed = parse_region(self.body)
        return self._parsed

    def attrs(self):
        return self._parse()[0]

    def blocks(self, kind=None):
        bs = self._parse()[1]
        return [b for b in bs if kind is None or b.kind == kind]

    def attr(self, name):
        return self.attrs().get(name)

    @property
    def address(self):
        if self.kind == "resource" and len(self.labels) == 2:
            return ".".join(self.labels)
        if self.kind == "data" and len(self.labels) == 2:
            return "data." + ".".join(self.labels)
        return ".".join([self.kind] + self.labels)

    def text(self):
        return "\n".join(t for _, t in self.lines)


def delta(text):
    d, q, i = 0, False, 0
    while i < len(text):
        c = text[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                q = False
        elif c == '"':
            q = True
        elif c in "{[(":
            d += 1
        elif c in "}])":
            d -= 1
        i += 1
    return d


def strip_comment(line):
    out, q, i = [], False, 0
    while i < len(line):
        c = line[i]
        if q:
            out.append(c)
            if c == "\\" and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if c == '"':
                q = False
        elif c == '"':
            q = True
            out.append(c)
        elif c == "#" or line.startswith("//", i):
            break
        else:
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def clean_lines(text):
    """[(lineno, text)] with comments removed and line numbers preserved."""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return [(n, strip_comment(l)) for n, l in enumerate(text.split("\n"), 1)]


def parse_region(lines):
    attrs, blocks, i = {}, [], 0
    while i < len(lines):
        n, t = lines[i]
        if not t.strip():
            i += 1
            continue
        a = ATTR.match(t)
        if a:
            depth = delta(a.group(2))
            parts = [a.group(2)]
            hd = HEREDOC.search(a.group(2))
            j = i
            if hd:
                marker = hd.group(1)
                while j + 1 < len(lines):
                    j += 1
                    if lines[j][1].strip() == marker:
                        break
                parts = ["<heredoc>"]
            else:
                while depth > 0 and j + 1 < len(lines):
                    j += 1
                    depth += delta(lines[j][1])
                    parts.append(lines[j][1].strip())
            attrs[a.group(1)] = Attr(a.group(1), n, " ".join(parts), t)
            i = j + 1
            continue
        h = HEADER.match(t)
        if h:
            depth = delta(t)
            j = i
            while depth > 0 and j + 1 < len(lines):
                j += 1
                depth += delta(lines[j][1])
            if depth > 0:
                raise HclError(f"unbalanced braces: block opened on line {n} is never closed")
            labels = [x.strip('"') for x in re.findall(r'"[^"]*"|[A-Za-z_][\w-]*', h.group(2))]
            if j == i:
                inner = t[t.index("{") + 1:t.rindex("}")] if "}" in t else ""
                body = [(n, inner)]
            else:
                body = lines[i + 1:j]
            blocks.append(Block(h.group(1), labels, n, lines[j][0], lines[i:j + 1], body))
            i = j + 1
            continue
        i += 1
    return attrs, blocks


def list_tf_files(root, recursive=True):
    root = Path(root)
    if root.is_file():
        return [root] if root.suffix == ".tf" else []
    it = root.rglob("*.tf") if recursive else root.glob("*.tf")
    return sorted(p for p in it if ".terraform" not in p.parts)


def parse_file(path):
    """Return top-level blocks. Raises HclError / OSError. An empty file yields []."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    lines = clean_lines(text)
    _, blocks = parse_region(lines)
    if any(t.strip() for _, t in lines) and not blocks:
        raise HclError("no Terraform blocks recognised (is this a .tf file?)")
    return blocks
