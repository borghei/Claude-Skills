#!/usr/bin/env python3
"""Snowflake Query Helper - review Snowflake SQL text and size warehouses.

Static, text-level review: it matches patterns in the SQL you give it. It does not see
execution plans, table sizes or clustering. Every finding quotes the offending line,
names the rule and gives a concrete fix.

Exit codes: 0 clean, 1 findings, 2 unusable input.
Standard library only, no network.
"""

import argparse
import json
import re
import sys
from pathlib import Path

STATEMENT_START = re.compile(
    r"^\s*(?:SELECT|WITH|INSERT|MERGE|UPDATE|DELETE|CREATE|ALTER|DROP|COPY|USE|SHOW|"
    r"DESC|DESCRIBE|GRANT|REVOKE|CALL|SET|TRUNCATE|PUT|GET|LIST|REMOVE|EXPLAIN|BEGIN|COMMIT)\b",
    re.IGNORECASE)

# Credits per hour per size: Snowflake documentation, virtual warehouse credit table (2024).
WAREHOUSE_SIZES = {
    "X-Small": {"credits_hr": 1, "max_data_gb": 50},
    "Small": {"credits_hr": 2, "max_data_gb": 200},
    "Medium": {"credits_hr": 4, "max_data_gb": 500},
    "Large": {"credits_hr": 8, "max_data_gb": 2000},
    "X-Large": {"credits_hr": 16, "max_data_gb": 5000},
    "2X-Large": {"credits_hr": 32, "max_data_gb": 20000},
}
# max_data_gb is an internal heuristic (starting point), not a Snowflake limit.

WORKLOAD_PROFILES = {
    "etl": {"description": "Extract-Transform-Load batch processing", "typical_size": "Medium to Large",
            "auto_suspend": 60, "multi_cluster": False,
            "tips": ["Size the warehouse so the job finishes inside its SLA window",
                     "Run ALTER WAREHOUSE ... SUSPEND as the last pipeline step; AUTO_SUSPEND = 60 is the fallback"]},
    "bi": {"description": "Business Intelligence dashboards and reporting", "typical_size": "Small to Medium",
           "auto_suspend": 300, "multi_cluster": True,
           "tips": ["Use a multi-cluster warehouse (Enterprise edition or higher) for concurrent dashboard users",
                    "If queries queue, add clusters before adding size"]},
    "ad-hoc": {"description": "Interactive analyst queries", "typical_size": "X-Small to Small",
               "auto_suspend": 60, "multi_cluster": False,
               "tips": ["Set a resource monitor to cap runaway spend",
                        "One warehouse per team gives cost attribution"]},
    "data-science": {"description": "Data science and ML workloads", "typical_size": "Medium to X-Large",
                     "auto_suspend": 300, "multi_cluster": False,
                     "tips": ["Consider a Snowpark-optimized warehouse for memory-heavy ML steps",
                              "Watch credits per session"]},
    "ingest": {"description": "Near-real-time or file-based data ingestion", "typical_size": "X-Small to Small",
               "auto_suspend": 60, "multi_cluster": False,
               "tips": ["Consider Snowpipe for continuous file ingestion",
                        "Use COPY INTO for batch loads"]},
}

SEV_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


class InputError(Exception):
    pass


def mask_text(sql):
    """Blank out comments (keeping newlines so line numbers survive) and split on ';'
    outside string literals. Returns list of (start_offset, masked_statement)."""
    out, spans = [], []
    i, n, start = 0, len(sql), 0
    buf = list(sql)
    quote = None
    while i < n:
        c = sql[i]
        if quote:
            if c == quote:
                if i + 1 < n and sql[i + 1] == quote:
                    i += 1
                else:
                    quote = None
        elif c in ("'", '"'):
            quote = c
        elif sql.startswith("--", i) or sql.startswith("//", i):
            while i < n and sql[i] != "\n":
                buf[i] = " "
                i += 1
            continue
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            end = n if end == -1 else end + 2
            for j in range(i, end):
                if buf[j] != "\n":
                    buf[j] = " "
            i = end
            continue
        elif c == ";":
            spans.append((start, "".join(buf[start:i])))
            start = i + 1
        i += 1
    spans.append((start, "".join(buf[start:])))
    return [(s, t) for s, t in spans if t.strip()]


def top_level(text):
    """Blank everything inside parentheses so only depth-0 SQL remains."""
    depth, out = 0, []
    for c in text:
        if c == "(":
            depth += 1
            out.append(c)
        elif c == ")":
            depth = max(0, depth - 1)
            out.append(c)
        else:
            out.append(c if depth == 0 or c == "\n" else " ")
    return "".join(out)


