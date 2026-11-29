"""
Minimal reader for AerynOS stone.index files (a "repository" stone: one zstd-compressed
Meta payload per package, back to back).

Record layout, from aerynOS/os-tools crates/stone/src/payload/meta.rs:
    u32 length   size of the value in bytes, big endian (strings include their NUL)
    u16 tag      1 Name, 2 Architecture, 3 Version, 7 SourceID, 11 Release, ...
    u8  kind     1..8 integers, 9 string, 10/11 dependency/provider (leading kind byte), other: raw
    u8  padding
    value[length]

Only what the site needs is decoded: name, version, release and source id.
Needs libzstd (via ctypes) so the workflow doesn't depend on a pip package.
"""

import ctypes

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

TAG_NAME, TAG_VERSION, TAG_SOURCE_ID, TAG_RELEASE = 1, 3, 7, 11
KIND_STRING = 9
# kind -> (size, signed) for the integer kinds
INT_KINDS = {1: (1, True), 2: (1, False), 3: (2, True), 4: (2, False),
             5: (4, True), 6: (4, False), 7: (8, True), 8: (8, False)}


class _InBuf(ctypes.Structure):
    _fields_ = [("src", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


class _OutBuf(ctypes.Structure):
    _fields_ = [("dst", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


def load_zstd():
    for c in ("/usr/lib/libzstd.so.1", "/usr/lib/x86_64-linux-gnu/libzstd.so.1",
              "/usr/lib64/libzstd.so.1", "libzstd.so.1", "libzstd.so"):
        try:
            return ctypes.CDLL(c)
        except OSError:
            continue
    raise RuntimeError("Could not load libzstd.so.1")


def _decompress_frame(lib, buf, start, end):
    """Decompress one frame starting at buf[start]. Returns (payload bytes, bytes consumed)."""
    lib.ZSTD_createDStream.restype = ctypes.c_void_p
    lib.ZSTD_freeDStream.argtypes = [ctypes.c_void_p]
    lib.ZSTD_initDStream.argtypes = [ctypes.c_void_p]
    lib.ZSTD_initDStream.restype = ctypes.c_size_t
    lib.ZSTD_decompressStream.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OutBuf), ctypes.POINTER(_InBuf)]
    lib.ZSTD_decompressStream.restype = ctypes.c_size_t
    lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
    lib.ZSTD_isError.restype = ctypes.c_uint

    ds = lib.ZSTD_createDStream()
    try:
        lib.ZSTD_initDStream(ds)
        base = ctypes.addressof(buf)
        in_buf = _InBuf(base + start, end - start, 0)
        out = ctypes.create_string_buffer(1 << 17)
        chunks = []
        while True:
            out_buf = _OutBuf(ctypes.addressof(out), len(out), 0)
            before = in_buf.pos
            ret = lib.ZSTD_decompressStream(ds, ctypes.byref(out_buf), ctypes.byref(in_buf))
            if lib.ZSTD_isError(ret):
                return b"", 0
            chunks.append(out.raw[:out_buf.pos])
            if ret == 0:  # frame fully decoded
                return b"".join(chunks), in_buf.pos
            if in_buf.pos == before and out_buf.pos == 0:
                return b"", 0  # no progress: truncated input
    finally:
        lib.ZSTD_freeDStream(ds)


def parse_records(payload):
    """Decode name/version/release/source-id from one Meta payload. Returns a dict or None."""
    rec = {}
    j = 0
    # Skip any leading bytes until the first Name record (tag 1, kind string).
    while j + 8 <= len(payload):
        length = int.from_bytes(payload[j:j + 4], "big")
        tag = int.from_bytes(payload[j + 4:j + 6], "big")
        if tag == TAG_NAME and payload[j + 6] == KIND_STRING and 0 < length < 512 and j + 8 + length <= len(payload):
            break
        j += 1
    else:
        return None

    while j + 8 <= len(payload):
        length = int.from_bytes(payload[j:j + 4], "big")
        tag = int.from_bytes(payload[j + 4:j + 6], "big")
        kind = payload[j + 6]
        data = payload[j + 8:j + 8 + length]
        if len(data) != length:
            break
        if kind == KIND_STRING:
            text = data.rstrip(b"\x00").decode("utf-8", errors="replace")
            if tag == TAG_NAME: rec["name"] = text
            elif tag == TAG_VERSION: rec["version"] = text
            elif tag == TAG_SOURCE_ID: rec["source"] = text
        elif kind in INT_KINDS and tag == TAG_RELEASE:
            size, signed = INT_KINDS[kind]
            if length == size:
                rec["release"] = int.from_bytes(data, "big", signed=signed)
        j += 8 + length
    return rec if "name" in rec else None


def parse_stone_index(lib, data):
    """Return one dict per package found in the index bytes."""
    buf = ctypes.create_string_buffer(data, len(data))
    records = []
    pos = data.find(ZSTD_MAGIC)
    while pos != -1:
        payload, used = _decompress_frame(lib, buf, pos, len(data))
        if payload and used:
            rec = parse_records(payload)
            if rec:
                records.append(rec)
            pos = data.find(ZSTD_MAGIC, pos + used)
        else:
            pos = data.find(ZSTD_MAGIC, pos + 4)
    return records
