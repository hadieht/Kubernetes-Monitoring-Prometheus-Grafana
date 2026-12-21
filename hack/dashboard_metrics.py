#!/usr/bin/env python3
"""List every metric name used by the Grafana dashboards.

Walks all PromQL expressions (panel targets and templating queries) in
GrafanaMonitoringDashboard/*.json and prints one line per metric name:

    <metric>\t<dashboard>[,<dashboard>...]

With --check <names-file> (one metric name per line, "#" starts a comment;
see hack/known-metrics.txt) it prints only names that are NOT in that file
and exits 1 if any are found.

Usage: dashboard_metrics.py [--check names.txt] [dashboard_dir]
"""
import json
import pathlib
import re
import sys

KEYWORDS = {
    # aggregation operators / functions are filtered by the "(" lookahead,
    # these are the bare keywords that can appear without one.
    "by", "without", "on", "ignoring", "group_left", "group_right", "offset",
    "bool", "and", "or", "unless", "inf", "nan", "le", "atan2",
}
GROUPING = re.compile(r"\b(by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)")
IDENT = re.compile(r"(?<![\w:$.])([a-zA-Z_:][a-zA-Z0-9_:]*)(?![\w:])")


def exprs(node):
    if isinstance(node, dict):
        if node.get("type") == "datasource":
            return  # templating variable listing datasources, not PromQL
        for key, value in node.items():
            if key in ("expr", "query") and isinstance(value, str):
                yield value
            elif key == "query" and isinstance(value, dict) and isinstance(value.get("query"), str):
                yield value["query"]
            else:
                yield from exprs(value)
    elif isinstance(node, list):
        for item in node:
            yield from exprs(item)


def metric_names(expr):
    # Grafana templating helpers: label_values(metric{..}, label) -> metric{..}
    expr = re.sub(r"label_values\(([^,()]*(?:\{[^}]*\})?)\s*,\s*\w+\)", r"\1", expr)
    expr = re.sub(r"label_values\((\w+)\)", "", expr)  # label_values(label)
    expr = re.sub(r"(query_result|metrics)\(", "(", expr)
    expr = re.sub(r'"(?:\\.|[^"\\])*"', '""', expr)  # string literals
    expr = re.sub(r"'(?:\\.|[^'\\])*'", "''", expr)
    expr = re.sub(r"\{[^}]*\}", "", expr)  # label matchers
    expr = re.sub(r"\[[^\]]*\]", "", expr)  # range / subquery selectors
    expr = GROUPING.sub("", expr)
    expr = re.sub(r"\$\{?\w+(:\w+)?\}?", "", expr)  # Grafana variables
    names = set()
    for match in IDENT.finditer(expr):
        name = match.group(1)
        rest = expr[match.end():].lstrip()
        if rest.startswith("("):
            continue  # function or aggregation
        if name.lower() in KEYWORDS or re.fullmatch(r"\d.*|e\d+", name):
            continue
        names.add(name)
    return names


def main(argv):
    check = None
    if len(argv) >= 2 and argv[0] == "--check":
        check = {line.split("#", 1)[0].strip()
                 for line in pathlib.Path(argv[1]).read_text().splitlines()} - {""}
        argv = argv[2:]
    root = pathlib.Path(argv[0] if argv else "GrafanaMonitoringDashboard")
    usage = {}
    for path in sorted(root.glob("*.json")):
        for expr in exprs(json.loads(path.read_text())):
            for name in metric_names(expr):
                usage.setdefault(name, set()).add(path.stem.strip())
    missing = 0
    for name in sorted(usage):
        if check is not None and name in check:
            continue
        missing += 1
        print(f"{name}\t{','.join(sorted(usage[name]))}")
    if check is not None:
        print(f"{len(usage)} metric names, {missing} not found", file=sys.stderr)
        return 1 if missing else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
