#!/usr/bin/env python3
"""Shared URL loading for the site-architecture tools (library module, not a command).

load_urls(path) accepts an XML sitemap or a plain text list (one URL per line, # comments).
It returns (urls, notes) or raises UsageError with a one-line message (exit 2 in the tools).
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse


class UsageError(Exception):
    pass


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def valid_url(u):
    """A usable page URL: http(s) scheme, a host with a dot or localhost, no spaces."""
    if re.search(r'\s', u):
        return False
    p = urlparse(u)
    host = p.hostname or ''
    return p.scheme in ('http', 'https') and ('.' in host or host == 'localhost')


def load_urls(path):
    fp = Path(path)
    if not fp.exists():
        raise UsageError(f"{path}: file not found")
    if fp.is_dir():
        raise UsageError(f"{path}: is a directory")
    try:
        text = fp.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"{path}: cannot read as UTF-8 text ({e.__class__.__name__})")
    if not text.strip():
        raise UsageError(f"{path}: file is empty")
    notes = []
    if text.lstrip().startswith('<'):
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            raise UsageError(f"{path}: XML parse error: {e}")
        if _local(root.tag) == 'sitemapindex':
            raise UsageError(f"{path}: this is a sitemap index (lists sitemaps, not pages); run the tool on each child sitemap")
        raw = []
        for url in root.iter():
            if _local(url.tag) == 'url':
                for c in url:
                    if _local(c.tag) == 'loc' and c.text and c.text.strip():
                        raw.append(c.text.strip())
        if not raw:
            raise UsageError(f"{path}: no <url><loc> entries found")
    else:
        raw = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith('#')]
    urls = [u for u in raw if valid_url(u)]
    bad = [u for u in raw if not valid_url(u)]
    if not urls:
        raise UsageError(f"{path}: no valid http(s) URLs found ({len(raw)} lines read, first: {raw[0][:60]!r})")
    if bad:
        notes.append(f"{len(bad)} of {len(raw)} entries are not valid http(s) URLs and were skipped, e.g. {bad[0][:60]!r}")
    return urls, notes


def fail(msg):
    print(f"BLOCKED: {msg}")
    sys.exit(2)
