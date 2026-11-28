"""mark.py - a quiet maker's mark in the terrain of maps exported by the map editor (user, 28 Nov 11:43).
Where: the heights outside the play area (the closed border nobody plays on or sculpts). How: a fixed pseudo-random pattern of
+2 / -2 height steps (2/65535 of the height range: a few millimetres) on up to 65,536 border cells, the same for every map.
It survives the official editor's re-saving (it keeps the height values) and edits inside the play area; it is found by
correlating the border's fine detail with the pattern (a z score; about 0 on any other map, far above 6 on a marked one).
A second pattern goes into the ground painting (TMSK): the strongest layer of up to 131,072 cells over the whole map, play area
included, nudged by +/-2 of 255 (user, 28 Nov 11:50: small maps have little or no border). A map whose border is too small
for the height mark also gets a +/-1 step on cells inside the play area (well under a centimetre).
Nothing about the user is stored. Use: python mark.py <map.land> [...]  (reads <map>.limits beside it)."""
import sys, os, struct, zlib, hashlib
import numpy as np
_SEED = int.from_bytes(hashlib.sha256(b"tdf-map-editor/terrain-mark/v1").digest()[:8], "little")
AMP, MAX_CELLS = 2, 65536
def _load(path):
    d = bytearray(open(path, "rb").read()); i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]
    A = np.frombuffer(zlib.decompress(bytes(d[i + 8:i + 8 + n])), "<u2").copy(); N = int(round(len(A) ** .5))
    return d, i, n, A.reshape(N, N)
def _cells(path, N):
    """the border cells (outside the play area, 3 cells clear of it and of the map edge) and the pattern on them"""
    size_m = struct.unpack_from("<I", open(path, "rb").read(), open(path, "rb").read().find(b"HEAD") + 4)[0]
    lp = os.path.splitext(path)[0] + ".limits"
    if os.path.exists(lp): px0, py0, px1, py1 = struct.unpack_from("<16f", open(lp, "rb").read())[1:5]
    else: px0 = py0 = size_m * 0.12; px1 = py1 = size_m * 0.88
    k = (N - 1) / size_m; yy, xx = np.mgrid[0:N, 0:N]                 # row 0 = south, x east
    inside = (xx >= px0 * k - 3) & (xx <= px1 * k + 3) & (yy >= py0 * k - 3) & (yy <= py1 * k + 3)
    m = ~inside & (xx > 2) & (yy > 2) & (xx < N - 3) & (yy < N - 3)
    idx = np.flatnonzero(m); rng = np.random.default_rng(_SEED); amp = np.full(len(idx), AMP, np.int32)
    if len(idx) > MAX_CELLS: idx = np.sort(rng.choice(idx, MAX_CELLS, replace=False)); amp = np.full(len(idx), AMP, np.int32)
    if len(idx) < 20000:                                              # little border: the play area too, at half the step
        inn = np.flatnonzero(inside & (xx > 2) & (yy > 2) & (xx < N - 3) & (yy < N - 3))
        inn = np.sort(np.random.default_rng(_SEED ^ 0x1234).choice(inn, min(MAX_CELLS, len(inn)), replace=False))
        idx = np.concatenate([idx, inn]); amp = np.concatenate([amp, np.ones(len(inn), np.int32)]); o = np.argsort(idx); idx, amp = idx[o], amp[o]
    sign = np.random.default_rng(_SEED ^ 0x5A5A).choice(np.array([-1, 1], np.int32), len(idx))
    return idx, sign * amp
def _detail(A):
    """each cell minus the mean of its 8 neighbours (the smooth ground taken out)"""
    F = A.astype(np.float64); s = np.zeros_like(F)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx or dy: s += np.roll(np.roll(F, dy, 0), dx, 1)
    return F - s / 8
