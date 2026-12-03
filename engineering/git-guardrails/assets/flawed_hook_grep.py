#!/usr/bin/env python3
"""Deliberately flawed sample hook: the 'grep guardrail' anti-pattern.

It blocks by substring match on the raw command, so it misses `push -f`, flag clusters,
`git -C`, chains and `bash -c`, and blocks harmless text that only mentions the words.
Used by assets/contract.json to prove guardrail_test.py reports a flawed hook (exit 1).
"""
import json
import sys

try:
    payload = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
cmd = str((payload.get("tool_input") or {}).get("command", ""))
if "push --force" in cmd or "reset --hard" in cmd.split("&&")[0]:
    print("blocked: destructive git command", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
