"""modl.py - reader for Defiance .model files (MODL v6/v7), format in 📄2g (copied from Tools/models for the map editor's unit silhouettes, units.py).

  python modl.py dump <file.model>           # structure summary (nodes, meshes, materials)
  python modl.py nodes <file.model>          # node table with parents and translations
  python modl.py check <file.model> [...]    # parse and verify the whole file is consumed

Library:  m = modl.parse(bytes)  ->  Model(version, nodes, meshes, materials, tail)
All numbers little-endian. Matrices are 4x4 row-major with the translation in row 3.
"""
import struct, sys

class ModelError(Exception):
    pass

class Node:
    __slots__ = ("name", "parent", "matrix", "is_bone", "layer")
    def __repr__(self):
        return f"Node({self.name!r}, parent={self.parent}, bone={self.is_bone})"
    @property
    def translation(self):
        return self.matrix[12:15]

class Mesh:
    __slots__ = ("node", "kind", "version", "material", "indices", "positions", "normals",
                 "tangents", "uvs", "uvs2", "weights", "bone_idx", "bones")
    @property
    def n_verts(self):
        return len(self.positions) // 3
    @property
    def skinned(self):
        return len(self.weights) > 0

class Model:
    def __init__(self):
        self.version = 0
        self.nodes = []
        self.meshes = []
        self.materials = []
        self.extra_tags = []      # (tag, offset) for chunks the reader doesn't know
        self.pcns = b""           # raw PCNS payload (not decoded; animation only)

class _R:
    def __init__(self, d):
        self.d, self.p = d, 0
    def left(self): return len(self.d) - self.p
    def u32(self):
        v = struct.unpack_from("<I", self.d, self.p)[0]; self.p += 4; return v
    def i32(self):
        v = struct.unpack_from("<i", self.d, self.p)[0]; self.p += 4; return v
    def tag(self):
        t = self.d[self.p:self.p + 4]; self.p += 4; return t
    def cstr(self):
        e = self.d.index(b"\0", self.p)
        s = self.d[self.p:e].decode("latin1"); self.p = e + 1; return s
    def floats(self, n):
        v = struct.unpack_from("<%df" % n, self.d, self.p); self.p += 4 * n; return v
    def u32s(self, n):
        v = struct.unpack_from("<%dI" % n, self.d, self.p); self.p += 4 * n; return v
    def byte(self):
        v = self.d[self.p]; self.p += 1; return v

def _array(r, comps, nv=None):
    n = r.u32()
    if nv is not None and n != nv:
        raise ModelError(f"array count {n} != vertex count {nv} at {r.p - 4:#x}")
    return n, (r.floats(n * comps) if n else ())

def _read_mesh(r):
    m = Mesh()
    m.node = r.u32()
    m.kind = r.u32()                      # 0..12 and 0xFFFFFFFF seen; meaning unknown (not "skinned": use .skinned)
    if r.tag() != b"MESH":
        raise ModelError(f"expected MESH at {r.p - 4:#x}")
    m.version = r.u32()
    if m.version not in (1, 2, 3, 4):                   # 22 Nov: MESH 1-3 (older MODL) read like 4
        raise ModelError(f"MESH version {m.version} (2-4 seen)")
    m.material = r.cstr()
    ni = r.u32()
    m.indices = r.u32s(ni)
    nv, m.positions = _array(r, 3)
    _, m.normals = _array(r, 3, nv)
    _, m.tangents = _array(r, 4, nv)      # xyz + handedness (+-1)
    _, m.uvs = _array(r, 2, nv)
    if ni and max(m.indices) >= nv:
        raise ModelError(f"index {max(m.indices)} >= vertex count {nv}")
    _, m.uvs2 = _array(r, 2)               # second UV set (lightmap/AO), often empty
    if m.version == 1:                      # 22 Nov: MESH 1 (MODL 1) ends here: no skin weights, bone indices or bones
        m.weights, m.bone_idx, m.bones = (), (), []; return m
    nw, m.weights = _array(r, 4)           # 4 skin weights per vertex
    nb, m.bone_idx = _array(r, 4)          # 4 bone indices (as floats) per vertex
    if nw and nw != nv or nb and nb != nv or m.uvs2 and len(m.uvs2) != 2 * nv:
        raise ModelError("skin arrays do not match vertex count")
    nbones = r.u32()
    m.bones = []
    for _ in range(nbones):
        name = r.cstr(); mat = r.floats(16)
        m.bones.append((name, mat))
    return m

def parse(d):
    r = _R(d)
    if r.tag() != b"MODL":
        raise ModelError("not a MODL file")
    mod = Model()
    mod.version = r.u32()
    if mod.version not in (1, 2, 4, 5, 6, 7):          # 22 Nov: 1/2/4/5 share v6's chunk layout (checked on 478 catalogue models)
        raise ModelError(f"MODL version {mod.version}")
    while r.left() >= 4:
        off = r.p
        t = r.tag()
        if t == b"NODS":
            for _ in range(r.u32()):
                n = Node()
                n.name = r.cstr(); n.parent = r.i32(); n.matrix = r.floats(16)
                n.is_bone = r.byte() if mod.version >= 2 else 0; n.layer = r.cstr() if mod.version >= 4 else ""   # 22 Nov: MODL 1 has neither, 2 no layer
                mod.nodes.append(n)
        elif t == b"MSHS":
            for _ in range(r.u32()):
                mod.meshes.append(_read_mesh(r))
        elif t == b"MTRL":
            for _ in range(r.u32()):
                mod.materials.append(r.cstr().replace("\\", "/"))   # files mix "/" and "\\"
        elif t == b"CLDR":                     # collision shapes; empty (count 0) in every file seen
            r.u32()
            if r.u32():
                mod.extra_tags.append((t, off)); break
        elif t == b"PCNS":                     # position constraints (wheel bones follow wheel nodes); always last
            mod.pcns = r.d[r.p:]; r.p = len(r.d)
        else:
            mod.extra_tags.append((t, off))
            break
    mod.tail = d[r.p:]
    return mod

def _main(a):
    if len(a) < 3:
        print(__doc__); return 1
    cmd = a[1]
    if cmd == "check":
        bad = 0
        for f in a[2:]:
            try:
                m = parse(open(f, "rb").read())
                if m.extra_tags or m.tail:
                    print("PARTIAL", f, m.extra_tags[:3], len(m.tail)); bad += 1
            except Exception as e:
                print("FAIL", f, type(e).__name__, e); bad += 1
        print("checked", len(a) - 2, "files,", bad, "problems"); return 1 if bad else 0
    m = parse(open(a[2], "rb").read())
    if cmd == "nodes":
        for i, n in enumerate(m.nodes):
            print(i, n.name, n.parent, "bone" if n.is_bone else "", [round(x, 3) for x in n.translation])
        return 0
    print(f"version {m.version}, {len(m.nodes)} nodes, {len(m.meshes)} meshes, materials {m.materials}")
    for i, me in enumerate(m.meshes):
        xs = me.positions[0::3]; ys = me.positions[1::3]; zs = me.positions[2::3]
        print(f"mesh {i}: node {me.node} {m.nodes[me.node].name!r} mat {me.material!r} verts {me.n_verts} tris {len(me.indices)//3}"
              f"{' skinned' if me.skinned else ''} kind {me.kind} bbox x[{min(xs):.2f},{max(xs):.2f}] y[{min(ys):.2f},{max(ys):.2f}] z[{min(zs):.2f},{max(zs):.2f}]")
    print("extra tags", m.extra_tags, "tail bytes", len(m.tail))
    return 0

if __name__ == "__main__":
    sys.exit(_main(sys.argv))
