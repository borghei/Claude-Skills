"""Shared helpers for the copy-editing tools: input loading, markdown stripping, sentence split."""
import re
import sys
from pathlib import Path

MIN_WORDS = 30
COMMON = set("the a an and or but to of in on at for with by is are was were be it this that you your we our they their i he she not no do does can will from as if so more all any have has".split())


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_text(path_arg, min_words=MIN_WORDS):
    """Read a file path (or '-' for stdin). Raise InputError when unusable."""
    if path_arg == "-":
        text = sys.stdin.read()
        label = "<stdin>"
    else:
        p = Path(path_arg)
        if not p.is_file():
            raise InputError(f"{path_arg}: file not found")
        raw = p.read_bytes()
        if b"\x00" in raw[:4096]:
            raise InputError(f"{path_arg}: binary file, expected text or markdown")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise InputError(f"{path_arg}: not valid UTF-8 text")
        label = str(p)
    words = text.split()
    if len(words) < min_words:
        raise InputError(f"{label}: only {len(words)} words, need at least {min_words} to judge copy")
    letters = sum(c.isalpha() for c in text)
    if letters < 0.5 * max(len(text.replace(" ", "").replace("\n", "")), 1):
        raise InputError(f"{label}: mostly non-letter characters, not prose")
    toks = re.findall(r"[a-z']+", text.lower())
    common = sum(t in COMMON for t in toks)
    if not toks or common / len(toks) < 0.12:
        raise InputError(f"{label}: does not read as English prose (only {common} of {len(toks)} words are common function words)")
    return text, label


def strip_markdown(text):
    t = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    t = re.sub(r"^---\n.*?\n---\n", "", t, flags=re.DOTALL)  # front matter
    t = re.sub(r"^#{1,6}\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"\*([^*\n]+)\*", r"\1", t)
    t = re.sub(r"`[^`]+`", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"^\s*\|.*\|\s*$", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*[-*]\s+", "", t, flags=re.MULTILINE)
    return t.strip()


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n\s*\n", text)
    return [" ".join(s.split()) for s in parts if len(s.split()) >= 3]


def count_syllables(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    count, prev = 0, False
    for c in w:
        v = c in "aeiouy"
        if v and not prev:
            count += 1
        prev = v
    if w.endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


def quote(s, n=110):
    s = " ".join(s.split())
    return '"' + (s if len(s) <= n else s[: n - 3].rstrip() + "...") + '"'


def context(text, start, end, pad=45):
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    while a > 0 and not text[a - 1].isspace():
        a += 1
    while b < len(text) and not text[b].isspace():
        b -= 1
    return ("..." if a else "") + " ".join(text[a:b].split()) + ("..." if b < len(text) else "")


def add_format_args(parser):
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")


def want_json(args):
    return args.json or args.format == "json"
