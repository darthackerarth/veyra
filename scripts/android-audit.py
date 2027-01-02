"""Write a CycloneDX inventory and audit resolved Android Maven coordinates."""
import argparse
import json
from pathlib import Path
import sys
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("version")
    parser.add_argument("--sbom", type=Path)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    artifacts = {}
    for row in args.inventory.read_text(encoding="utf-8").splitlines():
        if row:
            scope, group, name, version = row.split("\t")
            artifacts.setdefault((group, name, version), set()).add(scope)
    if not artifacts or not any("runtime" in scopes for scopes in artifacts.values()):
        raise RuntimeError("Android runtime dependency inventory is empty")
    components = []
    for (group, name, version), scopes in sorted(artifacts.items()):
        components.append({
            "type": "library", "group": group, "name": name, "version": version,
            "purl": f"pkg:maven/{group}/{name}@{version}",
            "properties": [{"name": "veyra:dependency-scope", "value": ",".join(sorted(scopes))}],
        })
    if args.sbom:
        args.sbom.write_text(json.dumps({
            "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "name": "Veyra Android",
                                       "version": args.version}},
            "components": components,
        }, indent=2) + "\n", encoding="utf-8")
    if not args.audit:
        return 0
    payload = {"queries": [
        {"package": {"ecosystem": "Maven", "name": f"{group}:{name}"}, "version": version}
        for group, name, version in artifacts
    ]}
    request = urllib.request.Request("https://api.osv.dev/v1/querybatch",
        data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=45) as response:
        results = json.load(response)["results"]
    if len(results) != len(artifacts):
        raise RuntimeError("OSV returned an incomplete audit")
    findings = 0
    for (group, name, version), result in zip(artifacts, results):
        if result.get("next_page_token"):
            raise RuntimeError("OSV returned a paginated audit")
        for advisory in result.get("vulns", []):
            scope = ",".join(sorted(artifacts[group, name, version]))
            print(f"{scope} {group}:{name}:{version} {advisory['id']}")
            findings += 1
    print(f"OSV checked {len(artifacts)} resolved Maven coordinates. Findings {findings}.")
    return bool(findings)


if __name__ == "__main__":
    sys.exit(main())
