"""swsio.py - typed read/write of Defiance tagged-record files (.sws, .zones.swp, .units.swp; 📄2b).
File: u32 2, u32 count, then per record: u32 1, b'CWP', u8 1, u32 nprops, props (key\\0, u8 type, value).
Types: 0 u32, 1 f32, 2 string\\0, 5 vec3, 7 quaternion. Records are lists of [key, type, value] (order kept)."""
import struct
FMT = {0: "<I", 1: "<f", 5: "<3f", 7: "<4f"}

def read(path):
    d = open(path, "rb").read(); ver, n = struct.unpack_from("<II", d, 0); p = 8; out = []
    for _ in range(n):
        one, tag, b1, k = struct.unpack_from("<I3sBI", d, p); assert tag == b"CWP" and b1 == 1, (p, tag)
        p += 12; rec = []
        for _ in range(k):
            e = d.index(b"\0", p); key = d[p:e].decode("latin1"); t = d[e+1]; p = e + 2
            if t == 2:
                e2 = d.index(b"\0", p); v = d[p:e2].decode("latin1"); p = e2 + 1
            else:
                f = FMT[t]; v = struct.unpack_from(f, d, p); p += struct.calcsize(f); v = v[0] if len(v) == 1 else list(v)
            rec.append([key, t, v])
        out.append(rec)
    assert p == len(d), (p, len(d))
    return ver, out

def write(path, recs, ver=2):
    b = bytearray(struct.pack("<II", ver, len(recs)))
    for rec in recs:
        b += struct.pack("<I3sBI", 1, b"CWP", 1, len(rec))
        for key, t, v in rec:
            b += key.encode("latin1") + b"\0" + bytes([t])
            if t == 2: b += str(v).encode("latin1") + b"\0"
            else: b += struct.pack(FMT[t], *(v if isinstance(v, (list, tuple)) else [v]))
    open(path, "wb").write(bytes(b))

def get(rec, key, default=None):
    for k, t, v in rec:
        if k == key: return v
    return default

def set_(rec, key, v, t=None):
    for r in rec:
        if r[0] == key: r[2] = v; return rec
    rec.append([key, t, v]); return rec
