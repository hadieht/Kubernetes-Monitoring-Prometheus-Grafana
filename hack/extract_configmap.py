#!/usr/bin/env python3
"""Write every data key of a ConfigMap manifest to OUT_DIR/<key>.

Used by CI (and locally) so promtool/amtool can check the configuration that
is embedded in the Kubernetes ConfigMaps.

Usage: extract_configmap.py <configmap.yaml> <out_dir>
"""
import pathlib
import sys

import yaml


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    src, out_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    for doc in yaml.safe_load_all(src.read_text()):
        if not doc or doc.get("kind") != "ConfigMap":
            continue
        for key, value in (doc.get("data") or {}).items():
            (out_dir / key).write_text(value)
            print(f"wrote {out_dir / key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
