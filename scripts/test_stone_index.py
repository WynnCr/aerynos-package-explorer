#!/usr/bin/env python3
"""Round-trip test for stone_index.py using synthetic indexes built from the documented format."""
import ctypes, os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import stone_index as si

lib = si.load_zstd()
lib.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
lib.ZSTD_compress.restype = ctypes.c_size_t
lib.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
lib.ZSTD_compressBound.restype = ctypes.c_size_t

def record(tag, kind, value):
    if kind == 9: data = value.encode() + b"\0"
    elif kind == 8: data = struct.pack(">Q", value)
    elif kind == 10: data = bytes([6]) + value.encode() + b"\0"
    return struct.pack(">IHBB", len(data), tag, kind, 0) + data

def frame(payload):
    out = ctypes.create_string_buffer(lib.ZSTD_compressBound(len(payload)))
    n = lib.ZSTD_compress(out, len(out), payload, len(payload), 3)
    return out.raw[:n]

def package(name, version, release, source, deps=0, desc="x"):
    p = record(1, 9, name) + record(2, 9, "x86_64") + record(3, 9, version) + record(4, 9, "s") + record(5, 9, desc)
    p += record(7, 9, source) + record(11, 8, release) + record(13, 8, 1)
    for i in range(deps): p += record(8, 10, f"dep{i}")
    return p

failed = 0
def check(label, actual, expected):
    global failed
    ok = actual == expected
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"\n   expected {expected!r}\n   actual   {actual!r}"))
    failed += not ok

junk = b"\0" * 24 + b"\x01\x02\x03"  # stands in for stone headers between payloads
idx = junk + frame(package("nano", "8.4", 12, "nano")) + junk
idx += frame(package("nano-devel", "8.4", 12, "nano")) + junk
idx += frame(package("big", "1.2.3", 7, "big", deps=20000, desc="d" * 300000)) + junk  # > 128 KiB when decompressed
idx += frame(package("tail", "0.1", 1, "tail"))
recs = si.parse_stone_index(lib, idx)
check("all frames found", [r["name"] for r in recs], ["nano", "nano-devel", "big", "tail"])
check("version/release/source", (recs[0]["version"], recs[0]["release"], recs[0]["source"]), ("8.4", 12, "nano"))
check("large payload still decodes", (recs[2]["version"], recs[2]["release"]), ("1.2.3", 7))
check("garbage gives nothing", si.parse_stone_index(lib, b"not a stone index"), [])
check("truncated frame is skipped", len(si.parse_stone_index(lib, frame(package("a", "1", 1, "a"))[:-6])), 0)

# --- end to end through fetch-channels.py's main(), with the network faked ---
import importlib.util, json, tempfile
spec = importlib.util.spec_from_file_location("fc", os.path.join(os.path.dirname(__file__), "fetch-channels.py"))
fc = importlib.util.module_from_spec(spec); spec.loader.exec_module(fc)
fc.OUTPUT_FILE = tempfile.mktemp(suffix=".json")
fc.MIN_PACKAGES = 2
root = {"streams": {"volatile": {"history": "v1"}, "unstable": {"history": "u1"}}}
def stream(rows):
    return b"".join(junk + frame(package(*r)) for r in rows)
streams = {
    "v1": stream([("nano", "8.5", 1, "nano"), ("nano-devel", "8.5", 1, "nano"), ("zlib", "1.3", 4, "zlib")]),
    "u1": stream([("nano-devel", "8.4", 12, "nano"), ("nano", "8.4", 12, "nano"), ("zlib", "1.3", 4, "zlib")]),
}
def fake_get(req, timeout, attempts=3):
    u = req.full_url
    return json.dumps(root).encode() if u.endswith("moss-root-index.json") else streams[u.split("/history/")[1].split("/")[0]]
fc.http_get = fake_get
fc.main()
out = json.load(open(fc.OUTPUT_FILE))
check("unstable versions per recipe", out["unstableVersions"], {"nano": "8.4-12", "zlib": "1.3-4"})
check("volatile versions per recipe", out["volatileVersions"], {"nano": "8.5-1", "zlib": "1.3-4"})
check("package names", out["unstablePackages"], ["nano", "nano-devel", "zlib"])
first = open(fc.OUTPUT_FILE).read(); fc.main()
check("second run leaves file byte-identical", open(fc.OUTPUT_FILE).read(), first)
os.remove(fc.OUTPUT_FILE)

sys.exit(1 if failed else 0)
