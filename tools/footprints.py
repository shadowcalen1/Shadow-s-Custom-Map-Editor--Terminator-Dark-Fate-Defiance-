"""footprints.py - true building footprints from the logic boxes (user, 13 Nov: road cut-outs and pads used one
rectangle around the whole building, which covers the empty corner of an L-shaped building and the gaps of a comb).
A footprint is the union of the type's `passblocker` boxes, each with its own centre, size and turn, in model space.
Model space -> game: origin + R(theta) * (-X, -Y), theta = -2*atan2(q0, q3) (the model is turned 180 degrees, 📄2b; proved
on the user's hand-placed campus, 13 Nov).
polys(type, x, y, theta, margin) -> list of 4-corner polygons in game metres (x east, y north).
Types without passblockers fall back to the footprint_offsets rectangle, then to a 10 m square."""
import os, json, math
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(R, "tools", "data")                      # shipped data (editor2/make_data.py), 27 Nov
OFFS = json.load(open(os.path.join(DATA, "catalogue", "footprint_offsets.json")))   # cy already mirrored
_cache = {}
_BOX = json.load(open(os.path.join(DATA, "building_boxes.json")))   # passblocker boxes of each .lbox, placement space
def boxes(t):
    """[(cx, cy, sx, sy, ang)] in game-handed model space (y mirrored), ang in radians."""
    if t in _cache: return _cache[t]
    out = [tuple(b) for b in _BOX.get(t.lower(), [])]
    if not out:
        o = OFFS.get(t)
        out = [(o[0], o[1], o[2], o[3], 0.0)] if o else [(0.0, 0.0, 10.0, 10.0, 0.0)]
    _cache[t] = out; return out
def polys(t, x, y, theta, margin=0.0):
    c, s = math.cos(theta), math.sin(theta); res = []
    for cx, cy, sx, sy, a in boxes(t):
        ca, sa = math.cos(a), math.sin(a); hx, hy = sx / 2 + margin, sy / 2 + margin
        pts = []
        for u, v in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)):
            X, Y = cx + u * ca - v * sa, cy + u * sa + v * ca
            pts.append((x + X * c - Y * s, y + X * s + Y * c))
        res.append(pts)
    return res
def centre(t, x, y, theta):
    """area-weighted centre of the footprint boxes, game metres"""
    B = boxes(t); A = sum(b[2] * b[3] for b in B) or 1.0
    X = sum(b[0] * b[2] * b[3] for b in B) / A; Y = sum(b[1] * b[2] * b[3] for b in B) / A
    c, s = math.cos(theta), math.sin(theta); return x + X * c - Y * s, y + X * s + Y * c

def rect(t, x, y, theta, margin=0.0):
    """the model's bounding rectangle on the ground (catalogue/footprint_offsets.json = model_bounds), game metres:
    what the player sees, used for road and clash checks"""
    o = OFFS.get(t); o = o if isinstance(o, list) else [0.0, 0.0, 10.0, 10.0]
    c, s = math.cos(theta), math.sin(theta); hx, hy = o[2] / 2 + margin, o[3] / 2 + margin
    return [(x + (o[0] + u) * c - (o[1] + v) * s, y + (o[0] + u) * s + (o[1] + v) * c) for u, v in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
