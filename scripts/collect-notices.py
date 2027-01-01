#!/usr/bin/env python3
"""Copy notices shipped by crates in the resolved Cargo graph."""
import json
from pathlib import Path
import shutil
import sys

output = Path(sys.argv[1])
for package in json.load(sys.stdin)["packages"]:
    if not package["source"]:
        continue
    directory = Path(package["manifest_path"]).parent
    notices = [
        path for path in directory.iterdir()
        if path.is_file() and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
    ]
    if package["license_file"]:
        notices.append(directory / package["license_file"])
    if not notices:
        raise SystemExit(f"No distributed license text found for {package['name']}")
    target = output / f"{package['name']}-{package['version']}"
    target.mkdir(parents=True, exist_ok=True)
    for notice in set(notices):
        shutil.copyfile(notice, target / notice.name)
