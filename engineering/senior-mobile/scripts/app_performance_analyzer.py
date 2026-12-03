#!/usr/bin/env python3
"""
Mobile App Performance Analyzer
================================

CLI tool that analyzes a mobile project for common performance issues.

Checks performed:
  - Large image assets (unoptimized PNGs/JPGs)
  - Unnecessary re-render patterns (React Native)
  - Memory leak patterns (missing cleanup, uncancelled subscriptions)
  - Bundle size estimation
  - Platform-specific anti-patterns

Supported platforms: react-native, flutter, ios-native, android-native

Usage:
  python app_performance_analyzer.py /path/to/project
  python app_performance_analyzer.py /path/to/project --platform react-native
  python app_performance_analyzer.py /path/to/project --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (not a directory, platform not
detected, or no source files of that platform found). Static code smells only; thresholds are
internal heuristics, not measurements. Profile on a device before claiming a speedup.

Dependencies: Python 3.8+ standard library only.
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Severity levels
# ---------------------------------------------------------------------------

SEVERITY_CRITICAL = "critical"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"

SEVERITY_WEIGHT = {
    SEVERITY_CRITICAL: 3,
    SEVERITY_WARNING: 2,
    SEVERITY_INFO: 1,
}

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------

def detect_platform(project_dir: Path) -> str:
    """Auto-detect the mobile platform based on project files."""
    if (project_dir / "pubspec.yaml").exists():
        return "flutter"
    if (project_dir / "package.json").exists():
        pkg_file = project_dir / "package.json"
        try:
            content = pkg_file.read_text()
            if "react-native" in content or "expo" in content:
                return "react-native"
        except Exception:
            pass
    if (project_dir / "app" / "build.gradle").exists() or (project_dir / "app" / "build.gradle.kts").exists():
        return "android-native"
    # Look for .xcodeproj or Swift files
    for child in project_dir.iterdir():
        if child.suffix == ".xcodeproj" or child.suffix == ".xcworkspace":
            return "ios-native"
    swift_files = list(project_dir.rglob("*.swift"))
    if swift_files:
        return "ios-native"
    return "unknown"

# ---------------------------------------------------------------------------
# Image asset analysis
# ---------------------------------------------------------------------------

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".gif", ".webp"}
# Thresholds in bytes
IMAGE_SIZE_WARNING = 500 * 1024   # 500 KB
IMAGE_SIZE_CRITICAL = 1024 * 1024  # 1 MB


def analyze_images(project_dir: Path) -> list:
    """Find oversized image assets."""
    issues = []
    total_image_bytes = 0
    image_count = 0

    for root, dirs, files in os.walk(project_dir):
        # Skip build and dependency directories
        dirs[:] = [d for d in dirs if d not in {
            "node_modules", ".gradle", "build", "Pods",
            "DerivedData", ".dart_tool", ".expo", ".git",
            "__pycache__", ".next",
        }]
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in IMAGE_EXTENSIONS:
                continue
            fpath = Path(root) / fname
            try:
                size = fpath.stat().st_size
            except OSError:
                continue

            image_count += 1
            total_image_bytes += size
            rel = fpath.relative_to(project_dir)

            if size >= IMAGE_SIZE_CRITICAL:
                issues.append({
                    "category": "image_assets",
                    "severity": SEVERITY_CRITICAL,
                    "file": str(rel),
                    "message": f"Very large image ({_fmt_bytes(size)}, heuristic limit {_fmt_bytes(IMAGE_SIZE_CRITICAL)}).",
                    "excerpt": str(rel),
                    "fix": f"Resize to the largest on-screen size and re-encode: cwebp -q 80 {rel} -o {Path(rel).with_suffix('.webp')}",
                    "size_bytes": size,
                })
            elif size >= IMAGE_SIZE_WARNING:
                issues.append({
                    "category": "image_assets",
                    "severity": SEVERITY_WARNING,
                    "file": str(rel),
                    "message": f"Large image ({_fmt_bytes(size)}, heuristic limit {_fmt_bytes(IMAGE_SIZE_WARNING)}).",
                    "excerpt": str(rel),
                    "fix": f"Re-encode at lower quality or smaller dimensions: cwebp -q 80 {rel} -o {Path(rel).with_suffix('.webp')}",
                    "size_bytes": size,
                })

    # Summary
    if total_image_bytes > 5 * 1024 * 1024:
        issues.append({
            "category": "image_assets",
            "severity": SEVERITY_WARNING,
            "file": None,
            "message": f"Total image assets: {_fmt_bytes(total_image_bytes)} across {image_count} files (heuristic limit 5.0 MB).",
            "excerpt": f"{image_count} image files",
            "fix": "Serve the largest images from a CDN or load them lazily; compress the biggest files listed above first.",
            "size_bytes": total_image_bytes,
        })

    return issues


def _fmt_bytes(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    elif size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


# ---------------------------------------------------------------------------
# Generic line scanner
# ---------------------------------------------------------------------------
# Rule tuple: (regex, category, severity, message, fix, skip_if_file_contains)
# skip_if_file_contains: regex; when it matches anywhere in the file the rule is
# treated as handled (e.g. a setInterval with a clearInterval in the same file).

RN_RULES = [
    (r"style=\{\{", "re_renders", SEVERITY_WARNING,
     "Inline style object is a new reference on every render.",
     "Move it to StyleSheet.create({...}) outside the component and use style={styles.name}.", None),
    (r"onPress=\{\(\)\s*=>", "re_renders", SEVERITY_WARNING,
     "Inline arrow function in onPress is a new reference on every render.",
     "Extract it: const handlePress = useCallback(() => { ... }, [deps]); then onPress={handlePress}.", None),
    (r"\{[\w.]+\.map\([^)]*=>\s*<", "re_renders", SEVERITY_INFO,
     ".map() renders every item at once.",
     "For long or unbounded data use <FlatList data={...} renderItem={...} keyExtractor={...} />.", None),
    (r"addEventListener\(", "memory_leaks", SEVERITY_WARNING,
     "Listener added with no removeEventListener / subscription.remove() in this file.",
     "Return a cleanup from useEffect: return () => sub.remove();", r"removeEventListener|\.remove\(\)"),
    (r"setInterval\(", "memory_leaks", SEVERITY_WARNING,
     "setInterval with no clearInterval in this file.",
     "Store the id and clear it: useEffect(() => { const id = setInterval(...); return () => clearInterval(id); }, []);",
     r"clearInterval"),
    (r"setTimeout\(", "memory_leaks", SEVERITY_INFO,
     "setTimeout with no clearTimeout in this file; it may fire after unmount.",
     "Store the id and call clearTimeout(id) in the useEffect cleanup.", r"clearTimeout"),
    (r"new WebSocket\(", "memory_leaks", SEVERITY_WARNING,
     "WebSocket opened with no .close() in this file.",
     "Call socket.close() in the useEffect cleanup.", r"\.close\(\)"),
    (r"Animated\.loop\(", "memory_leaks", SEVERITY_WARNING,
     "Animated.loop with no .stop() in this file.",
     "Keep the animation handle and call anim.stop() in the cleanup.", r"\.stop\(\)"),
    (r"console\.(log|warn|error|info|debug)\(", "performance", SEVERITY_INFO,
     "console call left in source.",
     "Delete it, or strip in release builds with babel-plugin-transform-remove-console.", None),
    (r"import\s+\{[^}]+\}\s+from\s+['\"]lodash['\"]", "bundle_size", SEVERITY_WARNING,
     "Named import from the full lodash package pulls the whole library.",
     "Import the function directly: import debounce from 'lodash/debounce'.", None),
    (r"import\s+moment\s+from", "bundle_size", SEVERITY_WARNING,
     "moment is a large dependency (heuristic; measure with a bundle analyzer).",
     "Switch to dayjs or date-fns: import dayjs from 'dayjs'.", None),
    (r"JSON\.parse\(JSON\.stringify\(", "performance", SEVERITY_WARNING,
     "Deep clone through JSON is slow and drops Dates, undefined and functions.",
     "Use structuredClone(value) or copy only the fields that change.", None),
]

FLUTTER_RULES = [
    (r"\bprint\(", "performance", SEVERITY_INFO,
     "print() left in source.", "Use debugPrint(...) or a logger, and remove it for release.", None),
    (r"Image\.network\(", "performance", SEVERITY_WARNING,
     "Image.network has no disk cache.",
     "Use CachedNetworkImage(imageUrl: ...) from cached_network_image.", r"CachedNetworkImage"),
    (r"StreamSubscription", "memory_leaks", SEVERITY_WARNING,
     "StreamSubscription with no .cancel() in this file.",
     "Call _sub.cancel() in dispose().", r"\.cancel\(\)"),
    (r"AnimationController\(", "memory_leaks", SEVERITY_WARNING,
     "AnimationController with no dispose() in this file.",
     "Call _controller.dispose() in State.dispose().", r"\.dispose\(\)"),
    (r"TextEditingController\(", "memory_leaks", SEVERITY_WARNING,
     "TextEditingController with no dispose() in this file.",
     "Call _controller.dispose() in State.dispose().", r"\.dispose\(\)"),
    (r"ScrollController\(", "memory_leaks", SEVERITY_WARNING,
     "ScrollController with no dispose() in this file.",
     "Call _scrollController.dispose() in State.dispose().", r"\.dispose\(\)"),
    (r"FocusNode\(", "memory_leaks", SEVERITY_WARNING,
     "FocusNode with no dispose() in this file.",
     "Call _focusNode.dispose() in State.dispose().", r"\.dispose\(\)"),
]

IOS_RULES = [
    (r"UIImage\(named:", "performance", SEVERITY_INFO,
     "UIImage(named:) keeps decoded images in the system cache.",
     "For large one-off images use UIImage(contentsOfFile:).", None),
    (r"NotificationCenter\.default\.addObserver", "memory_leaks", SEVERITY_WARNING,
     "Observer added with no removeObserver in this file.",
     "Call NotificationCenter.default.removeObserver(self) in deinit, or use the block API and keep the token.",
     r"removeObserver"),
    (r"Timer\.scheduledTimer", "memory_leaks", SEVERITY_WARNING,
     "Timer scheduled with no invalidate() in this file.",
     "Call timer.invalidate() in deinit / onDisappear.", r"invalidate\(\)"),
    (r"\bprint\(", "performance", SEVERITY_INFO,
     "print() left in source.", "Use os.Logger, or wrap in #if DEBUG ... #endif.", None),
    (r"\btry!", "performance", SEVERITY_WARNING,
     "Force try crashes on any error.", "Use do { try ... } catch { ... } or try?.", None),
    (r"\bas!", "performance", SEVERITY_WARNING,
     "Force cast crashes on a type mismatch.", "Use if let x = value as? Type { ... }.", None),
]

ANDROID_RULES = [
    (r"runOnUiThread", "performance", SEVERITY_INFO,
     "runOnUiThread: confirm the block does no heavy work.",
     "Do the work in a coroutine (Dispatchers.IO) and switch to Dispatchers.Main only to update the UI.", None),
    (r"\bLog\.(d|v|i|w|e)\(", "performance", SEVERITY_INFO,
     "Log call left in source.", "Use Timber with a debug-only tree, or strip with a ProGuard/R8 -assumenosideeffects rule.", None),
    (r"GlobalScope\.launch", "memory_leaks", SEVERITY_WARNING,
     "GlobalScope is not tied to any lifecycle and can leak work.",
     "Use viewModelScope.launch { } or lifecycleScope.launch { }.", None),
    (r"\bThread\(", "performance", SEVERITY_WARNING,
     "Raw Thread bypasses structured concurrency.", "Use a coroutine: viewModelScope.launch(Dispatchers.IO) { ... }.", None),
    (r"BitmapFactory\.decodeFile", "performance", SEVERITY_WARNING,
     "Full-size decode can run out of memory.",
     "Set BitmapFactory.Options.inSampleSize, or load with Coil/Glide.", r"inSampleSize"),
    (r"registerReceiver\(", "memory_leaks", SEVERITY_WARNING,
     "Receiver registered with no unregisterReceiver in this file.",
     "Call unregisterReceiver(receiver) in onStop/onDestroy.", r"unregisterReceiver"),
]

PLATFORM_CONFIG = {
    "react-native": (RN_RULES, {".js", ".jsx", ".ts", ".tsx"},
                     {"node_modules", ".expo", ".git", "build", "__tests__"}),
    "flutter": (FLUTTER_RULES, {".dart"}, {".dart_tool", "build", ".git", ".idea"}),
    "ios-native": (IOS_RULES, {".swift"}, {"Pods", "DerivedData", ".git", "build", "xcuserdata"}),
    "android-native": (ANDROID_RULES, {".kt", ".java"}, {".gradle", "build", ".git", ".idea"}),
}


def iter_sources(project_dir: Path, exts: set, skip: set):
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for fname in sorted(files):
            if os.path.splitext(fname)[1].lower() in exts:
                yield Path(root) / fname


def scan_rules(project_dir: Path, platform: str):
    """Return (issues, files_read, lines_read, unreadable)."""
    rules, exts, skip = PLATFORM_CONFIG[platform]
    issues, files_read, lines_read, unreadable = [], 0, 0, []
    for fpath in iter_sources(project_dir, exts, skip):
        rel = str(fpath.relative_to(project_dir))
        try:
            content = fpath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            unreadable.append(rel)
            continue
        files_read += 1
        lines = content.split("\n")
        lines_read += len(lines)
        active = [r for r in rules if not (r[5] and re.search(r[5], content))]
        for line_num, line in enumerate(lines, 1):
            for pattern, cat, sev, msg, fix, _ in active:
                if re.search(pattern, line):
                    issues.append({
                        "category": cat, "severity": sev, "file": rel, "line": line_num,
                        "message": msg, "excerpt": line.strip()[:120], "fix": fix,
                    })
        if platform == "react-native":
            issues.extend(_flatlist_checks(content, rel))
    if platform == "react-native":
        issues.extend(_rn_package_checks(project_dir))
    return issues, files_read, lines_read, unreadable


def _flatlist_checks(content: str, rel: str) -> list:
    """Multi-line check of FlatList props, plus memoisation in the same file."""
    issues = []
    for match in re.finditer(r"<FlatList\b", content):
        start = match.start()
        chunk = content[start:start + 1500]
        close = re.search(r"/>|>\s*\n", chunk)
        if close:
            chunk = chunk[: close.end()]
        line_num = content[:start].count("\n") + 1
        excerpt = content[start:].split("\n", 1)[0].strip()[:120]
        for prop, sev, msg, fix in (
            ("keyExtractor", SEVERITY_WARNING, "FlatList has no keyExtractor.",
             "Add keyExtractor={(item) => String(item.id)}."),
            ("getItemLayout", SEVERITY_INFO, "FlatList has no getItemLayout (only helps fixed-height rows).",
             "For fixed-height rows add getItemLayout={(_, i) => ({ length: ROW_H, offset: ROW_H * i, index: i })}."),
            ("windowSize", SEVERITY_INFO, "FlatList uses the default windowSize (21 screens).",
             "Try windowSize={5} and measure scrolling on a low-end device."),
        ):
            if prop not in chunk:
                issues.append({"category": "flatlist_optimization", "severity": sev, "file": rel,
                               "line": line_num, "message": msg, "excerpt": excerpt, "fix": fix})
    if "<FlatList" in content:
        if "useCallback" not in content:
            issues.append({"category": "re_renders", "severity": SEVERITY_WARNING, "file": rel,
                           "message": "File renders a FlatList but never uses useCallback.",
                           "excerpt": "<FlatList",
                           "fix": "Wrap renderItem and row handlers: const renderItem = useCallback(({ item }) => <Row item={item} />, []);"})
        if "useMemo" not in content and "React.memo" not in content and "memo(" not in content:
            issues.append({"category": "re_renders", "severity": SEVERITY_INFO, "file": rel,
                           "message": "File renders a FlatList but memoises nothing.",
                           "excerpt": "<FlatList",
                           "fix": "Wrap the row component: const Row = React.memo(function Row({ item }) { ... });"})
    return issues


HEAVY_DEPS = {
    "moment": ("moment is a large dependency (heuristic).", "npm remove moment && npm install dayjs"),
    "react-native-elements": ("react-native-elements is a heavy UI kit (heuristic).",
                              "Use react-native-paper or plain components for the pieces you need."),
}


def _rn_package_checks(project_dir: Path) -> list:
    issues = []
    pkg_path = project_dir / "package.json"
    if not pkg_path.exists():
        return issues
    try:
        pkg = json.loads(pkg_path.read_text())
    except (json.JSONDecodeError, OSError):
        return issues
    deps = {}
    deps.update(pkg.get("dependencies", {}))
    deps.update(pkg.get("devDependencies", {}))
    for dep, (msg, fix) in HEAVY_DEPS.items():
        if dep in deps:
            issues.append({"category": "bundle_size", "severity": SEVERITY_INFO, "file": "package.json",
                           "message": msg, "excerpt": f'"{dep}": "{deps[dep]}"', "fix": fix})
    return issues


# ---------------------------------------------------------------------------
# Bundle size estimation
# ---------------------------------------------------------------------------

SKIP_DIRS = {
    "node_modules", ".gradle", "build", "Pods", "DerivedData",
    ".dart_tool", ".expo", ".git", "__pycache__", ".next", ".idea",
    "xcuserdata",
}

CODE_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".dart", ".swift", ".kt", ".java",
    ".m", ".mm", ".h", ".c", ".cpp",
}


def estimate_bundle_size(project_dir: Path) -> dict:
    """Source and asset bytes on disk (not the shipped bundle size)."""
    code = assets = other = code_files = asset_files = 0
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            try:
                size = (Path(root) / fname).stat().st_size
            except OSError:
                continue
            ext = os.path.splitext(fname)[1].lower()
            if ext in CODE_EXTENSIONS:
                code += size
                code_files += 1
            elif ext in IMAGE_EXTENSIONS or ext in {".mp4", ".mp3", ".wav", ".ttf", ".otf", ".json"}:
                assets += size
                asset_files += 1
            else:
                other += size
    return {
        "source_code_size": _fmt_bytes(code), "source_code_bytes": code, "source_code_files": code_files,
        "asset_size": _fmt_bytes(assets), "asset_bytes": assets, "asset_files": asset_files,
        "other_size": _fmt_bytes(other), "other_bytes": other,
        "total_size": _fmt_bytes(code + assets + other), "total_bytes": code + assets + other,
        "note": "bytes on disk, not the shipped binary size",
    }


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def next_actions(issues: list) -> list:
    """Up to three actions, ranked by severity weight then count, one per distinct message."""
    groups = {}
    for i in issues:
        g = groups.setdefault(i["message"], {"fix": i["fix"], "count": 0, "weight": 0})
        g["count"] += 1
        g["weight"] += SEVERITY_WEIGHT[i["severity"]]
    ranked = sorted(groups.items(), key=lambda kv: (-kv[1]["weight"], kv[0]))[:3]
    return [f"{msg} ({g['count']}x). Fix: {g['fix']}" for msg, g in ranked]


def build_result(project_dir: Path, platform: str):
    issues, files_read, lines_read, unreadable = scan_rules(project_dir, platform)
    if files_read == 0 and not unreadable:
        return None
    issues = analyze_images(project_dir) + issues
    by_sev = defaultdict(int)
    by_cat = defaultdict(list)
    for i in issues:
        by_sev[i["severity"]] += 1
        by_cat[i["category"]].append(i)
    return {
        "project": str(project_dir),
        "platform": platform,
        "verdict": "PASS" if not issues else f"FIX {len(issues)} issues",
        "read": {"source_files": files_read, "lines": lines_read, "unreadable_files": unreadable},
        "summary": {
            "total_issues": len(issues),
            "critical": by_sev.get(SEVERITY_CRITICAL, 0),
            "warnings": by_sev.get(SEVERITY_WARNING, 0),
            "info": by_sev.get(SEVERITY_INFO, 0),
        },
        "next_actions": next_actions(issues),
        "bundle_estimate": estimate_bundle_size(project_dir),
        "issues_by_category": {k: v for k, v in sorted(by_cat.items())},
        "issues": issues,
        "note": "Static code smells with heuristic thresholds. Not a measurement; profile on a device.",
    }


def print_text_report(r: dict):
    print(f"{r['verdict']}: {r['platform']} project {r['project']}")
    rd = r["read"]
    print(f"Read {rd['source_files']} source files ({rd['lines']} lines)"
          + (f"; could not read: {', '.join(rd['unreadable_files'])}" if rd["unreadable_files"] else ""))
    s = r["summary"]
    print(f"Findings: {s['critical']} critical, {s['warnings']} warnings, {s['info']} info")
    b = r["bundle_estimate"]
    print(f"On disk: source {b['source_code_size']} ({b['source_code_files']} files), "
          f"assets {b['asset_size']} ({b['asset_files']} files)")
    if r["next_actions"]:
        print("\nNext actions (ranked):")
        for n, a in enumerate(r["next_actions"], 1):
            print(f"  {n}. {a}")
    for category, items in r["issues_by_category"].items():
        print(f"\n[{category.replace('_', ' ')}] {len(items)}")
        for i in items:
            loc = f"{i['file']}:{i['line']}" if i.get("line") else (i.get("file") or "project")
            print(f"  {i['severity'].upper():8s} {loc}  {i['message']}")
            print(f"           > {i['excerpt']}")
            print(f"           fix: {i['fix']}")
    print("\nStatic scan with heuristic thresholds, not a measurement; profile on a device before claiming a speedup.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="app_performance_analyzer",
        description="Static scan of a mobile project for performance and leak patterns. "
                    "Exit 0 clean, 1 findings, 2 unusable input.",
        epilog="Example: python app_performance_analyzer.py ./my-app --platform react-native",
    )
    parser.add_argument("project_dir", help="Path to the mobile project directory")
    parser.add_argument("--platform", "-p", choices=sorted(PLATFORM_CONFIG), default=None,
                        help="Target platform (auto-detected if omitted)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", default=False, help="Alias for --format json")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    project_dir = Path(args.project_dir).resolve()
    if not project_dir.is_dir():
        sys.stderr.write(f"BLOCKED: '{args.project_dir}' is not a directory.\n")
        sys.exit(2)

    platform = args.platform or detect_platform(project_dir)
    if platform == "unknown":
        sys.stderr.write("BLOCKED: could not detect the platform (no pubspec.yaml, package.json "
                         "with react-native/expo, app/build.gradle or .swift files). Pass --platform.\n")
        sys.exit(2)

    result = build_result(project_dir, platform)
    if result is not None and result["read"]["unreadable_files"]:
        bad = ", ".join(result["read"]["unreadable_files"][:5])
        sys.stderr.write(f"BLOCKED: could not read as UTF-8: {bad}. Re-encode or exclude these files; the scan would be incomplete.\n")
        sys.exit(2)
    if result is None:
        exts = ", ".join(sorted(PLATFORM_CONFIG[platform][1]))
        sys.stderr.write(f"BLOCKED: no {platform} source files ({exts}) found under {project_dir}.\n")
        sys.exit(2)

    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_text_report(result)
    sys.exit(1 if result["issues"] else 0)


if __name__ == "__main__":
    main()
