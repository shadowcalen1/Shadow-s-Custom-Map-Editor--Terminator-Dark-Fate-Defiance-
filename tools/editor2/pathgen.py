"""pathgen.py - an empty but well-formed navigation file (<map>.path) for a terrain size (📄5.2f "Placeholder path file").

The official editor needs a .path of the map's size before the first bake (some bridge decks crash Open Spawn without one,
📄2b), and the Workshop package must not ship the game's own .path files. This writes the engine's Recast/Detour tile-cache
layout (📄2b, decoded 6 Nov and 26 Nov) with the four navmeshes the game uses and no tiles at all: units cannot move on it,
the official editor's Update path map replaces it.

Layout: head (magic a2de4f9f, 0, 0, f32 min height, f32 size x, f32 size y, f32 max height, 0); two off-mesh link blocks
('TEST', 2, count, links, abbaacab), here empty; u32 byte length of each navmesh section; per navmesh: u32 tiles x, tiles y,
'TESL' + dtTileCacheParams (orig, cs, ch, width, height, walkable height/radius/climb, max simplification error, max tiles
= 3 x tiles x tiles y, max obstacles), one u32 0 per empty tile slot, one 0 byte, 'TESE' + u32 0 + dtNavMeshParams (orig,
tile width, tile height, max tiles, max polys). Agent settings as the official editor wrote them for Chattanooga (26 Nov).
"""
import math, struct

# cs, ch, layer width, height, agent height, radius, climb, max simplification error (float32 bytes as the editor writes them)
NAVMESHES = [bytes.fromhex("dc43d53d0000003e8000000080000000cdccec3fe5f29f3e000000406666a63f"),   # 0: walks slopes (hovering)
             bytes.fromhex("dc43d53d0000003e8000000080000000cdccec3fe5f29f3e000000406666a63f"),   # 1: infantry
             bytes.fromhex("abaaaa3e0000003e80000000800000000000c03f0000803f0000803f6666a63f"),   # 2: wheeled
             bytes.fromhex("9a99993e0000003e8000000080000000000040409a99d93f0000803f6666a63f")]   # 3: tanks
MAX_OBSTACLES = 16384
LAYERS = [2, 2, 1, 2]       # dtNavMeshParams max tiles = next power of two of LAYERS x tiles (at most 2^14; max polys fill
                            # 22 bits); matches the editor's files for 512, 1024 and 2048 m maps (26 Nov)

def _pow2(n):
    p = 1
    while p < n: p *= 2
    return p

def make(size_m, zmin=0.0, zmax=100.0):
    out = bytearray(struct.pack("<3I4fI", 0x9F4FDEA2, 0, 0, zmin, float(size_m), float(size_m), zmax, 0))
    for _ in range(2): out += b"TEST" + struct.pack("<2I", 2, 0) + bytes.fromhex("abbaacab")
    secs = []
    for blob, lay in zip(NAVMESHES, LAYERS):
        cs = struct.unpack_from("<f", blob, 0)[0]; tile = struct.unpack("<f", struct.pack("<f", cs * 128))[0]
        nt = math.ceil(size_m / tile - 1e-6); max_tiles = 3 * nt * nt
        mt = min(_pow2(lay * nt * nt), 1 << 14); mp = 1 << (22 - int(math.log2(mt)))
        s = bytearray(struct.pack("<2I", nt, nt)) + b"TESL" + struct.pack("<3f", 0.0, zmin, 0.0) + blob + struct.pack("<2i", max_tiles, MAX_OBSTACLES)
        s += bytes(4 * max_tiles) + b"\0"
        s += b"TESE" + struct.pack("<I3f2f2I", 0, 0.0, zmin, 0.0, tile, tile, mt, mp)
        secs.append(bytes(s))
    out += struct.pack("<%dI" % len(secs), *[len(s) for s in secs])
    for s in secs: out += s
    return bytes(out)

def check(d):
    """parse a .path the way it is laid out above -> list of (tiles x, used tiles, slots); raises if malformed"""
    assert struct.unpack_from("<I", d, 0)[0] == 0x9F4FDEA2, "not a .path"
    p = 32
    for _ in range(2):
        assert d[p:p + 4] == b"TEST", f"TEST expected at {p}"
        n = struct.unpack_from("<I", d, p + 8)[0]; p += 12 + 36 * n
        assert d[p:p + 4] == bytes.fromhex("abbaacab"), f"marker expected at {p}"; p += 4
    k = d.count(b"TESL"); sizes = struct.unpack_from("<%dI" % k, d, p); p += 4 * k; out = []
    for sz in sizes:
        s0 = p; nt = struct.unpack_from("<I", d, p)[0]; assert d[p + 8:p + 12] == b"TESL"
        slots = struct.unpack_from("<i", d, p + 12 + 44)[0]; q = p + 12 + 52; used = 0
        for _ in range(slots):
            n = struct.unpack_from("<I", d, q)[0]
            if n: q += 8 + n; used += 1
            else: q += 4
        q += 1; assert d[q:q + 4] == b"TESE", f"TESE expected at {q}"; q += 36
        assert q - s0 == sz, f"section size {q - s0} != {sz}"; out.append((nt, used, slots)); p = q
    assert p == len(d), "trailing bytes"
    return out
