"""Restrict Cargo metadata to the artifacts compiled for a package build."""
import json
from pathlib import Path
import sys

log = Path(sys.argv[1])
compiled = set()
for line in log.read_text(encoding="utf-8-sig").splitlines():
    if line:
        message = json.loads(line)
        if message.get("reason") == "compiler-artifact":
            compiled.add(message["package_id"])

metadata = json.load(sys.stdin)
root = metadata["resolve"]["root"] or metadata["workspace_members"][0]
if root not in compiled:
    raise SystemExit("The receiver is missing from the Cargo build artifact list")

metadata["packages"] = [package for package in metadata["packages"] if package["id"] in compiled]
nodes = []
for node in metadata["resolve"]["nodes"]:
    if node["id"] in compiled:
        node["dependencies"] = [dep for dep in node["dependencies"] if dep in compiled]
        node["deps"] = [dep for dep in node["deps"] if dep["pkg"] in compiled]
        nodes.append(node)
metadata["resolve"]["nodes"] = nodes
json.dump(metadata, sys.stdout)
