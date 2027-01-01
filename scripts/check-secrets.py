#!/usr/bin/env python3
"""Reject common credential formats in Git's staged tree; print only filenames."""
import os
from pathlib import PurePosixPath
import re
import subprocess

patterns = re.compile(
    rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|"
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[0-9A-Za-z_-]{35})"
)

names = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
violations = []
for raw in filter(None, names):
    name = os.fsdecode(raw)
    path = PurePosixPath(name)
    if (path.parts[0] in {".aws", ".agents", ".codex", "dist", "target"}
            or path.name in {"local.properties", ".env"}
            or path.suffix.lower() in {".key", ".pem", ".der", ".jks", ".keystore", ".p12", ".apk", ".aab"}):
        violations.append(name)
        continue
    data = subprocess.check_output(["git", "show", ":" + name])
    if patterns.search(data):
        violations.append(name)
if violations:
    raise SystemExit("Review sensitive files: " + ", ".join(violations))
print("No credential patterns in the staged tree.")
