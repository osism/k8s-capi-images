#!/usr/bin/env python3
"""Append the versions pinned in this repo's build tooling to a CycloneDX SBOM
that Syft generated: the image-builder commit, the pip packages and the Ansible
collections of the build venv. Also drops the random serial number and the
timestamp and moves the deprecated tool "author" to "authors", so the same
inputs give the same file. Usage: extend-sbom.py FILE"""

import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

ENV = Path("elements/k8s-capi/environment.d/10-k8s-capi.bash")
INSTALL = Path("elements/k8s-capi/install.d/50-install-ansible")

found = {}


def add(name, version, purl):
    found.setdefault(
        purl,
        {"bom-ref": purl, "type": "library", "name": name, "version": version, "purl": purl},
    )


def one(pattern, text, source):
    m = re.search(pattern, text, re.MULTILINE)
    if not m:
        raise SystemExit(f"{source}: no match for {pattern}")
    return m


env = ENV.read_text(encoding="utf-8")
ref = one(r"^export DIB_K8S_IMAGE_BUILDER_REF=\$\{\w+:-([0-9a-f]{40})\}$", env, ENV)[1]
add("kubernetes-sigs/image-builder", ref, f"pkg:github/kubernetes-sigs/image-builder@{ref}")

install = INSTALL.read_text(encoding="utf-8")
for name, version in re.findall(r"'([\w-]+)==([\w.]+)'", install):
    add(name, version, f"pkg:pypi/{name}@{quote(version)}")
for name, version in re.findall(r"'([\w]+\.[\w]+):==([\w.]+)'", install):
    add(
        name,
        version,
        f"pkg:generic/{name}@{version}?download_url=https://galaxy.ansible.com",
    )
if len(found) < 4:
    raise SystemExit(f"{INSTALL}: expected 3 pins and the image-builder ref")

sbom_file = sys.argv[1]
with open(sbom_file, encoding="utf-8") as f:
    sbom = json.load(f)
# Syft still writes the deprecated "author"; CycloneDX 1.6+ wants "authors".
for tool in sbom.get("metadata", {}).get("tools", {}).get("components", []):
    if "author" in tool:
        tool["authors"] = [{"name": tool.pop("author")}]
sbom.pop("serialNumber", None)
sbom.get("metadata", {}).pop("timestamp", None)
known = {c.get("purl") for c in sbom.get("components", [])}
sbom.setdefault("components", []).extend(
    c for p, c in sorted(found.items()) if p not in known
)
with open(sbom_file, "w", encoding="utf-8") as f:
    json.dump(sbom, f, indent=2)
    f.write("\n")
print(f"added {len(found)} components", file=sys.stderr)
