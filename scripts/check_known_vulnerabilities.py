"""Look up every locked package version in the public OSV database (https://osv.dev).

A developer's check before a release; the application itself never uses the network. Only the
names and versions in uv.lock and r-runtime/renv.lock are sent:

    uv run python scripts/check_known_vulnerabilities.py

Exit status: 0 nothing known, 1 something found, 2 the lookup itself failed. Libraries that
are bundled inside packages (Qt, expat, OpenSSL, SQLite) are not covered.
"""

from __future__ import annotations

import json
import ssl
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://api.osv.dev/v1/querybatch"
# Old versions with published problems: the lookup must find them, or its answer means nothing.
KNOWN_BAD = [("PyPI", "pillow", "9.0.0")]


def locked_packages() -> list[tuple[str, str, str]]:
    python = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    r = json.loads((ROOT / "r-runtime/renv.lock").read_text(encoding="utf-8"))["Packages"]
    own = {"pyr-stateplot"}
    return [("PyPI", p["name"], p["version"]) for p in python if p["name"] not in own] + [
        ("CRAN", name, entry["Version"]) for name, entry in r.items()
    ]


def certificates() -> ssl.SSLContext:
    """The usual checks. Python from python.org has no list of authorities until its installer
    script is run; the list of macOS and Linux is used then."""
    context = ssl.create_default_context()
    system = Path("/etc/ssl/cert.pem")
    if not context.cert_store_stats()["x509_ca"] and system.is_file():
        context.load_verify_locations(system)
    return context


def lookup(packages: list[tuple[str, str, str]]) -> list[list[str]]:
    queries = [
        {"package": {"name": name, "ecosystem": ecosystem}, "version": version}
        for ecosystem, name, version in packages
    ]
    request = urllib.request.Request(
        URL,
        data=json.dumps({"queries": queries}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60, context=certificates()) as response:
        results = json.load(response)["results"]
    if len(results) != len(packages):
        raise ValueError("the answer does not cover every package")
    return [[v["id"] for v in result.get("vulns", [])] for result in results]


def main() -> int:
    packages = locked_packages()
    try:
        *found, control = lookup([*packages, *KNOWN_BAD])
    except (OSError, ValueError, KeyError) as exc:
        print(f"The lookup failed: {exc}")
        return 2
    if not control:
        print("The lookup did not find a package that is known to be vulnerable")
        return 2
    problems = [(p, ids) for p, ids in zip(packages, found, strict=True) if ids]
    for (ecosystem, name, version), ids in problems:
        print(f"{ecosystem} {name} {version}: {', '.join(ids)}")
    print(f"{len(packages)} locked packages checked, {len(problems)} with known vulnerabilities")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