def rule_list():
    # (id, regex, severity, category, title, why, fix(match)->str, scope)
    return [
        ("select-star", r"\bSELECT\s+(?:DISTINCT\s+)?\*(?!\s*(?:EXCLUDE|ILIKE|RENAME|REPLACE))", "high", "performance",
         "SELECT * reads every column",
         "Snowflake stores columns separately, so unused columns are still scanned and transferred.",
         lambda m: "List the columns you use: SELECT <col1>, <col2> FROM ... ; or keep the star but drop the "
                   "unused ones: SELECT * EXCLUDE (<unused_col>) FROM ...", "full"),
        ("order-by-no-limit", r"\bORDER\s+BY\b", "medium", "performance",
         "Top-level ORDER BY without LIMIT",
         "Sorting the full result set is expensive when no row cap bounds it.",
         lambda m: "Append LIMIT 1000 (pick the rows you need), or remove the ORDER BY if the consumer sorts.", "top-nolimit"),
        ("union-distinct", r"\bUNION\b(?!\s+ALL\b)", "medium", "performance",
         "UNION removes duplicates (implicit DISTINCT)",
         "Deduplication forces an extra sort/aggregate step.",
         lambda m: "Write UNION ALL if the branches cannot overlap or duplicates are acceptable.", "full"),
        ("not-in-subquery", r"\bNOT\s+IN\s*\(\s*SELECT\b", "medium", "correctness",
         "NOT IN (subquery) is NULL-unsafe",
         "If the subquery returns any NULL, NOT IN returns no rows at all.",
         lambda m: "Rewrite as NOT EXISTS: WHERE NOT EXISTS (SELECT 1 FROM <sub> s WHERE s.<key> = t.<key>)", "full"),
        ("leading-wildcard", r"([\w.]+)\)?\s+(?:NOT\s+)?(?:LIKE|ILIKE)\s+'%", "medium", "performance",
         "Leading wildcard in LIKE/ILIKE",
         "A pattern starting with % cannot use micro-partition pruning on that column.",
         lambda m: f"Filter on a prefix ('abc%') if you can; for true substring search add "
                   f"ALTER TABLE <t> ADD SEARCH OPTIMIZATION ON SUBSTRING({m.group(1)});", "full"),
        ("function-on-filter-column", r"(?:WHERE|AND|OR)\s+(UPPER|LOWER|TRIM|SUBSTR)\s*\(\s*([\w.]+)", "medium", "performance",
         "Function wrapped around a filter column",
         "Wrapping the column in a function can stop micro-partition pruning on it.",
         lambda m: f"Compare {m.group(2)} directly (use ILIKE for case-insensitive matches), or store a "
                   f"normalised column and filter on that.", "full"),
        ("cartesian-join", r"\bCROSS\s+JOIN\b|\bON\s+(\d+)\s*=\s*\1\b|\bON\s+TRUE\b", "high", "performance",
         "CROSS JOIN or always-true join condition",
         "A cartesian product multiplies row counts (rows_a x rows_b).",
         lambda m: "Add a real join key: JOIN <t2> ON t1.<key> = t2.<key>. Keep CROSS JOIN only if the product is intended and small.", "full"),
        ("select-distinct", r"\bSELECT\s+DISTINCT\b(?!\s*\*)", "low", "performance",
         "SELECT DISTINCT",
         "DISTINCT adds a deduplication step and often hides a join that fans out rows.",
         lambda m: "If DISTINCT exists to remove duplicates created by a join, fix the join (join to a pre-aggregated or "
                   "unique side) and drop the DISTINCT.", "full"),
        ("count-distinct", r"\bCOUNT\s*\(\s*DISTINCT\s+([^()]+?)\s*\)", "low", "performance",
         "COUNT(DISTINCT ...) on large data",
         "Exact distinct counts are costly at scale.",
         lambda m: f"If an estimate is enough, use APPROX_COUNT_DISTINCT({m.group(1)}) "
                   f"(Snowflake documents an average relative error of about 1.6%).", "full"),
        ("ctas-permanent", r"\bCREATE\s+(?:OR\s+REPLACE\s+)?TABLE\b[^;]*?\bAS\s+SELECT\b", "info", "cost",
         "CTAS creates a permanent table",
         "Permanent tables carry Time Travel and Fail-safe storage; staging data rarely needs it.",
         lambda m: "For staging/scratch data use CREATE TRANSIENT TABLE ... AS SELECT ...", "full"),
        ("flatten", r"\bFLATTEN\s*\(", "info", "performance", "FLATTEN on semi-structured data",
         "FLATTEN multiplies rows; on large VARIANT columns it is costly.",
         lambda m: "Filter rows before the FLATTEN so it only expands what you need.", "full"),
        ("merge", r"\bMERGE\s+INTO\b", "info", "performance", "MERGE statement",
         "An unselective ON clause makes MERGE scan and rewrite many partitions.",
         lambda m: "Make the ON clause use the target's clustering/filter column so partitions can be pruned.", "full"),
    ]


