#!/usr/bin/env python3
"""profile_core: load a CSV/JSON export, type every column, and check it.

Library module shared by data_profiler.py and report_generator.py. It is not a
command. Standard library only.

Column types: empty, constant, binary, numeric, date, id, categorical, text.
The type decides which checks apply, so a 0/1 flag is never tested for
outliers, an ID never gets a mean, and a constant column is reported once.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
from collections import Counter
from datetime import date, datetime


class InputError(Exception):
    """The file cannot be read as a table. Callers exit 2 with this message."""


PLACEHOLDERS = {"null", "none", "nan", "n/a", "na", "#n/a", "-", "--", "?", "missing",
                "undefined", "nil", "(blank)"}
BOOL_TRUE = {"1", "1.0", "true", "t", "yes", "y"}
BOOL_FALSE = {"0", "0.0", "false", "f", "no", "n"}
SENTINELS = {-1.0, -99.0, -999.0, -9999.0, 999.0, 9999.0, 99999.0, 999999.0}
ID_NAME_RE = re.compile(r"(^|[_\s-])(id|uuid|guid)$|^id[_\s-]|^(uuid|guid|key)$", re.I)
DATE_NAME_RE = re.compile(r"date|_at$|_on$|time|^day$|^dt$|_dt$", re.I)
AMOUNT_NAME_RE = re.compile(r"amount|price|revenue|cost|total|sales|spend|qty|quantity|fee", re.I)
THOUSANDS_RE = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")
DATE_SHAPE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T].*)?$")
DATE_FORMATS = [
    ("%Y-%m-%d", "ISO"), ("%Y-%m-%d %H:%M:%S", "ISO"), ("%Y-%m-%d %H:%M", "ISO"),
    ("%Y-%m-%dT%H:%M:%S", "ISO"), ("%Y/%m/%d", "YYYY/MM/DD"), ("%m/%d/%Y", "MM/DD/YYYY"),
    ("%d/%m/%Y", "DD/MM/YYYY"), ("%d.%m.%Y", "DD.MM.YYYY"), ("%d-%b-%Y", "DD-Mon-YYYY"),
    ("%b %d, %Y", "Mon DD, YYYY"), ("%d %b %Y", "DD Mon YYYY"),
]
FAMILY_FORMAT = {fam: fmt for fmt, fam in reversed(DATE_FORMATS)}
SEVERITY_ORDER = {"high": 0, "medium": 1, "note": 2}
MEASURE_MIN_DISTINCT = 15   # heuristic: fewer distinct values = a coded/discrete column, no outlier test
FAR_OUT_IQR = 3.0           # Tukey's "far out" fence


# --------------------------------------------------------------------------- loading

def load_table(path: str) -> dict:
    """Read a CSV/TSV/JSON/JSONL file into {'columns', 'rows', 'locators', ...} or raise InputError."""
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            raw = handle.read()
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text; re-export it as UTF-8 CSV or JSON") from None
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}") from None
    if not raw.strip():
        raise InputError(f"{path} is empty")
    ext = os.path.splitext(path)[1].lower()
    if ext in (".json", ".jsonl", ".ndjson"):
        return _load_json(raw, ext != ".json")
    if ext in (".csv", ".tsv", ".txt", ""):
        return _load_csv(raw, ext)
    raise InputError(f"unsupported file type '{ext}': use .csv, .tsv, .json or .jsonl")


def _load_csv(raw: str, ext: str) -> dict:
    delim = "\t" if ext == ".tsv" else ","
    if ext != ".tsv":
        try:
            delim = csv.Sniffer().sniff(raw[:8192], delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
    reader = csv.reader(io.StringIO(raw), delimiter=delim)
    header, header_line, rows, locs, ragged, prev = None, 0, [], [], [], 0
    try:
        for row in reader:
            start, prev = prev + 1, reader.line_num
            if not any(c.strip() for c in row):
                continue
            if header is None:
                header, header_line = [c.strip() for c in row], start
                continue
            if len(row) != len(header):
                ragged.append((start, len(row)))
                row = (row + [""] * len(header))[:len(header)]
            rows.append(row)
            locs.append(f"line {start}")
    except csv.Error as exc:
        raise InputError(f"CSV parse error near line {reader.line_num}: {exc}") from None
    if header is None:
        raise InputError("no header row found")
    long_cell = next((c for c in header if len(c) > 60), None)
    if long_cell:
        raise InputError(f"line {header_line} does not look like a header row "
                         f"(a {len(long_cell)}-character cell: '{long_cell[:40]}...'); "
                         "the first line must hold column names")
    if not rows:
        raise InputError("the file has a header but no data rows")
    if len(ragged) > len(rows) / 2:
        line, n = ragged[0]
        raise InputError(f"does not look like a table: {len(ragged)} of {len(rows)} rows have a different "
                         f"field count than the header (line {line} has {n}, header has {len(header)})")
    structural = []
    if ragged:
        line, n = ragged[0]
        structural.append(_finding(
            "(file)", "RAGGED_ROWS", "high",
            f"{len(ragged)} row(s) have a different number of fields than the header ({len(header)})",
            len(ragged), len(rows), [{"value": f"{n} fields", "at": f"line {ln}"} for ln, n in ragged[:3]],
            f"Open line {line}: a value probably contains an unquoted '{delim}'. Re-export with every text "
            "field quoted, or fix the line by hand; the profiler padded or cut these rows to fit.",
            "every row must have the header's field count"))
    header, renamed = _dedupe_header(header)
    structural += renamed
    return {"format": "CSV", "delimiter": delim, "columns": header, "rows": rows, "locators": locs,
            "structural": structural, "nested": set(), "absent": {}}


def _dedupe_header(header: list) -> tuple:
    out, seen, findings = [], Counter(), []
    for i, name in enumerate(header, 1):
        base = name or f"column_{i}"
        seen[base] += 1
        new = base if seen[base] == 1 else f"{base}_{seen[base]}"
        if new != name:
            why = "is blank" if not name else f"repeats '{name}'"
            findings.append(_finding(
                new, "HEADER_NAME", "medium", f"header cell {i} {why}", 1, 1,
                [{"value": name or "(blank)", "at": f"header cell {i}"}],
                f"Rename header cell {i} to a unique, descriptive name (read here as '{new}').",
                "column names must be present and unique"))
        out.append(new)
    return out, findings


def _load_json(raw: str, lines: bool) -> dict:
    try:
        if lines:
            records = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
        else:
            data = json.loads(raw)
            if isinstance(data, dict):
                key = next((k for k in ("data", "rows", "records", "items", "results")
                            if isinstance(data.get(k), list)), None)
                if key is None:
                    raise InputError("JSON must be an array of objects (or {\"data\": [...]}); got an object "
                                     f"with keys: {', '.join(list(data)[:6])}")
                data = data[key]
            if not isinstance(data, list):
                raise InputError(f"JSON must be an array of objects; got {type(data).__name__}")
            records = data
    except json.JSONDecodeError as exc:
        raise InputError(f"not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}") from None
    if not records:
        raise InputError("the JSON array is empty")
    bad = next((i for i, r in enumerate(records, 1) if not isinstance(r, dict)), None)
    if bad:
        raise InputError(f"record {bad} is a {type(records[bad - 1]).__name__}, not an object; "
                         "each record must be {\"column\": value, ...}")
    columns = []
    for rec in records:
        for k in rec:
            if k not in columns:
                columns.append(k)
    rows, nested, absent = [], set(), Counter()
    for rec in records:
        row = []
        for col in columns:
            if col not in rec:
                absent[col] += 1
            v = rec.get(col)
            if v is None:
                row.append("")
            elif isinstance(v, bool):
                row.append("true" if v else "false")
            elif isinstance(v, (dict, list)):
                nested.add(col)
                row.append(json.dumps(v, sort_keys=True))
            else:
                row.append(str(v))
        rows.append(row)
    return {"format": "JSONL" if lines else "JSON", "delimiter": None, "columns": [str(c) for c in columns],
            "rows": rows, "locators": [f"record {i}" for i in range(1, len(rows) + 1)],
            "structural": [], "nested": nested, "absent": dict(absent)}


# --------------------------------------------------------------------------- parsing helpers

def parse_number(text: str):
    """Return (value, kind): kind 'plain', 'formatted' ($, commas, %, parentheses) or None."""
    t = text.strip()
    try:
        v = float(t)
        if math.isfinite(v) and t.lower() not in ("nan", "inf", "-inf", "infinity", "-infinity"):
            return v, "plain"
        return None, None
    except ValueError:
        pass
    u, neg = t, False
    if u.startswith("(") and u.endswith(")"):
        neg, u = True, u[1:-1].strip()
    u = re.sub(r"^(USD|EUR|GBP)\s*|\s*(USD|EUR|GBP)$", "", u)
    if not re.search(r"\d", u) or not re.fullmatch(r"[-$€£¥\d,.%\s]+", u):
        return None, None
    u = re.sub(r"[$€£¥\s]", "", u)
    pct = u.endswith("%")
    u = u.rstrip("%")
    if "," in u and not THOUSANDS_RE.match(u):
        return None, None
    u = u.replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", u):
        return None, None
    v = float(u)
    return (-v if neg else v), ("percent" if pct else "formatted")


def parse_date(text: str):
    """Return (date or None, set of format families that parse it)."""
    t = text.strip()
    fams, found = set(), None
    for fmt, fam in DATE_FORMATS:
        try:
            d = datetime.strptime(t, fmt).date()
        except ValueError:
            continue
        fams.add(fam)
        found = found or d
    if not fams and re.match(r"^\d{4}-\d{2}-\d{2}T", t):
        try:
            return datetime.fromisoformat(t.replace("Z", "+00:00")).date(), {"ISO"}
        except ValueError:
            pass
    return found, fams


def quantile(sorted_vals: list, p: float) -> float:
    k = (len(sorted_vals) - 1) * p
    f, c = math.floor(k), math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def num(x):
    """Compact number for display."""
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        return int(x)
    return round(x, 4) if isinstance(x, float) else x


def _finding(column, rule, severity, problem, count, base, examples, fix, threshold):
    return {"column": column, "rule": rule, "severity": severity, "problem": problem,
            "evidence": {"count": count, "pct": round(100 * count / base, 1) if base else 0.0,
                         "examples": examples},
            "fix": fix, "threshold": threshold}


def _ex(pairs, k=3):
    return [{"value": v, "at": at} for v, at in pairs[:k]]


def _quote_list(pairs, k=3):
    return ", ".join(f"'{v}' ({at})" for v, at in pairs[:k])


# --------------------------------------------------------------------------- column typing and checks

def analyse(table: dict, today: date | None = None) -> dict:
    """Type and check every column; return {'columns': [...], 'findings': [...], 'read': {...}}."""
    today = today or date.today()
    rows, locs, cols = table["rows"], table["locators"], table["columns"]
    n_rows = len(rows)
    if n_rows < 3:
        raise InputError(f"only {n_rows} data row(s): too few to profile (need at least 3)")
    profiles, findings = [], list(table["structural"])
    for j, name in enumerate(cols):
        cells = [r[j] for r in rows]
        prof, f = _column(name, cells, locs, today, name in table["nested"], table["absent"].get(name, 0))
        profiles.append(prof)
        findings += f
    # exact duplicate rows
    first_seen, dups = {}, []
    for i, r in enumerate(rows):
        key = tuple(c.strip() for c in r)
        if key in first_seen:
            dups.append((locs[i], locs[first_seen[key]]))
        else:
            first_seen[key] = i
    if dups:
        findings.append(_finding(
            "(all columns)", "DUPLICATE_ROWS", "high",
            f"{len(dups)} row(s) are exact copies of an earlier row", len(dups), n_rows,
            [{"value": f"same as {orig}", "at": at} for at, orig in dups[:3]],
            f"Remove exact duplicates before any count or sum (SQL: SELECT DISTINCT *; pandas: "
            f"df.drop_duplicates()), then find why the export repeats rows ({dups[0][0]} repeats {dups[0][1]}).",
            "no row may appear twice"))
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], -f["evidence"]["count"]))
    return {"columns": profiles, "findings": findings,
            "read": {"rows": n_rows, "columns": len(cols), "format": table["format"],
                     "delimiter": table["delimiter"],
                     "row_reference": "file line (header = line 1)" if table["format"] == "CSV"
                     else "record number (first record = 1)"}}


def _column(name, cells, locs, today, nested, absent):
    n = len(cells)
    empty_idx = [i for i, c in enumerate(cells) if not c.strip()]
    ph_idx = [i for i, c in enumerate(cells) if c.strip() and c.strip().lower() in PLACEHOLDERS]
    present = [i for i, c in enumerate(cells) if c.strip() and c.strip().lower() not in PLACEHOLDERS]
    vals = [cells[i].strip() for i in present]
    vlocs = [locs[i] for i in present]
    nulls = len(empty_idx) + len(ph_idx)
    distinct = len(set(vals))
    prof = {"column": name, "type": "text", "role": None, "rows": n, "nulls": nulls,
            "null_pct": round(100 * nulls / n, 1) if n else 0.0, "distinct": distinct,
            "summary": "", "stats": {}}
    findings = []

    if ph_idx:
        spellings = Counter(cells[i].strip() for i in ph_idx)
        shown = ", ".join(f"'{k}'" for k in spellings)
        findings.append(_finding(
            name, "PLACEHOLDER_NULLS", "medium",
            f"missing values written as text ({shown}) instead of left empty",
            len(ph_idx), n, _ex([(cells[i].strip(), locs[i]) for i in ph_idx]),
            f"Convert {shown} to NULL when loading (pandas: na_values=[{', '.join(repr(k) for k in spellings)}]; "
            f"SQL: NULLIF({name}, {next(iter(spellings))!r})) so they are not counted as real values.",
            "a missing value must be empty/NULL"))
    if nested:
        findings.append(_finding(
            name, "NESTED_VALUES", "medium", "holds nested objects or arrays, not flat values",
            sum(1 for v in vals if v[:1] in "[{"), n,
            _ex([(v[:40], at) for v, at in zip(vals, vlocs) if v[:1] in "[{"]),
            f"Flatten '{name}' into one column per field before analysis (pandas: pd.json_normalize(records)).",
            "every cell must be a single value"))

    if not vals:
        prof.update(type="empty", summary="no values")
        findings.append(_finding(name, "EMPTY_COLUMN", "medium", "every row is empty", n, n, [],
                                 f"Drop '{name}', or check why the export left it blank.",
                                 "a column must hold at least one value"))
        return prof, findings

    _null_finding(name, prof, findings, cells, locs, empty_idx, ph_idx, vals)
    lower = [v.lower() for v in vals]

    if distinct == 1 and len(vals) > 1:
        prof.update(type="constant", summary=f"always '{vals[0]}'")
        findings.append(_finding(
            name, "CONSTANT", "medium", f"every non-empty row holds the same value '{vals[0]}'",
            len(vals), n, _ex(list(zip(vals, vlocs)), 1),
            f"Drop '{name}' from the analysis (it cannot explain any difference), or check the export "
            f"filter if you expected values other than '{vals[0]}'.", "a column must vary"))
        return prof, findings

    if all(v in BOOL_TRUE | BOOL_FALSE for v in lower) and set(lower) & BOOL_TRUE and set(lower) & BOOL_FALSE:
        pos = sum(1 for v in lower if v in BOOL_TRUE)
        prof.update(type="binary", stats={"true": pos, "false": len(vals) - pos,
                                          "true_rate_pct": round(100 * pos / len(vals), 1)},
                    summary=f"{pos} of {len(vals)} true ({100 * pos / len(vals):.1f}%)")
        spellings = Counter(vals)
        if len(spellings) > 2:
            t_sp = sorted(k for k in spellings if k.lower() in BOOL_TRUE)
            f_sp = sorted(k for k in spellings if k.lower() in BOOL_FALSE)
            findings.append(_finding(
                name, "MIXED_BOOLEAN", "medium",
                f"one yes/no flag written {len(spellings)} ways: "
                + ", ".join(f"'{k}' ({c})" for k, c in spellings.most_common()),
                len(vals) - max(spellings.values()), n, [],
                f"Map {', '.join(repr(s) for s in t_sp)} to 1 and {', '.join(repr(s) for s in f_sp)} to 0, "
                "then store the column as 0/1.", "one encoding per flag"))
        return prof, findings

    parsed = [parse_number(v) for v in vals]
    numeric_ok = [(p[0], p[1], v, at) for p, v, at in zip(parsed, vals, vlocs) if p[0] is not None]
    if len(numeric_ok) >= 0.8 * len(vals):
        _numeric(name, prof, findings, numeric_ok, vals, vlocs, parsed, n)
        return prof, findings

    dated = [(parse_date(v), v, at) for v, at in zip(vals, vlocs)]
    n_dated = sum(1 for (d, _), _, _ in dated if d)
    if n_dated >= 0.8 * len(vals) or (DATE_NAME_RE.search(name) and n_dated >= 0.5 * len(vals)):
        _dates(name, prof, findings, dated, n, today)
        return prof, findings

    if ID_NAME_RE.search(name) or (distinct == len(vals) and len(vals) >= 20
                                   and all(" " not in v and len(v) <= 40 for v in vals)):
        _id(name, prof, findings, vals, vlocs, n)
        return prof, findings

    if distinct <= max(20, int(0.05 * len(vals))) and distinct <= 0.5 * len(vals):
        _categorical(name, prof, findings, cells, present, locs, n)
        return prof, findings

    lengths = [len(v) for v in vals]
    prof.update(type="text", summary=f"{distinct} distinct, average length {sum(lengths) / len(lengths):.0f}")
    return prof, findings


def _null_finding(name, prof, findings, cells, locs, empty_idx, ph_idx, vals):
    pct = prof["null_pct"]
    if not pct:
        return
    severity = "high" if pct > 50 else "medium" if pct > 5 else "note"
    idx = sorted(empty_idx + ph_idx)
    findings.append(_finding(
        name, "MISSING_VALUES", severity, f"{prof['nulls']} of {prof['rows']} rows ({pct}%) have no value",
        prof["nulls"], prof["rows"], _ex([(cells[i].strip() or "(empty)", locs[i]) for i in idx]),
        "", "heuristic: note up to 5% missing, medium above 5%, high above 50%"))
    findings[-1]["_pending_fix"] = True  # filled in once the type is known


def _fill_null_fix(name, findings, fix):
    for f in findings:
        if f.get("_pending_fix"):
            f["fix"] = fix
            del f["_pending_fix"]


def _numeric(name, prof, findings, numeric_ok, vals, vlocs, parsed, n):
    nums = sorted(v for v, *_ in numeric_ok)
    count = len(nums)
    mean = sum(nums) / count
    std = math.sqrt(sum((x - mean) ** 2 for x in nums) / (count - 1)) if count > 1 else 0.0
    q1, med, q3 = quantile(nums, 0.25), quantile(nums, 0.5), quantile(nums, 0.75)
    distinct = len(set(nums))
    integer = all(x.is_integer() for x in nums)
    is_id = ID_NAME_RE.search(name) or (
        integer and distinct == count and count >= 20 and (nums[-1] - nums[0] + 1) <= 1.5 * count)
    if is_id:
        _id(name, prof, findings, [v for _, _, v, _ in numeric_ok], [at for *_, at in numeric_ok], n)
        return
    role = "measure" if distinct >= MEASURE_MIN_DISTINCT else "discrete"
    prof.update(type="numeric", role=role,
                stats={"count": count, "sum": num(sum(nums)), "mean": num(round(mean, 4)),
                       "median": num(med), "std": num(round(std, 4)), "min": num(nums[0]),
                       "q1": num(q1), "q3": num(q3), "max": num(nums[-1])},
                summary=f"median {num(med)}, IQR {num(q1)} to {num(q3)}, range {num(nums[0])} to {num(nums[-1])}")
    _fill_null_fix(name, findings, f"Decide per use: exclude the empty rows and report n={count}, or fill "
                   f"with the median ({num(med)}) only if values are missing at random.")

    bad = [(v, at) for (p, kind), v, at in zip(parsed, vals, vlocs) if p is None]
    if bad:
        findings.append(_finding(
            name, "NON_NUMERIC", "high",
            f"cast '{name}' to number: {len(bad)} row(s) fail parsing, e.g. {_quote_list(bad)}",
            len(bad), n, _ex(bad),
            f"Correct those cells at the source or set them to NULL, then cast (pandas: "
            f"pd.to_numeric(df['{name}'], errors='coerce'); SQL: TRY_CAST({name} AS DECIMAL)). "
            "Until then sums and means exclude them silently.", "every value must parse as a number"))
    fmt = [(v, at, p) for p, kind, v, at in numeric_ok if kind in ("formatted", "percent")]
    if fmt:
        v0, _, p0 = fmt[0]
        findings.append(_finding(
            name, "FORMATTED_NUMBERS", "medium",
            f"{len(fmt)} number(s) stored with symbols or separators, e.g. {_quote_list([(v, at) for v, at, _ in fmt])}",
            len(fmt), n, _ex([(v, at) for v, at, _ in fmt]),
            f"Strip currency signs, thousands separators and '%' before casting: '{v0}' becomes {num(p0)}. "
            "A spreadsheet or BI tool will otherwise read these cells as text.", "numbers stored as plain digits"))

    iqr = q3 - q1
    sentinel_hits = []
    if iqr > 0:
        lo, hi = q1 - FAR_OUT_IQR * iqr, q3 + FAR_OUT_IQR * iqr
        counts = Counter(v for v, *_ in numeric_ok)
        sentinel_vals = {s for s in SENTINELS if counts.get(s, 0) >= 2 and (s < lo or s > hi or
                                                                         (s < 0 <= q1 and nums[0] == s))}
        sentinel_hits = [(v, at) for p, _, v, at in numeric_ok if p in sentinel_vals]
        if sentinel_hits:
            codes = ", ".join(str(num(s)) for s in sorted(sentinel_vals))
            findings.append(_finding(
                name, "SENTINEL_VALUE", "medium",
                f"{codes} appears {len(sentinel_hits)} times and sits far outside the other values "
                f"(Q1 {num(q1)}, Q3 {num(q3)}): it looks like a missing-value code",
                len(sentinel_hits), n, _ex(sentinel_hits),
                f"Replace {codes} with NULL in '{name}', then recompute; left in, it moves the mean "
                f"from the true value (current mean {num(round(mean, 2))}).",
                "repeated code (-1, -99, 999, 9999 ...) beyond 3 x IQR"))
        if role == "measure":
            far = [(p, v, at) for p, _, v, at in numeric_ok
                   if (p < lo or p > hi) and (v, at) not in sentinel_hits]
            if far:
                far.sort(key=lambda x: -abs(x[0] - med))
                p99 = quantile(nums, 0.99)
                findings.append(_finding(
                    name, "EXTREME_VALUES", "note",
                    f"{len(far)} value(s) beyond the far-out fence ({num(round(lo, 2))} to {num(round(hi, 2))}), "
                    f"e.g. {_quote_list([(v, at) for _, v, at in far])}",
                    len(far), n, _ex([(v, at) for _, v, at in far]),
                    f"Check {', '.join(at for *_, at in far[:3])} at the source. If they are real, report the "
                    f"median ({num(med)}) beside the mean ({num(round(mean, 2))}) or cap at the 99th percentile "
                    f"({num(round(p99, 2))}); if they are entry errors, correct them.",
                    "Tukey far-out fence: below Q1 - 3 x IQR or above Q3 + 3 x IQR"))
    if AMOUNT_NAME_RE.search(name):
        neg = [(v, at) for p, _, v, at in numeric_ok if p < 0 and (v, at) not in sentinel_hits]
        if neg and len(neg) < count:
            findings.append(_finding(
                name, "NEGATIVE_AMOUNT", "note",
                f"{len(neg)} negative value(s) in a column named like an amount, e.g. {_quote_list(neg)}",
                len(neg), n, _ex(neg),
                f"Confirm these are refunds or reversals. If so, report gross and net separately; if not, "
                f"correct the sign at {neg[0][1]}.", "heuristic: amounts are usually >= 0"))


def _dates(name, prof, findings, dated, n, today):
    fam_counts, ambiguous = Counter(), 0
    for (d, fams), v, at in dated:
        if d and len(fams) == 1:
            fam_counts[next(iter(fams))] += 1
        elif d:
            ambiguous += 1
    dominant = fam_counts.most_common(1)[0][0] if fam_counts else "ISO"
    good, bad, by_fam = [], [], {}
    for (d, fams), v, at in dated:
        if not d:
            bad.append((v, at))
            continue
        if len(fams) > 1 and dominant in fams:
            d = datetime.strptime(v, FAMILY_FORMAT[dominant]).date()
        good.append((d, v, at))
        fam = dominant if dominant in fams else sorted(fams)[0]
        by_fam.setdefault(fam, []).append((v, at, d))
    ds = sorted(d for d, _, _ in good)
    prof.update(type="date", stats={"min": ds[0].isoformat(), "max": ds[-1].isoformat(),
                                    "formats": dict(fam_counts), "ambiguous": ambiguous} if ds else {},
                summary=f"{ds[0].isoformat()} to {ds[-1].isoformat()}" if ds else "no parseable dates")
    _fill_null_fix(name, findings, f"Exclude rows without '{name}' from any trend or cohort and say how many "
                   "were excluded; do not fill dates.")
    if bad:
        fmt = FAMILY_FORMAT.get(dominant, "%Y-%m-%d")
        findings.append(_finding(
            name, "INVALID_DATE", "high",
            f"cast '{name}' to date: {len(bad)} row(s) fail parsing, e.g. {_quote_list(bad)}",
            len(bad), n, _ex(bad),
            f"Correct those cells at the source (an impossible date such as 31 February needs the real date) "
            f"or set them to NULL, then cast with one explicit format: pandas "
            f"pd.to_datetime(df['{name}'], format='{fmt}', errors='coerce').",
            "every value must be a real calendar date"))
    if len(by_fam) > 1:
        minority = sorted(by_fam.items(), key=lambda kv: len(kv[1]))
        v0, at0, d0 = minority[0][1][0]
        findings.append(_finding(
            name, "MIXED_DATE_FORMATS", "medium",
            "dates written in " + ", ".join(f"{fam} ({len(items)})" for fam, items in
                                            sorted(by_fam.items(), key=lambda kv: -len(kv[1]))),
            sum(len(items) for _, items in minority[:-1]), n, _ex([(v, at) for v, at, _ in minority[0][1]]),
            f"Standardise to ISO 8601 (YYYY-MM-DD): '{v0}' ({at0}) becomes '{d0.isoformat()}'. Check "
            f"{ambiguous} ambiguous day/month value(s) by hand." if ambiguous else
            f"Standardise to ISO 8601 (YYYY-MM-DD): '{v0}' ({at0}) becomes '{d0.isoformat()}'.",
            "one date format per column"))
    odd = [(v, at) for d, v, at in good if d > today or d.year < 1900]
    if odd:
        findings.append(_finding(
            name, "DATE_OUT_OF_RANGE", "medium",
            f"{len(odd)} date(s) after today ({today.isoformat()}) or before 1900, e.g. {_quote_list(odd)}",
            len(odd), n, _ex(odd),
            f"Confirm {odd[0][1]} at the source; set impossible dates to NULL so they do not stretch the "
            "time axis or the cohort window.", "plausible range: 1900-01-01 to today"))


def _id(name, prof, findings, vals, vlocs, n):
    counts = Counter(vals)
    distinct = len(counts)
    role = "key" if distinct >= 0.9 * len(vals) else "foreign_key"
    prof.update(type="id", role=role, distinct=distinct, stats={},
                summary=f"{distinct} distinct of {len(vals)}" + (" (repeats: a reference to another table)"
                                                                 if role == "foreign_key" else ""))
    _fill_null_fix(name, findings, f"Rows without '{name}' cannot be joined or deduplicated: backfill the "
                   "key from the source system or drop those rows and report how many.")
    for f in findings:
        if f["column"] == name and f["rule"] == "MISSING_VALUES" and role == "key":
            f["severity"] = "high"
    if role == "key":
        dup = {k: c for k, c in counts.items() if c > 1}
        if dup:
            where = {}
            for v, at in zip(vals, vlocs):
                if v in dup:
                    where.setdefault(v, []).append(at)
            k0 = next(iter(where))
            extra = sum(c - 1 for c in dup.values())
            findings.append(_finding(
                name, "DUPLICATE_KEY", "high",
                f"{len(dup)} key value(s) appear more than once, e.g. '{k0}' at {', '.join(where[k0][:3])}",
                extra, n, [{"value": k, "at": ", ".join(ats[:3])} for k, ats in list(where.items())[:3]],
                f"Deduplicate on '{name}' before counting (keep the latest version of each row, e.g. "
                f"ROW_NUMBER() OVER (PARTITION BY {name} ORDER BY <updated_at> DESC) = 1). "
                f"{extra} extra row(s) inflate every count and sum.", "a key must be unique"))


def _categorical(name, prof, findings, cells, present, locs, n):
    raw = [cells[i] for i in present]
    counts = Counter(raw)
    top = counts.most_common(3)
    prof.update(type="categorical", stats={"top": [{"value": v, "count": c} for v, c in counts.most_common(10)]},
                summary=", ".join(f"{v.strip()} {c}" for v, c in top))
    mode = Counter(v.strip() for v in raw).most_common(1)[0][0]
    _fill_null_fix(name, findings, f"Label empty rows explicitly (e.g. 'unknown') so they show up in breakdowns; "
                   f"fill with the most common value ('{mode}') only if you can justify it.")
    groups = {}
    for v, c in counts.items():
        groups.setdefault(re.sub(r"\s+", " ", v.strip().lower()), []).append((v, c))
    variants = {k: g for k, g in groups.items() if len(g) > 1}
    if variants:
        mapping, affected, examples = [], 0, []
        for g in variants.values():
            g.sort(key=lambda x: -x[1])
            canon = g[0][0].strip()
            for v, c in g[1:]:
                mapping.append(f"'{v}' -> '{canon}'")
                affected += c
                at = next(locs[i] for i in present if cells[i] == v)
                examples.append((v, at))
        findings.append(_finding(
            name, "LABEL_VARIANTS", "medium",
            "labels that differ only in case or spaces: " + "; ".join(
                " vs ".join(f"'{v}' ({c})" for v, c in g) for g in list(variants.values())[:3]),
            affected, n, _ex(examples),
            f"Normalise before grouping (TRIM + one case): map {', '.join(mapping[:4])}. Otherwise each "
            "spelling becomes its own group.", "one spelling per category"))
