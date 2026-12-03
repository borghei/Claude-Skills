#!/usr/bin/env python3
"""
port_allocator.py - Give every git worktree its own block of ports.

A block is `base + index * stride` per service. Allocations live in
`.worktree-ports-registry.json` at the repository root (created by `assign`); each worktree
directory also gets a `.worktree-ports.json` that the validator reads.

Usage:
    python3 scripts/port_allocator.py status [--repo PATH]
    python3 scripts/port_allocator.py assign wt-auth --branch feat/auth [--index 1]
    python3 scripts/port_allocator.py release wt-auth
    python3 scripts/port_allocator.py check --port 3010,5442
    python3 scripts/port_allocator.py sync [--dry-run]

Exit codes:
    0  clean / operation done
    1  findings: orphaned or duplicate allocations, busy or taken ports, name already allocated
    2  unusable input (not a git repository, no subcommand, bad port or index, unreadable registry)
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

# Conventional dev-server defaults, used only when a registry does not exist yet.
# Override them on the first `assign` with --base-port NAME=PORT (repeatable) and --stride.
DEFAULT_BASE_PORTS = {"app": 3000, "database": 5432, "redis": 6379, "api": 8000}
DEFAULT_STRIDE = 10
REGISTRY_FILE = ".worktree-ports-registry.json"
SCRIPT = "python3 scripts/port_allocator.py"


def die(msg, code=2):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(code)


def run_git(args, cwd=None):
    try:
        r = subprocess.run(["git"] + args, capture_output=True, text=True, cwd=cwd, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except (subprocess.TimeoutExpired, FileNotFoundError, NotADirectoryError):
        return None


def worktree_paths(cwd):
    raw = run_git(["worktree", "list", "--porcelain"], cwd=cwd) or ""
    return [l[len("worktree "):] for l in raw.splitlines() if l.startswith("worktree ")]


def get_repo_root(repo):
    if not os.path.isdir(repo):
        die(f"--repo '{repo}' is not a directory")
    top = run_git(["rev-parse", "--show-toplevel"], cwd=repo)
    if not top:
        die(f"'{repo}' is not inside a git repository (use --repo PATH)")
    paths = worktree_paths(top)
    return paths[0] if paths else top


def get_active_worktrees(repo_root):
    return {os.path.basename(p) for p in worktree_paths(repo_root)}


def registry_path(repo_root):
    return os.path.join(repo_root, REGISTRY_FILE)


def fresh_registry():
    return {"version": 1, "stride": DEFAULT_STRIDE, "base_ports": dict(DEFAULT_BASE_PORTS), "allocations": {}}


def load_registry(repo_root):
    """The registry, or a fresh default when none exists. A corrupt registry is an error, not a reset."""
    path = registry_path(repo_root)
    if not os.path.isfile(path):
        return fresh_registry(), False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("allocations", {}), dict):
            raise ValueError("expected an object with an 'allocations' object")
        for k, v in data.get("allocations", {}).items():
            if not isinstance(v, dict) or not isinstance(v.get("ports", {}), dict) \
                    or not all(isinstance(p, int) and not isinstance(p, bool) for p in v.get("ports", {}).values()) \
                    or not isinstance(v.get("index", 0), int):
                raise ValueError(f"allocation '{k}' must be an object with an integer 'index' and a 'ports' object of integers")
        if "stride" in data and (not isinstance(data["stride"], int) or data["stride"] < 1):
            raise ValueError("'stride' must be an integer of 1 or more")
        if "base_ports" in data and (not isinstance(data["base_ports"], dict)
                                     or not all(isinstance(p, int) for p in data["base_ports"].values())):
            raise ValueError("'base_ports' must be an object of integer ports")
    except (json.JSONDecodeError, OSError, ValueError) as e:
        die(f"cannot read {path}: {e}. Fix or delete the file, then re-run.")
    data.setdefault("version", 1)
    data.setdefault("stride", DEFAULT_STRIDE)
    data.setdefault("base_ports", dict(DEFAULT_BASE_PORTS))
    data.setdefault("allocations", {})
    return data, True


def save_registry(repo_root, registry):
    try:
        with open(registry_path(repo_root), "w", encoding="utf-8") as f:
            json.dump(registry, f, indent=2)
            f.write("\n")
    except OSError as e:
        die(f"could not write registry: {e}", 1)


def is_port_in_use(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False


def compute_ports(index, base_ports, stride):
    return {svc: base + index * stride for svc, base in base_ports.items()}


def find_next_index(registry):
    used = {a.get("index", 0) for a in registry["allocations"].values()}
    i = 0
    while i in used:
        i += 1
    return i


def emit(args, payload, lines, code):
    if args.fmt == "json":
        payload["exit"] = code
        print(json.dumps(payload, indent=2))
    else:
        print("\n".join(lines))
    sys.exit(code)


def parse_ports(text):
    out = []
    for p in text.split(","):
        p = p.strip()
        if not p.isdigit() or not (1 <= int(p) <= 65535):
            die(f"'{p}' is not a port number (1-65535)")
        out.append(int(p))
    if not out:
        die("--port needs at least one port")
    return out


def cmd_status(args):
    repo_root = get_repo_root(args.repo)
    registry, found = load_registry(repo_root)
    active = get_active_worktrees(repo_root)
    owners, findings, entries = {}, [], []
    for name, alloc in sorted(registry["allocations"].items()):
        ports = alloc.get("ports", {}) if isinstance(alloc.get("ports", {}), dict) else {}
        status = {s: {"port": p, "in_use": is_port_in_use(p) if isinstance(p, int) else False} for s, p in ports.items()}
        is_active = name in active
        entries.append({"worktree": name, "index": alloc.get("index"), "branch": alloc.get("branch", ""),
                        "ports": status, "active": is_active})
        if not is_active:
            findings.append({"worktree": name, "issue": f"allocation for '{name}' has no matching worktree (orphaned)",
                             "fix": f"{SCRIPT} release {name}   (or: {SCRIPT} sync)"})
        for s, p in ports.items():
            if p in owners and owners[p][0] != name:
                findings.append({"worktree": name, "issue": f"port {p} ({s}) is also allocated to {owners[p][0]} ({owners[p][1]})",
                                 "fix": f"{SCRIPT} release {name} && {SCRIPT} assign {name} --index {find_next_index(registry)}"})
            owners.setdefault(p, (name, s))
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    payload = {"verdict": verdict, "repo": repo_root, "registry_found": found, "stride": registry["stride"],
               "base_ports": registry["base_ports"], "read": {"allocations": len(entries)},
               "allocations": entries, "findings": findings}
    lines = [f"Repository: {repo_root}", f"Registry: {REGISTRY_FILE} {'read' if found else 'not found (no allocations yet)'}; "
             f"stride {registry['stride']}, base ports {', '.join(f'{s}={p}' for s, p in registry['base_ports'].items())}"]
    for e in entries:
        ports = ", ".join(f"{s}:{p['port']}{'*' if p['in_use'] else ''}" for s, p in e["ports"].items())
        lines.append(f"  {e['worktree']:<22} idx {e['index']!s:<3} {e['branch'] or '-':<22} {ports}")
    if entries:
        lines.append("  (* = a process is listening on that port now)")
    for f in findings:
        lines.append(f"  - {f['issue']}\n    fix: {f['fix']}")
    if not entries:
        lines.append(f"No allocations. Create one: {SCRIPT} assign <worktree-name>")
    lines.append(verdict)
    emit(args, payload, lines, 0 if not findings else 1)


def cmd_assign(args):
    repo_root = get_repo_root(args.repo)
    registry, found = load_registry(repo_root)
    name = args.name
    if not name.strip() or "/" in name:
        die("worktree name must be a directory name such as wt-auth")
    if args.index is not None and args.index < 0:
        die("--index must be 0 or more")
    if (args.base_port or args.stride is not None) and found:
        die("--base-port/--stride only apply when creating the registry; edit "
            f"{REGISTRY_FILE} or release all allocations first")
    if not found:
        if args.stride is not None:
            if args.stride < 1:
                die("--stride must be 1 or more")
            registry["stride"] = args.stride
        if args.base_port:
            bases = {}
            for item in args.base_port:
                svc, _, port = item.partition("=")
                if not svc or not port.isdigit():
                    die(f"--base-port expects NAME=PORT, got '{item}'")
                if not 1 <= int(port) <= 65535:
                    die(f"--base-port port must be 1-65535, got '{item}'")
                bases[svc] = int(port)
            registry["base_ports"] = bases
    if name in registry["allocations"]:
        ex = registry["allocations"][name]
        emit(args, {"verdict": "BLOCKED: already allocated", "existing": ex},
             [f"BLOCKED: '{name}' already has index {ex.get('index')}.", f"fix: {SCRIPT} release {name}, then assign again"], 1)
    index = args.index if args.index is not None else find_next_index(registry)
    for other, alloc in registry["allocations"].items():
        if alloc.get("index") == index:
            emit(args, {"verdict": "BLOCKED: index taken", "index": index, "held_by": other},
                 [f"BLOCKED: index {index} is held by '{other}'.", f"fix: {SCRIPT} assign {name} --index {find_next_index(registry)}"], 1)
    ports = compute_ports(index, registry["base_ports"], registry["stride"])
    busy = [{"service": s, "port": p} for s, p in ports.items() if is_port_in_use(p)]
    if busy:
        nxt = index + 1
        while nxt in {a.get("index") for a in registry["allocations"].values()} or any(
                is_port_in_use(p) for p in compute_ports(nxt, registry["base_ports"], registry["stride"]).values()):
            nxt += 1
        emit(args, {"verdict": "BLOCKED: ports busy", "index": index, "busy": busy, "suggested_index": nxt},
             [f"BLOCKED: index {index} maps to ports already in use: " + ", ".join(f"{b['service']}={b['port']}" for b in busy),
              f"fix: {SCRIPT} assign {name} --index {nxt}   (first index whose ports are all free)"], 1)
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    registry["allocations"][name] = {"index": index, "branch": args.branch, "ports": ports, "created": created}
    save_registry(repo_root, registry)
    wt_file = Path(repo_root).parent / name / ".worktree-ports.json"
    wrote_wt = False
    if wt_file.parent.is_dir():
        try:
            wt_file.write_text(json.dumps({"worktree": name, "branch": args.branch, "index": index,
                                           "ports": ports, "created": created}, indent=2) + "\n", encoding="utf-8")
            wrote_wt = True
        except OSError:
            pass
    payload = {"verdict": "PASS", "action": "assigned", "worktree": name, "index": index, "ports": ports,
               "worktree_port_file_written": wrote_wt}
    lines = [f"Port block for '{name}' (index {index}):"] + [f"  {s:<12} {p}" for s, p in sorted(ports.items())]
    lines.append(f"Registry saved to {registry_path(repo_root)}" + ("" if wrote_wt else f"  (no directory ../{name}: .worktree-ports.json not written)"))
    lines.append("PASS")
    emit(args, payload, lines, 0)


def cmd_release(args):
    repo_root = get_repo_root(args.repo)
    registry, _ = load_registry(repo_root)
    if args.name not in registry["allocations"]:
        known = ", ".join(sorted(registry["allocations"])) or "none"
        emit(args, {"verdict": "BLOCKED: unknown name", "known": sorted(registry["allocations"])},
             [f"BLOCKED: no allocation for '{args.name}'. Known: {known}.", f"fix: {SCRIPT} status"], 1)
    released = registry["allocations"].pop(args.name)
    save_registry(repo_root, registry)
    emit(args, {"verdict": "PASS", "action": "released", "worktree": args.name, "released": released},
         [f"Released '{args.name}' (index {released.get('index')}); freed "
          + ", ".join(f"{s}={p}" for s, p in released.get("ports", {}).items()), "PASS"], 0)


def cmd_check(args):
    ports = parse_ports(args.port)
    repo_root = get_repo_root(args.repo)
    registry, _ = load_registry(repo_root)
    owners = {}
    for name, alloc in registry["allocations"].items():
        for s, p in alloc.get("ports", {}).items():
            owners[p] = {"worktree": name, "service": s}
    results = []
    for p in ports:
        in_use, owner = is_port_in_use(p), owners.get(p)
        results.append({"port": p, "in_use": in_use, "allocated_to": owner, "available": not in_use and owner is None})
    bad = [r for r in results if not r["available"]]
    verdict = "PASS" if not bad else f"FIX {len(bad)} port{'s' if len(bad) != 1 else ''} unavailable"
    lines = [f"{'Port':<7} {'Listening':<10} {'Allocated to':<28} Available"]
    for r in results:
        o = f"{r['allocated_to']['worktree']} ({r['allocated_to']['service']})" if r["allocated_to"] else "-"
        lines.append(f"{r['port']:<7} {'yes' if r['in_use'] else 'no':<10} {o:<28} {'yes' if r['available'] else 'NO'}")
    for r in bad:
        why = "a process is listening on it" if r["in_use"] else f"it is allocated to {r['allocated_to']['worktree']}"
        lines.append(f"  - port {r['port']}: {why}\n    fix: pick another port, or {SCRIPT} assign <name> (auto-picks a free block)")
    lines.append(verdict)
    emit(args, {"verdict": verdict, "read": {"ports": len(ports), "allocations": len(registry["allocations"])},
                "ports": results}, lines, 0 if not bad else 1)


def cmd_sync(args):
    repo_root = get_repo_root(args.repo)
    registry, _ = load_registry(repo_root)
    active = get_active_worktrees(repo_root)
    orphaned = sorted(n for n in registry["allocations"] if n not in active)
    if not orphaned:
        emit(args, {"verdict": "PASS", "action": "sync", "removed": []}, ["Registry matches the worktrees. PASS"], 0)
    if args.dry_run:
        verdict = f"FIX {len(orphaned)} orphaned allocation{'s' if len(orphaned) != 1 else ''}"
        emit(args, {"verdict": verdict, "action": "sync_preview", "orphaned": orphaned},
             [f"Orphaned: {', '.join(orphaned)}", f"fix: {SCRIPT} sync   (without --dry-run)", verdict], 1)
    for n in orphaned:
        registry["allocations"].pop(n)
    save_registry(repo_root, registry)
    emit(args, {"verdict": "PASS", "action": "sync", "removed": orphaned},
         [f"Removed {len(orphaned)} orphaned allocation(s): {', '.join(orphaned)}", "PASS"], 0)


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=argparse.SUPPRESS, help="repository to read (default: current directory)")
    common.add_argument("--format", dest="fmt", choices=["text", "json"], default=argparse.SUPPRESS,
                        help="output format (default: text)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="alias for --format json")
    parser = argparse.ArgumentParser(description="Manage port allocation across git worktrees to prevent conflicts.", parents=[common])
    parser.set_defaults(repo=".", fmt="text", json=False)
    sub = parser.add_subparsers(dest="command", help="Available commands")
    sub.add_parser("status", parents=[common], help="Show all port allocations and flag orphaned or duplicate ones")
    sp = sub.add_parser("assign", parents=[common], help="Assign a port block to a worktree")
    sp.add_argument("name", help="Worktree directory name (e.g. wt-auth)")
    sp.add_argument("--index", type=int, default=None, help="Worktree index (lowest free one if omitted)")
    sp.add_argument("--branch", default="", help="Branch name recorded with the allocation")
    sp.add_argument("--base-port", action="append", metavar="NAME=PORT", help="first assign only: service base port (repeatable)")
    sp.add_argument("--stride", type=int, default=None, help="first assign only: ports between blocks (default 10)")
    sp = sub.add_parser("release", parents=[common], help="Release a port allocation")
    sp.add_argument("name", help="Worktree name to release")
    sp = sub.add_parser("check", parents=[common], help="Check if ports are listening or allocated")
    sp.add_argument("--port", required=True, help="Comma-separated port(s)")
    sp = sub.add_parser("sync", parents=[common], help="Drop allocations whose worktree no longer exists")
    sp.add_argument("--dry-run", action="store_true", help="Preview without removing")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.json:
        args.fmt = "json"
    if not args.command:
        parser.print_help(sys.stderr)
        sys.exit(2)
    {"status": cmd_status, "assign": cmd_assign, "release": cmd_release, "check": cmd_check, "sync": cmd_sync}[args.command](args)


if __name__ == "__main__":
    main()
