#!/usr/bin/env python3
"""
fetch-channels.py
Fetches live repository stream metadata from cdn.aerynos.dev for the main Channel
(specifically stream/volatile and stream/unstable), reads their binary stone.index files
(see stone_index.py) and writes static/data/channels.json: which packages each stream has and
the version of each recipe as built there.
"""

import urllib.request
import json
import ctypes
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stone_index  # noqa: E402

ROOT_INDEX_URL = "https://cdn.aerynos.dev/main/moss-root-index.json"
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "..", "static", "data", "channels.json")
MIN_PACKAGES = 500  # the real streams hold ~2000 names each


def http_get(req, timeout, attempts=3):
    """GET with a few retries; the CDN occasionally resets connections."""
    last = None
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as e:  # noqa: BLE001 - report the last one
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET {req.full_url} failed after {attempts} attempts: {last}")


def read_stream(libzstd, url):
    """Download one stone.index and return (sorted package names, {recipe: "version-release"})."""
    print(f"Fetching index from {url}...")
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0.0"})
    records = stone_index.parse_stone_index(libzstd, http_get(req, timeout=60))
    names = sorted({r["name"] for r in records})

    # One entry per recipe (SourceID). Prefer the binary package named like the recipe.
    versions = {}
    for r in records:
        src, ver, rel = r.get("source"), r.get("version"), r.get("release")
        if not (src and ver and rel is not None):
            continue
        if src not in versions or r["name"] == src:
            versions[src] = f"{ver}-{rel}"
    return names, dict(sorted(versions.items()))


def main():
    start = time.time()
    print("Starting aerynOS channel indexer...")
    try:
        libzstd = stone_index.load_zstd()
    except Exception as e:
        print(f"Error loading libzstd: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Reading root index from {ROOT_INDEX_URL}...")
    req = urllib.request.Request(ROOT_INDEX_URL, headers={"User-Agent": "curl/8.0.0"})
    root_data = json.loads(http_get(req, timeout=15).decode())

    volatile_history = root_data.get("streams", {}).get("volatile", {}).get("history")
    unstable_history = root_data.get("streams", {}).get("unstable", {}).get("history")

    if not volatile_history or not unstable_history:
        print("Could not resolve volatile/unstable history IDs from root index.", file=sys.stderr)
        sys.exit(1)

    print(f"Resolved history IDs: volatile={volatile_history}, unstable={unstable_history}")

    v_url = f"https://cdn.aerynos.dev/main/history/{volatile_history}/x86_64/stone.index"
    u_url = f"https://cdn.aerynos.dev/main/history/{unstable_history}/x86_64/stone.index"

    volatile_packages, volatile_versions = read_stream(libzstd, v_url)
    unstable_packages, unstable_versions = read_stream(libzstd, u_url)

    v_set = set(volatile_packages)
    u_set = set(unstable_packages)

    # A truncated download or format change would decode to a handful of names.
    # Better to fail (and keep the committed file) than to mark everything recipe-only.
    for label, names in (("volatile", volatile_packages), ("unstable", unstable_packages)):
        if len(names) < MIN_PACKAGES:
            print(f"Only {len(names)} {label} packages parsed (expected >= {MIN_PACKAGES}); keeping existing channels.json.", file=sys.stderr)
            sys.exit(1)

    output = {
        "volatileHistory": volatile_history,
        "unstableHistory": unstable_history,
        "volatileTotal": len(volatile_packages),
        "unstableTotal": len(unstable_packages),
        "volatileOnlyCount": len(v_set - u_set),
        "unstableOnlyCount": len(u_set - v_set),
        "bothCount": len(v_set & u_set),
        "volatilePackages": volatile_packages,
        "unstablePackages": unstable_packages,
        # recipe name -> "version-release" as built in each stream
        "volatileVersions": volatile_versions,
        "unstableVersions": unstable_versions
    }

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

    # Only touch the file when the content changed, so the daily job doesn't commit noise.
    # generatedAt is kept from the old file when nothing else differs.
    now = datetime.now(timezone.utc).isoformat()
    try:
        with open(OUTPUT_FILE, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if old and {k: v for k, v in old.items() if k != "generatedAt"} == output:
        print("channels.json unchanged.")
        return
    output = {"generatedAt": now, **output}

    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
        f.write("\n")
    os.replace(tmp, OUTPUT_FILE)

    elapsed = time.time() - start
    print(f"Successfully generated {OUTPUT_FILE} in {elapsed:.2f}s:")
    print(f"  Volatile packages : {len(volatile_packages)}")
    print(f"  Unstable packages : {len(unstable_packages)}")
    print(f"  Volatile-only     : {len(v_set - u_set)}")
    print(f"  Unstable-only     : {len(u_set - v_set)}")
    print(f"  Versions recorded : {len(volatile_versions)} volatile, {len(unstable_versions)} unstable")

if __name__ == "__main__":
    main()
