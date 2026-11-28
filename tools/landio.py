"""landio.py - read/write Defiance .land files (📄2b). Chunks: LAND u8 ver | HEAD u32 size_m f32 height_m |
HGHT u32 len zlib(u16 NxN, row 0 = south) | TMSK ... | LAYR ... | VIAL size*size bytes | others kept raw."""
import struct, zlib, numpy as np
TAGS = [b"HEAD", b"HGHT", b"TMSK", b"LAYR", b"VIAL"]

def chunks(d):
    """Return list of (tag, offset) for every known 4-char tag found in order (scan by tag search)."""
    out = []; p = 5
    while p < len(d):
        tag = bytes(d[p:p+4]); out.append((tag, p))
        if tag == b"HEAD": p += 12
        elif tag == b"HGHT": p += 8 + struct.unpack_from("<I", d, p+4)[0]
        elif tag == b"TMSK":
            size, unk = struct.unpack_from("<II", d, p+4); q = p + 13; nl = None
            # groups follow until next known tag
            while bytes(d[q:q+4]) not in (b"LAYR", b"VIAL") and q < len(d):
                q += 4 + struct.unpack_from("<I", d, q)[0]
            p = q
        elif tag == b"LAYR":
            n = struct.unpack_from("<I", d, p+5)[0]; q = p + 9
            for _ in range(n): q = d.index(b"\0", q) + 1 + 13
            p = q
        elif tag == b"VIAL":
            size = None; p = len(d)   # VIAL runs to end unless something follows; resolved by caller
        else:
            raise ValueError(f"unknown tag {tag!r} at {p}")
    return out

def read_height(d):
    h = d.find(b"HEAD"); size_m, hm = struct.unpack_from("<If", d, h+4)
    i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i+4)[0]
    a = np.frombuffer(zlib.decompress(bytes(d[i+8:i+8+n])), "<u2"); N = int(round(len(a)**.5))
    return size_m, hm, a.reshape(N, N).astype(np.float32) / 65535 * hm
