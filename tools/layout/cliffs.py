"""cliffs.py <layout.json> <graded build dir> <name> - cliffs and retaining walls drawn in the editor (Build › Cliffs & walls;
layout["cliffs"], 📄5.2f).

Stock maps make a level change as a vertical terrain step faced with wall or rock models (📄2b: Oklahoma's 8 m embankment is a
one-cell step faced by bridge_wall_8lvl; mission 2's cliffs are near-vertical ground clad with cliff pieces). For each line:
  - the ground on its high side is raised to (the ground just off the low side) + height at the line, easing back to the
    natural ground over max(20 m, 3 x height); ground already higher stays. The low side is not touched, so the step is
    vertical at the line;
  - the step's face is closed to every unit (VIAL 14, as stock cliffs) where it is over 1.5 m;
  - cladding pieces are chosen along the line: walls (bld_niagara_2_wall_1 up to 3 m, bridge_wall_8lvl_1/_2 up to 9 m) or
    rock (cliff_3/4/5_1stlvl, cliff_niagara_35_big by height), their base sunk so the top sits just above the high ground.
Writes <name>.land (heights and VIAL, in place) and <name>.cliffs.json (pieces with absolute heights, for export.py).
Which face of a rock piece faces out is not known yet: a line's "flip" turns its pieces round (to check in the game).
"""
import sys, os, json, math, struct, zlib
import numpy as np
from scipy import ndimage
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import landio, scene
CLOSE_V = 14
OFFS = json.load(open(os.path.join(os.path.dirname(HERE), "data", "catalogue", "footprint_offsets.json")))
# type: (length along the line m, depth m, model top above the record's z m, model bottom m, long axis along x?)
WALLS = [(3.0, "bld_niagara_2_wall_1", 6.0, 0.58, 3.62, -0.65, False), (9.0, "bridge_wall_8lvl_1|bridge_wall_8lvl_2", 19.04, 2.9, 9.35, -1.07, True)]
ROCKS = [(7.0, "cliff_3_1stlvl", 14.1, 10.4, 7.79, -0.28, True), (13.5, "cliff_4_1stlvl", 24.78, 15.24, 14.55, -0.26, True),
         (18.0, "cliff_5_1stlvl", 25.0, 15.0, 19.0, -0.3, True), (999, "cliff_niagara_35_big", 70.7, 16.7, 24.0, 0.0, True)]

def say(*a): print(*a, flush=True)