def embed(path):
    d, i, n, A = _load(path); idx, sign = _cells(path, A.shape[0])
    if not len(idx): return "mark: no border outside the play area"
    if score(path) > 6: return "mark: already there"
    flat = A.reshape(-1).astype(np.int32); flat[idx] = np.clip(flat[idx] + sign, 0, 65535)
    z = zlib.compress(flat.astype("<u2").tobytes(), 6); d[i + 8:i + 8 + n] = z; struct.pack_into("<I", d, i + 4, len(z))
    tmp = path + ".tmp"; open(tmp, "wb").write(bytes(d)); os.replace(tmp, path)
    return f"mark: {len(idx)} border cells"
def score(path):
    d, i, n, A = _load(path); idx, sign = _cells(path, A.shape[0])
    if not len(idx): return 0.0
    r = _detail(A).reshape(-1)[idx] * np.sign(sign)
    return float(r.mean() / (r.std() / np.sqrt(len(r)) + 1e-9))
# ---------- the ground painting (TMSK: u32 size, u32 groups << 8 | layers, u8 0, then per group of 4 layers u32 len + zlib(size*size*4)) ----------
MAT_CELLS = 131072
def _tmsk(d):
    t = d.find(b"TMSK"); ms, gl = struct.unpack_from("<II", d, t + 4); ng = gl >> 8; p = t + 13; G = []
    for _ in range(ng):
        n = struct.unpack_from("<I", d, p)[0]; G.append((p, n, np.frombuffer(zlib.decompress(bytes(d[p + 4:p + 4 + n])), np.uint8).reshape(ms, ms, 4).copy())); p += 4 + n
    return ms, G
def _mat_cells(ms):
    idx = np.random.default_rng(_SEED ^ 0x7777).choice(ms * ms, min(MAT_CELLS, ms * ms // 4), replace=False)
    sign = np.random.default_rng(_SEED ^ 0x3C3C).choice(np.array([-2, 2], np.int32), len(idx)); return idx, sign
def _strongest(G, ms):
    W = np.concatenate([g[2] for g in G], axis=2).reshape(ms * ms, -1); return W, W.argmax(1)
def embed_material(path):
    d = bytearray(open(path, "rb").read())
    if d.find(b"TMSK") < 0: return "mark: no ground painting"
    if score_material(path) > 6: return "mark (ground): already there"
    ms, G = _tmsk(d); idx, sign = _mat_cells(ms); W, top = _strongest(G, ms)
    L = top[idx]; v = W[idx, L].astype(np.int32) + sign; W[idx, L] = np.clip(v, 0, 255).astype(np.uint8)
    out = bytearray(d[:G[0][0]]); W = W.reshape(ms, ms, -1)
    for gi in range(len(G)):
        z = zlib.compress(np.ascontiguousarray(W[:, :, gi * 4:gi * 4 + 4]).tobytes(), 6); out += struct.pack("<I", len(z)) + z
    out += d[G[-1][0] + 4 + G[-1][1]:]
    tmp = path + ".tmp"; open(tmp, "wb").write(bytes(out)); os.replace(tmp, path)
    return f"mark (ground): {len(idx)} cells"
def score_material(path):
    d = open(path, "rb").read()
    if d.find(b"TMSK") < 0: return 0.0
    ms, G = _tmsk(d); idx, sign = _mat_cells(ms); W, top = _strongest(G, ms); L = top[idx]
    S2 = W.reshape(ms, ms, -1)
    yy, xx = idx // ms, idx % ms
    nb = np.zeros(len(idx)); c = 0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx or dy: nb += S2[np.clip(yy + dy, 0, ms - 1), np.clip(xx + dx, 0, ms - 1), L].astype(np.float64); c += 1
    r = (S2[yy, xx, L].astype(np.float64) - nb / c) * np.sign(sign)
    return float(r.mean() / (r.std() / np.sqrt(len(r)) + 1e-9))
def embed_all(path): return embed(path) + "; " + embed_material(path)
if __name__ == "__main__":
    for p in sys.argv[1:]:
        s, m = score(p), score_material(p)
        print(f"{p}: heights z = {s:.1f}, ground z = {m:.1f}  ->  {'made with the TDF map editor' if max(s, m) > 6 else 'no mark'}")