def analyze_statement(index, offset, masked, original, line_starts):
    findings = []
    top = top_level(masked)
    has_limit = re.search(r"\b(?:LIMIT|TOP|FETCH)\b", top, re.IGNORECASE)
    for rid, pat, sev, cat, title, why, fix, scope in rule_list():
        target = masked
        if scope == "top-nolimit":
            if has_limit or re.match(r"^\s*(?:INSERT|CREATE|MERGE|COPY)\b", masked, re.IGNORECASE):
                continue
            target = top
        for m in re.finditer(pat, target, re.IGNORECASE):
            if rid == "select-star" and re.search(r"\bCOUNT\s*\(\s*$", target[:m.start()], re.IGNORECASE):
                continue
            abs_pos = offset + m.start()
            line = sum(1 for s in line_starts if s <= abs_pos)
            findings.append({
                "rule": rid, "severity": sev, "category": cat, "title": title,
                "why": why, "line": line,
                "quote": original.splitlines()[line - 1].strip()[:160],
                "fix": fix(m),
            })
    return findings


def review_sql(sql):
    if not sql.strip():
        raise InputError("no SQL given (input is empty)")
    spans = mask_text(sql)
    stmts = [(o, t) for o, t in spans if STATEMENT_START.match(t)]
    unrecognised = len(spans) - len(stmts)
    if not stmts:
        raise InputError("no SQL statements recognised (expected SELECT/WITH/INSERT/CREATE/MERGE/...)")
    line_starts = [0] + [i + 1 for i, c in enumerate(sql) if c == "\n"]
    result = []
    for idx, (o, t) in enumerate(stmts, 1):
        first = t.strip().splitlines()[0][:100]
        result.append({"index": idx, "preview": first, "findings": analyze_statement(idx, o, t, sql, line_starts)})
    flat = [f for q in result for f in q["findings"]]
    flat.sort(key=lambda f: (SEV_ORDER[f["severity"]], f["line"]))
    actionable = [f for f in flat if f["severity"] != "info"]
    counts = {}
    for f in flat:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    # next actions: most severe rules first, deduplicated, at most three
    seen, actions = set(), []
    for f in actionable:
        if f["rule"] not in seen:
            seen.add(f["rule"])
            n = sum(1 for g in actionable if g["rule"] == f["rule"])
            actions.append(f"{f['title']} ({n}x, first at line {f['line']}): {f['fix']}")
        if len(actions) == 3:
            break
    return {
        "verdict": "PASS" if not actionable else f"FIX {len(actionable)} issue{'s' if len(actionable) != 1 else ''}",
        "statements_read": len(stmts), "statements_unrecognised": unrecognised,
        "findings_by_severity": counts, "queries": result, "next_actions": actions,
        "note": "Text-pattern review only: no execution plan, table sizes or clustering were available.",
    }


def parse_volume_gb(text):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(GB|TB|PB)\s*", text or "", re.IGNORECASE)
    if not m:
        raise InputError(f"cannot read --data-volume '{text}' (use e.g. 500GB, 2TB)")
    num, unit = float(m.group(1)), m.group(2).upper()
    gb = num * {"GB": 1, "TB": 1024, "PB": 1024 * 1024}[unit]
    if gb <= 0:
        raise InputError("--data-volume must be greater than zero")
    return gb


