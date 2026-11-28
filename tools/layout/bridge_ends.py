"""bridge_ends.py - shared by grade.py and export.py (user, 20 Nov: the earth cliff where a deck leaves its pad looked like a hole).
Each deck end gets either an embankment (grade.py: ground ramps down at 1:2 under the deck from the pad edge, side slopes 1:2) or,
where a road runs under the deck within that zone (an underpass), a concrete abutment wall (export.py: bridge_8lvl_detail_17 blocks)
standing at the pad edge with the cliff behind it. Decided from the layout alone, so both tools agree."""
import math
import numpy as np
SC = None   # set by the caller (grade.py) or passed as sc=
from shapely.geometry import LineString
from shapely.ops import unary_union
PAD_MAX, RAMP_TO, SIDE = 14.0, 34.0, 6.0
def wall_ends(sc):
    roads = [LineString(p["pts"]).buffer(p.get("width_m", 6) / 2) for p in sc["spines"] if p["kind"] == "road" and len(p["pts"]) >= 2]
    R = unary_union(roads) if roads else None; out = {}
    for p in sc["spines"]:
        if p["kind"] != "bridge" or len(p["pts"]) < 2: continue
        (ax, ay), (bx, by) = p["pts"][0], p["pts"][-1]; L = math.hypot(bx - ax, by - ay); ux, uy = (bx - ax) / L, (by - ay) / L
        hw = p.get("width_m", 12) / 2 + 4 + SIDE; w = []
        for e in (0, 1):
            if L < 2 * RAMP_TO: w.append(True); continue                 # short decks (overpasses): walls at both ends
            t0, t1 = (PAD_MAX, RAMP_TO) if e == 0 else (L - RAMP_TO, L - PAD_MAX)
            seg = LineString([(ax + ux * t0, ay + uy * t0), (ax + ux * t1, ay + uy * t1)]).buffer(hw, cap_style=2)
            w.append(bool(R is not None and seg.intersects(R)))
        out[p["id"]] = w
    return out

# --- shared with grade.py and to_islandgen.py (21 Nov) ---
def approach_(P, ep, u):                              # a road that ends at a deck end and runs on along its axis (user, 20 Nov),
    for q, q2 in ((P[0], P[min(len(P) - 1, 5)]), (P[-1], P[max(0, len(P) - 6)])):   # or ends on the deck's side near that end (user, 21 Nov: Veterans' south link merges into the bridge)
        tq = (q[0] - ep[0]) * u[0] + (q[1] - ep[1]) * u[1]; vq = -(q[0] - ep[0]) * u[1] + (q[1] - ep[1]) * u[0]
        if abs(vq) <= 16 and abs(tq) <= 30 and math.dist(q, ep) < 34: return True
        if math.dist(q, ep) < 25:
            dx, dy = q2[0] - q[0], q2[1] - q[1]; n_ = math.hypot(dx, dy)
            if n_ < 1e-6 or abs(dx * u[0] + dy * u[1]) / n_ > math.cos(math.radians(35)): return True
    return False
def crosses_(Q, ax_, ay_, ux_, uy_, Lb_, hwd):                  # 22 Nov: a road that runs across under the span (t 6 .. L-6), across the deck's
    from shapely.geometry import LineString as _LS                  # axis by at least its half width, counts as passing under even when one
    band = _LS([(ax_ + ux_ * 6, ay_ + uy_ * 6), (ax_ + ux_ * (Lb_ - 6), ay_ + uy_ * (Lb_ - 6))]).buffer(hwd, cap_style=2)   # of its ends lies
    x_ = _LS([tuple(q) for q in Q]).intersection(band)            # near a deck end (High Street: Riverside's link road, user's circles)
    for g_ in getattr(x_, "geoms", [x_]):
        if g_.is_empty or g_.geom_type != "LineString" or g_.length < 3: continue
        C_ = np.array(g_.coords); vq = -(C_[:, 0] - ax_) * uy_ + (C_[:, 1] - ay_) * ux_; d_ = C_[-1] - C_[0]
        if vq.max() - vq.min() >= hwd and abs(d_[0] * ux_ + d_[1] * uy_) / max(1e-6, math.hypot(*d_)) < math.cos(math.radians(35)): return True
    return False
def under_roads_(p, ax_, ay_, ux_, uy_, Lb_, sc=None):           # (t0, t1) along the deck of each road band passing under it (not approaches)
    out = []; hwd = p.get("width_m", 12) / 2 + 1
    for r in (sc or SC)["spines"]:
        if r["kind"] != "road" or len(r["pts"]) < 2: continue
        Q = np.array(r["pts"], float); tq = (Q[:, 0] - ax_) * ux_ + (Q[:, 1] - ay_) * uy_; vq = -(Q[:, 0] - ax_) * uy_ + (Q[:, 1] - ay_) * ux_
        if not ((vq.min() < -hwd and vq.max() > hwd) or (np.abs(vq) <= hwd).any()): continue
        Ls = LineString(r["pts"]); band = LineString([(ax_ + ux_ * 6, ay_ + uy_ * 6), (ax_ + ux_ * (Lb_ - 6), ay_ + uy_ * (Lb_ - 6))]).buffer(hwd, cap_style=2)
        x_ = Ls.intersection(band)
        if x_.is_empty: continue
        ends_ = [(ax_, ay_), (ax_ + ux_ * Lb_, ay_ + uy_ * Lb_)]
        if not crosses_(Q, ax_, ay_, ux_, uy_, Lb_, hwd) and any(approach_(Q, e_, (ux_, uy_)) for e_ in ends_): continue
        C_ = np.array([c_ for g_ in getattr(x_, "geoms", [x_]) for c_ in g_.coords]); tc = (C_[:, 0] - ax_) * ux_ + (C_[:, 1] - ay_) * uy_
        hw_r = r.get("width_m", 6) / 2; out.append((float(tc.min()) - hw_r, float(tc.max()) + hw_r, None))
    return out
