"""grassio.py - read/write Defiance .grass files (instanced grass; 📄2b).
GRSS u8 7 | HEAD u32 4 f32 a f32 b f32 c | DATA layer-name\\0 u32 ncells u32 0 | per cell: u16 y, u16 x (1 m cell), u32 n, u32 0,
then n x 40 bytes: u64 type id, f32 x, y, z, f32 nx, ny, nz (ground normal), f32 s1, s2 (size/variation). Layout inferred 14 Nov
from 5th_mission (Nueva Tortuga); one layer 'default' seen."""
import struct
def read(path):
    d = open(path, "rb").read(); assert d[:4] == b"GRSS"
    p = 5; assert d[p:p+4] == b"HEAD"; hn = struct.unpack_from("<I", d, p + 4)[0]; head = struct.unpack_from("<3f", d, p + 8); p += 8 + 12
    layers = []
    while p < len(d):
        assert d[p:p+4] == b"DATA", (p, d[p:p+8]); p += 4
        e = d.index(b"\0", p); name = d[p:e].decode(); p = e + 1
        nc, z = struct.unpack_from("<II", d, p); p += 8; inst = []
        for _ in range(nc):
            cy, cx, n, z2 = struct.unpack_from("<HHII", d, p); p += 12
            for _ in range(n):
                t = struct.unpack_from("<Q", d, p)[0]; v = struct.unpack_from("<8f", d, p + 8); p += 40; inst.append((t,) + v)
        layers.append((name, inst))
    return dict(version=d[4], hn=hn, head=head), layers
def write(path, meta, layers):
    b = bytearray(b"GRSS" + bytes([meta.get("version", 7)]) + b"HEAD" + struct.pack("<I3f", meta.get("hn", 4), *meta["head"]))
    for name, inst in layers:
        cells = {}
        for it in inst: cells.setdefault((int(it[2]), int(it[1])), []).append(it)
        b += b"DATA" + name.encode() + b"\0" + struct.pack("<II", len(cells), 0)
        for (cy, cx), L in sorted(cells.items()):
            b += struct.pack("<HHII", cy, cx, len(L), 0)
            for it in L: b += struct.pack("<Q8f", *it)
    open(path, "wb").write(bytes(b))
