#!/usr/bin/env python3
"""Count words in a text file."""
import sys

print(len(open(sys.argv[1], encoding="utf-8").read().split()))
