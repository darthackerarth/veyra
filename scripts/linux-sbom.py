#!/usr/bin/env python3
"""Generate a CycloneDX inventory of the Rust receiver's resolved target graph."""
import json
import sys

metadata = json.load(sys.stdin)
root = metadata["resolve"]["root"] or metadata["workspace_members"][0]

def component(package):
    origin = package["source"] or ""
    item = {
        "type": "application" if package["id"] == root else "library",
        "name": package["name"],
        "version": package["version"],
        "bom-ref": package["id"],
    }
    if "crates.io" in origin:
        item["purl"] = f"pkg:cargo/{package['name']}@{package['version']}"
    return item

packages = sorted(metadata["packages"], key=lambda item: (item["name"], item["version"]))
json.dump({
    "bomFormat": "CycloneDX",
    "specVersion": "1.5",
    "version": 1,
    "metadata": {"component": component(next(item for item in packages if item["id"] == root))},
    "components": [component(item) for item in packages if item["id"] != root],
    "dependencies": [
        {"ref": node["id"], "dependsOn": sorted(node["dependencies"])}
        for node in sorted(metadata["resolve"]["nodes"], key=lambda node: node["id"])
    ],
}, sys.stdout, indent=2)
print()
