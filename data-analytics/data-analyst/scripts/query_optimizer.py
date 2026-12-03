#!/usr/bin/env python3
"""Check SQL for correctness traps and slow patterns, quote each one, and rewrite it.

Static analysis of the SQL text: comments and string literals are masked
first, so a 'SELECT *' inside a comment or a string is not reported. Rules:

  high    UNBOUNDED_WRITE   UPDATE/DELETE with no WHERE
          EQUALS_NULL       x = NULL / x <> NULL (always unknown: matches nothing)
          NOT_IN_SUBQUERY   x NOT IN (SELECT ...) returns no rows if the subquery yields a NULL
          CARTESIAN_JOIN    comma-joined tables with no condition linking them
  medium  IMPLICIT_JOIN     comma-joined tables linked in WHERE (rewrite as JOIN ... ON)
          NON_SARGABLE      function wrapped around a column in WHERE/ON (blocks index use)
          LEADING_WILDCARD  LIKE '%...' (cannot use a B-tree index)
          SELECT_STAR       SELECT * from a base table
          DISTINCT_JOIN     SELECT DISTINCT over a JOIN (often hides join fan-out)
          UNGUARDED_DIVISION  division by a column or aggregate that can be 0
          DEEP_NESTING      3+ levels of nested subqueries
  note    OR_CHAIN, UNION_DEDUP

Usage:
    python3 query_optimizer.py query.sql
    python3 query_optimizer.py --sql "SELECT * FROM orders WHERE status = NULL"
    python3 query_optimizer.py --file query.sql --format json

Exit codes: 0 no high/medium finding, 1 findings, 2 unusable input (no SQL, unbalanced parentheses).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

KEYWORDS_START = ("SELECT", "WITH", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP",
                  "EXPLAIN", "TRUNCATE", "VALUES")
STOP_WORDS = ("WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "OUTER", "FULL", "CROSS", "ON", "GROUP", "ORDER",
              "LIMIT", "HAVING", "UNION", "WINDOW", "QUALIFY", "USING", "NATURAL", "SET", "OFFSET", "FETCH")
SEVERITY_ORDER = {"high": 0, "medium": 1, "note": 2}
I = re.IGNORECASE


class InputError(Exception):
    pass


# --------------------------------------------------------------------------- text helpers

def mask(sql: str) -> tuple[str, str]:
    """Return (masked, no_comments): comments blanked in both, string contents blanked in masked.
    Positions and newlines are preserved so offsets map back to the original text."""
    out_m, out_c, i, n = [], [], 0, len(sql)
    while i < n:
        ch, nxt = sql[i], sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            j = sql.find("\n", i)
            j = n if j == -1 else j
            out_m.append(" " * (j - i)); out_c.append(" " * (j - i)); i = j
        elif ch == "/" and nxt == "*":
            j = sql.find("*/", i + 2)
            j = n if j == -1 else j + 2
            blank = re.sub(r"[^\n]", " ", sql[i:j])
            out_m.append(blank); out_c.append(blank); i = j
        elif ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and j + 1 < n and sql[j + 1] == "'":
                    j += 2
                    continue
                if sql[j] == "'":
                    break
                j += 1
            j = min(j + 1, n)
            lit = sql[i:j]
            out_c.append(lit)
            out_m.append("'" + re.sub(r"[^\n]", "_", lit[1:-1]) + "'" if len(lit) >= 2 else lit)
            i = j
        else:
            out_m.append(ch); out_c.append(ch); i += 1
    return "".join(out_m), "".join(out_c)


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def quote_line(sql: str, pos: int) -> str:
    start = sql.rfind("\n", 0, pos) + 1
    end = sql.find("\n", pos)
    return sql[start: end if end != -1 else len(sql)].strip()[:160]


def close_paren(text: str, open_pos: int) -> int:
    depth = 0
    for k in range(open_pos, len(text)):
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return len(text) - 1


def clause_spans(masked: str, start: int, end: int, keyword: str) -> list:
    """Spans of every `keyword` clause (WHERE / ON) inside [start, end), stopping at the next clause
    keyword at the same depth or at a closing parenthesis that leaves the clause."""
    spans = []
    for m in re.finditer(rf"\b{keyword}\b", masked[start:end], I):
        s = start + m.end()
        depth, k = 0, s
        while k < end:
            ch = masked[k]
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and re.match(r"\b(GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|UNION|QUALIFY|WINDOW|"
                                         r"JOIN|LEFT|RIGHT|INNER|FULL|CROSS|WHERE)\b", masked[k:k + 9], I) \
                    and (k == s or not masked[k - 1].isalnum() and masked[k - 1] != "_"):
                if keyword.upper() == "WHERE" and re.match(r"WHERE", masked[k:k + 5], I):
                    k += 5
                    continue
                break
            k += 1
        spans.append((s, k))
    return spans


def split_statements(masked: str) -> list:
    spans, start = [], 0
    for m in re.finditer(";", masked):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(masked)))
    return [(s, e) for s, e in spans if masked[s:e].strip()]


def finding(rule, severity, sql, pos, problem, fix, why, rewrite=None):
    return {"rule": rule, "severity": severity, "line": line_of(sql, pos), "quote": quote_line(sql, pos),
            "problem": problem, "fix": fix, "why": why, "_rewrite": rewrite}


# --------------------------------------------------------------------------- rules

def check_statement(sql: str, masked: str, nocom: str, s: int, e: int, today: date) -> list:
    stmt = masked[s:e]
    kind = re.match(r"\W*(\w+)", stmt).group(1).upper()
    out = []

    if kind in ("UPDATE", "DELETE") and not re.search(r"\bWHERE\b", stmt, I):
        tbl = re.search(r"\b(?:UPDATE|DELETE\s+FROM|DELETE)\s+([\w.]+)", stmt, I)
        t = tbl.group(1) if tbl else "<table>"
        out.append(finding("UNBOUNDED_WRITE", "high", sql, s + len(stmt) - len(stmt.lstrip()),
                           f"{kind} without WHERE changes every row of {t}",
                           f"Add a WHERE clause naming the rows (e.g. WHERE id IN (...)), run "
                           f"SELECT COUNT(*) FROM {t} WHERE <same condition> first, and wrap it in BEGIN ... COMMIT.",
                           "an unbounded write cannot be undone without a backup"))

    set_span = None
    if kind == "UPDATE":
        mset = re.search(r"\bSET\b", stmt, I)
        mwh = re.search(r"\bWHERE\b", stmt, I)
        if mset:
            set_span = (s + mset.end(), s + (mwh.start() if mwh else len(stmt)))
    for m in re.finditer(r"([\w.]+)\s*(=|<>|!=)\s*NULL\b", stmt, I):
        pos = s + m.start()
        if set_span and set_span[0] <= pos < set_span[1] and m.group(2) == "=":
            continue
        new = f"{m.group(1)} IS {'NOT ' if m.group(2) != '=' else ''}NULL"
        out.append(finding("EQUALS_NULL", "high", sql, pos,
                           f"'{sql[pos:s + m.end()]}' is never true: comparing with NULL yields unknown, so the "
                           "filter drops every row", f"Write {new}.",
                           "SQL three-valued logic (ISO/IEC 9075)", (pos, s + m.end(), new)))

    for m in re.finditer(r"([\w.]+)\s+NOT\s+IN\s*\(\s*SELECT\s+(?:DISTINCT\s+)?([\w.]+)\s+FROM\s+([\w.]+)"
                         r"(?:\s+(?:AS\s+)?(?!WHERE\b)(\w+))?", stmt, I):
        pos = s + m.start()
        outer, col, tbl = m.group(1), m.group(2).split(".")[-1], m.group(3)
        alias = m.group(4) or "x"
        open_pos = masked.find("(", pos)
        end = close_paren(masked, open_pos)
        inner = sql[open_pos + 1:end]
        where = re.search(r"\bWHERE\b(.*)$", inner, I | re.S)
        extra = f" AND {where.group(1).strip()}" if where else ""
        new = f"NOT EXISTS (SELECT 1 FROM {tbl} {alias} WHERE {alias}.{col} = {outer}{extra})"
        out.append(finding("NOT_IN_SUBQUERY", "high", sql, pos,
                           f"'{outer} NOT IN (SELECT {col} FROM {tbl} ...)' returns no rows at all if {tbl}.{col} "
                           "contains a single NULL", f"Rewrite as {new}.",
                           "NOT IN with a NULL in the list is unknown for every row (SQL standard)",
                           (pos, end + 1, new)))

    from_re = (r"\bFROM\s+([\w.]+(?:\s+(?:AS\s+)?(?!(?:%s)\b)\w+)?(?:\s*,\s*[\w.]+(?:\s+(?:AS\s+)?(?!(?:%s)\b)\w+)?)+)"
               % ("|".join(STOP_WORDS), "|".join(STOP_WORDS)))
    for m in re.finditer(from_re, stmt, I):
        pos = s + m.start()
        tables = []
        for part in m.group(1).split(","):
            bits = [b for b in re.split(r"\s+", part.strip()) if b.upper() != "AS"]
            tables.append((bits[0], bits[1] if len(bits) > 1 else bits[0].split(".")[-1]))
        aliases = {a.lower() for _, a in tables}
        links = []
        for w0, w1 in clause_spans(masked, pos, e, "WHERE")[:1]:
            for c in re.finditer(r"\b(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)", masked[w0:w1]):
                if c.group(1).lower() in aliases and c.group(3).lower() in aliases and c.group(1) != c.group(3):
                    links.append(c.group(0))
        linked = {a for l in links for a in re.findall(r"(\w+)\.", l)}
        unlinked = [t for t, a in tables if a.lower() not in {x.lower() for x in linked}]
        rewrite = f"FROM {tables[0][0]} {tables[0][1]}" + "".join(
            f" JOIN {t} {a} ON {next((l for l in links if re.search(rf'\b{a}\.', l)), '<condition>')}"
            for t, a in tables[1:])
        if unlinked and len(tables) > 1:
            out.append(finding("CARTESIAN_JOIN", "high", sql, pos,
                               f"{', '.join(t for t, _ in tables)} are comma-joined with no condition linking "
                               f"{' and '.join(unlinked)}: every row pairs with every row",
                               f"Add the join key: {rewrite}. If the cross product is intended, write CROSS JOIN.",
                               "rows multiply (n x m) and every sum inflates"))
        else:
            out.append(finding("IMPLICIT_JOIN", "medium", sql, pos,
                               f"comma-joined tables ({', '.join(t for t, _ in tables)}) with the join condition in WHERE",
                               f"Rewrite as {rewrite} and remove {', '.join(links)} from WHERE.",
                               "explicit JOIN ... ON keeps join and filter logic apart; a dropped WHERE line "
                               "silently becomes a cartesian product"))

    spans = clause_spans(masked, s, e, "WHERE") + clause_spans(masked, s, e, "ON")
    func_re = re.compile(r"\b(DATE|YEAR|MONTH|LOWER|UPPER|TRIM|CAST|DATE_TRUNC|TO_CHAR|SUBSTRING|SUBSTR|"
                         r"COALESCE|EXTRACT)\s*\(", I)
    for w0, w1 in spans:
        for m in func_re.finditer(masked, w0, w1):
            open_pos = m.end() - 1
            end = close_paren(masked, open_pos)
            args = masked[open_pos + 1:end]
            col = re.findall(r"(?<!')\b([a-zA-Z_][\w]*(?:\.[a-zA-Z_]\w*)?)\b(?!\s*\()", re.sub(r"'_*'", "", args))
            col = [c for c in col if c.upper() not in ("AS", "FROM", "MONTH", "YEAR", "DAY", "DATE", "TEXT",
                                                         "INT", "INTEGER", "VARCHAR", "TIMESTAMP")]
            after = re.match(r"\s*(=|<=|>=|<>|!=|<|>|BETWEEN\b|IN\b|LIKE\b)\s*('(?:[^']|'')*'|-?\d+)?",
                             sql[end + 1:w1 + 40], I)
            if not col or not after:
                continue
            fn, c = m.group(1).upper(), col[0]
            pos = m.start()
            fix, new = _sargable_fix(fn, c, after, sql, args, end)
            out.append(finding("NON_SARGABLE", "medium", sql, pos,
                               f"'{sql[pos:end + 1]}' wraps column {c} in {fn}(), so an index on {c} cannot be used",
                               fix, "index use needs the bare column on one side of the comparison",
                               (pos, end + 1 + after.end(), new) if new else None))

    for m in re.finditer(r"\b(I?LIKE)\s+'%(?:[^']|'')*'", nocom[s:e], I):
        pos = s + m.start()
        out.append(finding("LEADING_WILDCARD", "medium", sql, pos,
                           f"'{m.group(0)}' starts the pattern with %, which forces a full scan",
                           "Anchor the pattern ('abc%') if the prefix is known; otherwise add a trigram or full-text "
                           "index on the column, or search a pre-tokenised column.",
                           "a B-tree index serves only prefix matches"))

    ctes = {c.lower() for c in re.findall(r"(?:\bWITH|,)\s*(\w+)\s+AS\s*\(", stmt, I)}
    for m in re.finditer(r"\bSELECT\s+(?:DISTINCT\s+|TOP\s+\d+\s+)?(?:(\w+)\.)?\*", stmt, I):
        pos = s + m.start()
        if re.search(r"EXISTS\s*\(\s*$", masked[max(0, pos - 20):pos], I):
            continue
        frm = re.match(r"\s*FROM\s+([\w.]+)", masked[s + m.end():], I)
        if frm and frm.group(1).lower() in ctes:
            continue
        refs = sorted(set(re.findall(r"\b([a-zA-Z_]\w*\.[a-zA-Z_]\w*)\b", stmt)))[:8]
        fix = (f"Name the columns instead of *: this query already uses {', '.join(refs)}; list those plus any "
               "the consumer reads." if refs else
               "Name the columns the consumer reads (SELECT col_a, col_b ...); with * a schema change silently "
               "changes the result and every column is read from storage.")
        out.append(finding("SELECT_STAR", "medium", sql, pos, f"'{sql[pos:s + m.end()]}' reads every column",
                           fix, "columnar warehouses bill and scan per column read"))

    if re.search(r"\bSELECT\s+DISTINCT\b", stmt, I) and re.search(r"\bJOIN\b", stmt, I):
        pos = s + re.search(r"\bSELECT\s+DISTINCT\b", stmt, I).start()
        joined = re.findall(r"\bJOIN\s+([\w.]+)", stmt, I)
        out.append(finding("DISTINCT_JOIN", "medium", sql, pos,
                           f"SELECT DISTINCT over a join to {', '.join(joined)}: DISTINCT often hides rows the join "
                           "duplicated", f"Check the join key is unique: SELECT <key>, COUNT(*) FROM {joined[0]} "
                           "GROUP BY <key> HAVING COUNT(*) > 1. If it repeats, aggregate that table before joining "
                           "and drop DISTINCT.", "fan-out makes SUM/COUNT wrong even when DISTINCT tidies the rows"))

    for m in re.finditer(r"/\s*(?!NULLIF\b)((?:SUM|COUNT|AVG|MAX|MIN)\s*\([^()]*\)|[a-zA-Z_][\w.]*)", stmt, I):
        denom = m.group(1)
        pos = s + m.start()
        new = f"/ NULLIF({denom}, 0)"
        out.append(finding("UNGUARDED_DIVISION", "medium", sql, pos,
                           f"'{sql[pos:s + m.end()]}' fails (or returns infinity) when {denom} is 0",
                           f"Write {new} so a zero denominator gives NULL instead of an error.",
                           "division by zero aborts the query in most engines", (pos, s + m.end(), new)))

    depth_stack, max_nest = [], 0
    for k in range(s, e):
        if masked[k] == "(":
            depth_stack.append(bool(re.match(r"\(\s*SELECT\b", masked[k:k + 30], I)))
            max_nest = max(max_nest, sum(depth_stack))
        elif masked[k] == ")" and depth_stack:
            depth_stack.pop()
    if max_nest >= 3:
        out.append(finding("DEEP_NESTING", "medium", sql, s + len(stmt) - len(stmt.lstrip()),
                           f"{max_nest} levels of nested subqueries",
                           "Lift each inner SELECT into a named CTE (WITH step_1 AS (...), step_2 AS (...) "
                           "SELECT ... FROM step_2) so each step can be run and checked alone.",
                           "heuristic: 3+ nested levels are hard to verify"))

    for w0, w1 in clause_spans(masked, s, e, "WHERE"):
        if len(re.findall(r"\bOR\b", masked[w0:w1], I)) >= 2:
            by_col = {}
            for mm in re.finditer(r"([\w.]+)\s*=\s*('_*'|-?\d+(?:\.\d+)?)", masked[w0:w1]):
                by_col.setdefault(mm.group(1), []).append(sql[w0 + mm.start(2): w0 + mm.end(2)])
            for c, vs in by_col.items():
                if len(vs) >= 3:
                    pos = w0 + masked[w0:w1].find(c)
                    out.append(finding("OR_CHAIN", "note", sql, pos, f"{len(vs)} OR'd equality tests on {c}",
                                       f"Write {c} IN ({', '.join(vs)}).", "shorter, and easier for the planner"))

    for m in re.finditer(r"\bUNION\b(?!\s+ALL\b)", stmt, I):
        pos = s + m.start()
        out.append(finding("UNION_DEDUP", "note", sql, pos, "UNION removes duplicates with a sort or hash",
                           "Use UNION ALL when the branches cannot overlap or duplicates are wanted.",
                           "deduplication costs a full sort of the combined result"))
    return out


def _sargable_fix(fn, col, after, sql, args, end):
    op, lit = after.group(1).upper(), after.group(2)
    if op == "=" and lit:
        val = lit.strip("'")
        try:
            if fn == "DATE":
                d = date.fromisoformat(val)
                new = f"{col} >= '{d}' AND {col} < '{d + timedelta(days=1)}'"
                return f"Write {new}.", new
            if fn == "YEAR" and re.fullmatch(r"\d{4}", val):
                new = f"{col} >= '{val}-01-01' AND {col} < '{int(val) + 1}-01-01'"
                return f"Write {new}.", new
            if fn == "DATE_TRUNC":
                d = date.fromisoformat(val[:10])
                unit = re.search(r"'(\w+)'", sql[end - len(args):end + 1])
                if unit and unit.group(1).lower() == "month":
                    nxt = date(d.year + d.month // 12, d.month % 12 + 1, 1)
                    new = f"{col} >= '{d}' AND {col} < '{nxt}'"
                    return f"Write {new}.", new
        except ValueError:
            pass
    if fn in ("LOWER", "UPPER", "TRIM"):
        return (f"Store a normalised copy of {col} and compare against it, or create an expression index: "
                f"CREATE INDEX ON <table> ({fn}({col})).", None)
    return (f"Move the function to the value side of the comparison (compare the bare {col} against a computed "
            f"range or constant), or create an expression index on {fn}({col}).", None)


# --------------------------------------------------------------------------- driver

def analyse(sql: str) -> dict:
    if not sql.strip():
        raise InputError("no SQL given (empty input)")
    masked, nocom = mask(sql)
    if masked.count("(") != masked.count(")"):
        raise InputError(f"unbalanced parentheses ({masked.count('(')} '(' vs {masked.count(')')} ')'): "
                         "the SQL would not parse; fix it first")
    stmts = split_statements(masked)
    kinds = []
    for s, e in stmts:
        m = re.match(r"\W*(\w+)", masked[s:e])
        kinds.append(m.group(1).upper() if m else "")
    if not stmts or not any(k in KEYWORDS_START for k in kinds):
        first = (nocom.strip().split() or ["(nothing)"])[0][:30]
        raise InputError(f"no SQL statement found: the input starts with '{first}', not SELECT/WITH/INSERT/"
                         "UPDATE/DELETE")
    findings = []
    for (s, e), k in zip(stmts, kinds):
        if k in KEYWORDS_START:
            findings += check_statement(sql, masked, nocom, s, e, date.today())
    seen, unique = set(), []
    for f in sorted(findings, key=lambda f: (SEVERITY_ORDER[f["severity"]], f["line"])):
        key = (f["rule"], f["line"], f["quote"], f["problem"])
        if key not in seen:
            seen.add(key)
            unique.append(f)
    rewrite = apply_rewrites(sql, [f["_rewrite"] for f in unique if f.get("_rewrite")])
    for f in unique:
        f.pop("_rewrite", None)
    actionable = [f for f in unique if f["severity"] != "note"]
    notes = [f for f in unique if f["severity"] == "note"]
    high = sum(f["severity"] == "high" for f in actionable)
    verdict = (f"FIX {len(actionable)} issue(s) ({high} high, {len(actionable) - high} medium)"
               if actionable else "PASS: no correctness or performance issue found") + \
        (f" + {len(notes)} note(s)" if notes else "")
    return {"verdict": verdict,
            "read": {"statements": len(stmts), "kinds": kinds, "lines": sql.count("\n") + 1},
            "findings": actionable, "notes": notes,
            "next_actions": [f"Line {f['line']}: {f['fix']}" for f in actionable[:3]],
            "rewritten_sql": rewrite if rewrite != sql else None,
            "exit_code": 1 if actionable else 0}


def apply_rewrites(sql: str, edits: list) -> str:
    out, last = sql, None
    for s, e, new in sorted(edits, key=lambda x: -x[0]):
        if last is not None and e > last:
            continue  # overlapping edit: keep the later one only
        out = out[:s] + new + out[e:]
        last = s
    return out


def print_text(rep: dict, source: str) -> None:
    print(rep["verdict"])
    r = rep["read"]
    print(f"Read {r['statements']} statement(s) ({', '.join(r['kinds'])}) over {r['lines']} line(s) from {source}.")
    for title, items in (("Findings", rep["findings"]), ("Notes", rep["notes"])):
        if items:
            print(f"\n## {title}")
        for i, f in enumerate(items, 1):
            print(f"\n{i}. [{f['severity']}] {f['rule']} (line {f['line']})")
            print(f"   Quote:   {f['quote']}")
            print(f"   Problem: {f['problem']}")
            print(f"   Why:     {f['why']}")
            print(f"   Fix:     {f['fix']}")
    if rep["next_actions"]:
        print("\n## Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            print(f"{i}. {a}")
    if rep["rewritten_sql"]:
        print("\n## Rewritten SQL (mechanical fixes applied; review before running)\n")
        print("```sql")
        print(rep["rewritten_sql"].strip())
        print("```")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check SQL for correctness traps and slow patterns; quote each and give the rewrite.",
        epilog="Exit codes: 0 nothing to fix, 1 findings, 2 unusable input.")
    parser.add_argument("input", nargs="?", help=".sql file (or use --file / --sql / stdin with '-')")
    parser.add_argument("--file", help="path to a .sql file")
    parser.add_argument("--sql", help="inline SQL text")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    path = args.input or args.file
    try:
        if args.sql is not None:
            sql, source = args.sql, "--sql"
        elif path == "-":
            sql, source = sys.stdin.read(), "stdin"
        elif path:
            p = Path(path)
            if not p.is_file():
                raise InputError(f"file not found: {path}")
            try:
                sql = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise InputError(f"{path} is not UTF-8 text") from None
            source = path
        else:
            raise InputError("give a .sql file or --sql \"...\"")
        rep = analyse(sql)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps({"source": source, **rep}, indent=2))
    else:
        print_text(rep, source)
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