def main(lp, build, name):
    L = scene.load(lp); C = [c for c in (L.get("cliffs") or []) if len(c.get("pts", [])) >= 2 and float(c.get("height_m") or 0) > 0]
    jp = os.path.join(build, name + ".cliffs.json")
    if not C:
        if os.path.exists(jp): os.remove(jp)
        say("cliffs: none"); return
    landp = os.path.join(build, name + ".land"); d = bytearray(open(landp, "rb").read())
    size, hm, H = landio.read_height(bytes(d)); H = H.astype(np.float64); N = H.shape[0]; S = int(size)
    vi = d.find(b"VIAL") + 4; V = np.frombuffer(bytes(d[vi:vi + S * S]), np.uint8).reshape(S, S).copy()
    def zat(x, y): return float(ndimage.map_coordinates(H, [[y], [x]], order=1, mode="nearest")[0])
    pieces = []; rng = np.random.RandomState(5)
    for c in C:
        h = float(c["height_m"]); left = c.get("side", "left") == "left"
        P = np.array(scene.sample(c["pts"], c.get("smooth", False), step=1.0, hd=c.get("hd")), float)
        seg_a, seg_b = P[:-1], P[1:]; dv = seg_b - seg_a; ln = np.hypot(dv[:, 0], dv[:, 1]); ok = ln > 1e-6; seg_a, dv, ln = seg_a[ok], dv[ok], ln[ok]
        nrm = np.stack([-dv[:, 1], dv[:, 0]], 1) / ln[:, None] * (1 if left else -1)          # towards the high side
        cum = np.concatenate([[0], np.cumsum(ln)])
        # the low ground: 2 m off the low side, smoothed along the line
        mid = seg_a + dv / 2; low = np.array([zat(*(m - n * 2.0)) for m, n in zip(mid, nrm)])
        low = ndimage.uniform_filter1d(low, size=max(1, min(len(low), 9)), mode="nearest")
        B = max(20.0, 3 * h); x0, y0 = np.floor(P.min(0) - B - 2).astype(int); x1, y1 = np.ceil(P.max(0) + B + 2).astype(int)
        x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(N - 1, x1), min(N - 1, y1)
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1].astype(float)
        best = np.full(xx.shape, np.inf); side = np.zeros(xx.shape); ref = np.zeros(xx.shape)
        for i in range(len(seg_a)):                                           # nearest segment per cell: distance, side, low ground
            t = np.clip(((xx - seg_a[i, 0]) * dv[i, 0] + (yy - seg_a[i, 1]) * dv[i, 1]) / ln[i] ** 2, 0, 1)
            px, py = seg_a[i, 0] + t * dv[i, 0], seg_a[i, 1] + t * dv[i, 1]; dd = np.hypot(xx - px, yy - py)
            m = dd < best; best[m] = dd[m]; side[m] = ((xx - px) * nrm[i, 0] + (yy - py) * nrm[i, 1])[m]; ref[m] = low[i]
        sub = H[y0:y1 + 1, x0:x1 + 1]; high = (side >= 0) & (best < B)
        e = np.clip(best / B, 0, 1); e = e * e * (3 - 2 * e); target = (ref + h) * (1 - e) + sub * e
        raised = high & (target > sub); sub[raised] = target[raised]
        face = (best <= 1.5) & (np.abs(sub - ref) > 1.5) & (ref + h - ref > 1.5)
        vy, vx = np.nonzero(face); vy += y0; vx += x0; okv = (vy < S) & (vx < S); V[vy[okv], vx[okv]] = CLOSE_V
        # cladding
        style = c.get("style", "rock"); kit = WALLS if style == "wall" else ROCKS if style == "rock" else []
        npc = 0
        if kit:
            if style == "wall" and h > WALLS[-1][0]: say(f"cliff {c['id']}: {h:g} m is higher than the tallest wall piece (9 m): rock is used"); kit = ROCKS
            _, typ, plen, pdep, ptop, pbot, along_x = next(k for k in kit if h <= k[0])
            total = cum[-1]; n_ = max(1, int(math.ceil(total / (plen * 0.92)))); stepd = total / n_
            for k_ in range(n_):
                s_ = (k_ + 0.5) * stepd; i = min(int(np.searchsorted(cum, s_)) - 1, len(seg_a) - 1); i = max(i, 0)
                f = (s_ - cum[i]) / ln[i]; px, py = seg_a[i] + dv[i] * f; n = nrm[i]
                off = -(pdep / 2 - (0.3 if style == "wall" else 1.5))            # into the low side: the face sits on the line
                cx, cy = px + n[0] * off, py + n[1] * off
                ang = math.degrees(math.atan2(dv[i, 1], dv[i, 0])) + (0 if along_x else 90) + (180 if c.get("flip") else 0)
                if style == "wall": ang += 0 if left else 180
                z = low[i] + h + (0.6 if style == "wall" else 0.5) - ptop
                z = min(z, low[i] - pbot)                                         # never float above the low ground
                t_ = typ.split("|")[k_ % len(typ.split("|"))]
                o = OFFS.get(t_); o = o if isinstance(o, list) else [0, 0, 1, 1]; th = math.radians(ang)   # record origin from the footprint centre
                ox, oy = cx - (o[0] * math.cos(th) - o[1] * math.sin(th)), cy - (o[0] * math.sin(th) + o[1] * math.cos(th))
                pieces.append(dict(type=t_, x=round(float(ox), 2), y=round(float(oy), 2), z=round(float(z), 2), yaw_deg=round(ang % 360, 2), cliff=c["id"])); npc += 1
        say(f"cliff {c['id']}: {cum[-1]:.0f} m, {h:g} m high ({'left' if left else 'right'} side up), {int(raised.sum())} m2 raised, {style}: {npc} pieces")
    if H.max() > hm:                                                          # the terrain's height range grows if a step tops it
        hm2 = float(math.ceil(H.max() + 1)); i_ = d.find(b"HEAD"); d[i_ + 8:i_ + 12] = struct.pack("<f", hm2); say(f"height range raised {hm:.1f} -> {hm2:.1f} m"); hm = hm2
    u = np.clip(np.round(np.clip(H, 0, hm) / hm * 65535), 0, 65535).astype("<u2"); z = zlib.compress(u.tobytes(), 6)
    d[vi:vi + S * S] = V.tobytes()
    i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]
    out = bytes(d[:i]) + b"HGHT" + struct.pack("<I", len(z)) + z + bytes(d[i + 8 + n:])
    tmp = landp + ".tmp"; open(tmp, "wb").write(out); os.replace(tmp, landp)
    json.dump(dict(pieces=pieces), open(jp, "w"), indent=0); say("wrote", landp, "and", os.path.basename(jp), f"({len(pieces)} pieces)")

if __name__ == "__main__":
    if len(sys.argv) < 4: sys.exit(__doc__)
    main(*sys.argv[1:4])
