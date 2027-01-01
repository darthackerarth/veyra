"""Record desktop runtime dependencies and copy their redistribution notices."""
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import shutil
import sys
import tkinter

notice_dir = Path(sys.argv[1])
libraries = [line.split("==")[0] for line in
             Path("packaging/windows/requirements.txt").read_text().splitlines() if line]
components = []
for library in libraries:
    distribution = metadata.distribution(library)
    components.append({"type": "library", "name": library, "version": distribution.version,
                       "purl": f"pkg:pypi/{library.lower()}@{distribution.version}"})
    for index, entry in enumerate(distribution.files or []):
        if entry.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
            source = distribution.locate_file(entry)
            if source.is_file():
                shutil.copyfile(source, notice_dir / f"{library}-{index}-{entry.name}")

base = Path(sys.base_prefix)
for name in ("LICENSE.txt", "tcl/tcl8.6/license.terms", "tcl/tk8.6/license.terms"):
    if (base / name).is_file():
        shutil.copyfile(base / name, notice_dir / name.replace("/", "-"))

components.extend([
    {"type": "library", "name": "CPython", "version": platform.python_version()},
    {"type": "library", "name": "Tcl/Tk", "version": tkinter.Tcl().eval("info patchlevel")},
])
json.dump({"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "metadata": {"component": {"type": "application", "name": "Veyra desktop", "version": "0.3.0-alpha"}},
           "components": components}, sys.stdout, indent=2)
print()