def recommend_warehouse(workload, volume_text, hours, price):
    gb = parse_volume_gb(volume_text)
    profile = WORKLOAD_PROFILES[workload]
    size, beyond = "2X-Large", True
    for name, spec in WAREHOUSE_SIZES.items():
        if gb <= spec["max_data_gb"]:
            size, beyond = name, False
            break
    credits = WAREHOUSE_SIZES[size]["credits_hr"]
    rec = {
        "verdict": "PASS: sizing computed",
        "workload": workload, "workload_description": profile["description"],
        "workload_typical_size": profile["typical_size"],
        "data_volume_gb": round(gb, 1), "recommended_size": size,
        "credits_per_hour": credits,
        "basis": "Size comes from an internal data-volume heuristic (starting point, not a Snowflake rule); "
                 "adjust from observed queue time and spilling.",
        "warnings": [],
        "tips": profile["tips"],
    }
    if beyond:
        rec["warnings"].append(f"{gb:.0f} GB is above the heuristic table (20000 GB); 2X-Large is the table's cap, larger sizes exist.")
    if hours is not None and price is not None:
        rec["daily_cost_usd"] = round(credits * hours * price, 2)
        rec["cost_inputs"] = {"hours_per_day": hours, "usd_per_credit": price}
    else:
        rec["warnings"].append("No cost shown: pass both --hours and --credit-price (your contract price).")
    rec["create_sql"] = (
        f"CREATE WAREHOUSE IF NOT EXISTS wh_{workload.replace('-', '_')}\n"
        f"  WAREHOUSE_SIZE = '{size}'\n"
        f"  AUTO_SUSPEND = {profile['auto_suspend']}\n"
        f"  AUTO_RESUME = TRUE\n"
        f"  COMMENT = '{profile['description']}';")
    return rec


def text_review(r):
    L = [f"Read {r['statements_read']} statement(s); {r['statements_unrecognised']} fragment(s) not recognised as SQL."]
    for q in r["queries"]:
        L.append(f"\nStatement {q['index']}: {q['preview']}")
        if not q["findings"]:
            L.append("  no findings")
        for f in sorted(q["findings"], key=lambda f: (SEV_ORDER[f["severity"]], f["line"])):
            tag = "NOTE" if f["severity"] == "info" else f["severity"].upper()
            L += [f"  [{tag}] line {f['line']}: {f['title']}  ({f['rule']})",
                  f"    > {f['quote']}",
                  f"    why: {f['why']}",
                  f"    fix: {f['fix']}"]
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(f"\n{r['note']}")
    L.append(r["verdict"])
    return "\n".join(L)


def text_sizing(r):
    L = [f"Workload: {r['workload']} ({r['workload_description']}; typical {r['workload_typical_size']})",
         f"Data volume: {r['data_volume_gb']} GB",
         f"Recommended size: {r['recommended_size']} ({r['credits_per_hour']} credits/hour)"]
    if "daily_cost_usd" in r:
        c = r["cost_inputs"]
        L.append(f"Daily cost: ${r['daily_cost_usd']} ({c['hours_per_day']} h x {r['credits_per_hour']} credits x ${c['usd_per_credit']}/credit)")
    L.append(f"Basis: {r['basis']}")
    L += [f"Warning: {w}" for w in r["warnings"]]
    L += ["Tips:"] + [f"  - {t}" for t in r["tips"]]
    L += ["", r["create_sql"], "", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Review Snowflake SQL and size warehouses. "
                                "Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="SQL file ('-' for stdin)")
    p.add_argument("--file", help="SQL file (same as the positional argument)")
    p.add_argument("--sql", help="SQL text to review")
    p.add_argument("--action", choices=["analyze", "optimize", "warehouse-sizing"], default="analyze",
                   help="analyze (default); optimize is an alias of analyze; warehouse-sizing needs --workload and --data-volume")
    p.add_argument("--workload", choices=list(WORKLOAD_PROFILES), help="workload type (warehouse-sizing)")
    p.add_argument("--data-volume", help="data volume such as 500GB or 2TB (warehouse-sizing)")
    p.add_argument("--hours", type=float, help="warehouse running hours per day, for the cost line")
    p.add_argument("--credit-price", type=float, help="your contract price per credit in USD, for the cost line")
    p.add_argument("--format", choices=["text", "json", "human"], default="text", help="output format")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    as_json = a.json or a.format == "json"

    try:
        if a.action == "warehouse-sizing":
            if not a.workload or not a.data_volume:
                raise InputError("warehouse-sizing needs --workload and --data-volume")
            if (a.hours is not None and a.hours <= 0) or (a.credit_price is not None and a.credit_price <= 0):
                raise InputError("--hours and --credit-price must be positive")
            r = recommend_warehouse(a.workload, a.data_volume, a.hours, a.credit_price)
            print(json.dumps(r, indent=2) if as_json else text_sizing(r))
            return 0
        path = a.file or a.input
        if path == "-":
            sql = sys.stdin.read()
        elif path:
            try:
                sql = Path(path).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                raise InputError(f"cannot read {path}: {e.__class__.__name__}")
        elif a.sql is not None:
            sql = a.sql
        else:
            raise InputError("give a SQL file, --file, --sql or '-' for stdin")
        r = review_sql(sql)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if as_json else text_review(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
