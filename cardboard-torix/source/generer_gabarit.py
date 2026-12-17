#!/usr/bin/env python3
"""Cardboard Torix — gabarit v0.1.
Génère les SVG (unités = mm) de chaque page A4, puis les PDF à taille réelle.
Usage : python3 generer_gabarit.py   (depuis n'importe où)
"""
import base64, math, os, random, re
from shapely.geometry import Polygon, LineString, box, Point, MultiPolygon, GeometryCollection
from shapely.ops import unary_union
from shapely import affinity

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
NUIT, FLAMME, BLANC = "#0A0F1C", "#6DB5FA", "#ECF2FC"
COLLE_FOND = "#E4EAF3"
FONT = "Inter, DejaVu Sans, sans-serif"

# ---------------------------------------------------------------- cotes (mm)
BOX_W, BOX_H, BOX_D = 151.0, 75.0, 41.0      # boîte optique (extérieur)
FL_T, FL_B, FL_S = 6.0, 4.0, 6.0             # rebords d'appui de l'écran
TAB = 10.0                                  # languettes de colle
LENS_SEP, LENS_Y, HOLE_D = 60.0, 35.0, 23.0  # écart, hauteur / fond, trou
SL_W, SL_H = 152.0, 76.0                    # fourreau (pli à pli)
HOOD, POCKET = 28.0, 11.0                   # visière, logement téléphone
SL_D = HOOD + BOX_D + POCKET                # 80
LID_H, LID_TAB = 77.0, 20.0
SL_TAB = 12.0
INSET = 1.5                                 # marge décor autour des plis

def f(v): return f"{v:.2f}".rstrip("0").rstrip(".")

# ---------------------------------------------------------------- utilitaires géométrie
def rrect(x0, y0, x1, y1, r):
    return box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, quad_segs=8) if r > 0 else box(x0, y0, x1, y1)

def tab_poly(a, b, depth, chamfer, outward):
    """Languette trapézoïdale le long du segment a->b, décalée vers 'outward' (vecteur unitaire)."""
    ax, ay = a; bx, by = b
    ux, uy = (bx - ax), (by - ay); L = math.hypot(ux, uy); ux, uy = ux / L, uy / L
    ox, oy = outward
    p3 = (bx + ox * depth - ux * chamfer, by + oy * depth - uy * chamfer)
    p4 = (ax + ox * depth + ux * chamfer, ay + oy * depth + uy * chamfer)
    return Polygon([a, b, p3, p4])

def ring(cx, cy, r): return Point(cx, cy).buffer(r, quad_segs=24)

def geom_d(g):
    """Chemin SVG (evenodd) d'une géométrie shapely surfacique."""
    out = []
    polys = [g] if isinstance(g, Polygon) else [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)]
    for p in polys:
        if p.is_empty: continue
        for ring_ in [p.exterior] + list(p.interiors):
            c = list(ring_.coords)
            out.append("M" + " L".join(f"{f(x)} {f(y)}" for x, y in c[:-1]) + "Z")
    return "".join(out)

def line_d(g):
    out = []
    lines = [g] if isinstance(g, LineString) else [l for l in getattr(g, "geoms", []) if isinstance(l, LineString)]
    for l in lines:
        c = list(l.coords)
        if len(c) < 2: continue
        out.append("M" + " L".join(f"{f(x)} {f(y)}" for x, y in c))
    return "".join(out)

# ---------------------------------------------------------------- styles
def st_cut():   return f'fill="none" stroke="{NUIT}" stroke-width="0.3" stroke-linejoin="round"'
def st_mont():  return f'fill="none" stroke="{NUIT}" stroke-width="0.3" stroke-dasharray="4 1.4 0.6 1.4"'
def st_vall():  return f'fill="none" stroke="#2F7FD8" stroke-width="0.4" stroke-dasharray="1.8 1.4"'

class Piece:
    """Une pièce : polygone de découpe, plis, languettes, décor, textes (coordonnées locales mm)."""
    def __init__(self, nom, code):
        self.nom, self.code = nom, code
        self.parts, self.holes = [], []
        self.folds = []            # (LineString, 'M'|'V')
        self.tabs = []             # (Polygon, angle_texte)
        self.decor_zones = []      # Polygones autorisés pour le décor
        self.decor_excl = []
        self.img_excl = []         # cartouche du mot : sans vagues, mais fond nuit conservé
        self.extra = []            # éléments SVG bruts (après découpe)
        self.labels = []           # (x, y, texte, taille, angle, couleur, ancre)
        self.marks = []            # repères triangulaires (x, y, dir)
        self.images = []           # (x, y, w, h, nom_png)
        self.zones_dashed = []     # rectangles pointillés (velcro…)
    def outline(self):
        g = unary_union(self.parts + [t for t, _ in self.tabs])
        for h in self.holes: g = g.difference(h)
        return g
    def bounds(self): return self.outline().bounds

# ---------------------------------------------------------------- pièces
def piece_boite():
    p = Piece("Boîte optique — plaque des lentilles + dessus + dessous", "B1")
    W = BOX_W
    y_tw, y_pl, y_bw, y_bf = FL_T, FL_T + BOX_D, FL_T + BOX_D + BOX_H, FL_T + 2 * BOX_D + BOX_H
    p.parts += [box(0, y_tw, W, y_bf)]
    p.parts += [Polygon([(0, y_tw), (W, y_tw), (W - FL_T, 0), (FL_T, 0)])]
    p.parts += [Polygon([(0, y_bf), (W, y_bf), (W - FL_B, y_bf + FL_B), (FL_B, y_bf + FL_B)])]
    cx = W / 2; ly = y_bw - LENS_Y
    for dx in (-LENS_SEP / 2, LENS_SEP / 2):
        p.holes.append(ring(cx + dx, ly, HOLE_D / 2))
    # encoche du nez : arche sur la plaque + entaille dans le mur du dessous
    nose = unary_union([box(cx - 12, y_bw - 2, cx + 12, y_bw + 6), Point(cx, y_bw - 2).buffer(12, quad_segs=16).intersection(box(0, 0, W, y_bw)),
                        rrect(cx - 12, y_bw, cx + 12, y_bw + 12, 4)])
    p.holes.append(nose)
    for y, k in [(y_tw, "M"), (y_pl, "M"), (y_bw, "M"), (y_bf, "M")]:
        p.folds.append((LineString([(0, y), (W, y)]), k))
    p.labels += [(cx, y_tw + 20, "B1 · mur du DESSUS", 3.2, 0, NUIT, "middle"),
                 (cx, y_tw + 27, "plier vers l'arrière, face imprimée dehors", 2.4, 0, "#55607A", "middle"),
                 (cx, y_pl + 9, "PLAQUE DES LENTILLES — face œil (imprimée)", 3.0, 0, NUIT, "middle"),
                 (cx - 30, ly + 17, "Ø 23", 2.4, 0, "#55607A", "middle"), (cx + 30, ly + 17, "Ø 23", 2.4, 0, "#55607A", "middle"),
                 (cx, ly + 2, "↔ 60 mm entre axes", 2.4, 0, "#55607A", "middle"),
                 (cx, y_bw + 22, "B1 · mur du DESSOUS", 3.2, 0, NUIT, "middle"),
                 (cx, y_bw + 29, "axe des lentilles à 35 mm du fond", 2.4, 0, "#55607A", "middle"),
                 (cx, 4.2, "rebord d'appui écran", 2.0, 0, "#55607A", "middle")]
    # croix de centrage des lentilles
    for dx in (-LENS_SEP / 2, LENS_SEP / 2):
        x = cx + dx
        p.extra.append(f'<path d="M{f(x-3)} {f(ly)}H{f(x+3)}M{f(x)} {f(ly-3)}V{f(ly+3)}" stroke="#9AA6BC" stroke-width="0.2" fill="none"/>')
    return p

def piece_cote(code):
    p = Piece(f"Côté de la boîte optique ({'gauche' if code=='B2' else 'droit'})", code)
    # x = profondeur (0 = avant, contre la plaque) ; y = hauteur
    x0, x1 = TAB, TAB + BOX_D
    y0, y1 = TAB, TAB + BOX_H
    p.parts.append(box(x0, y0, x1, y1))
    p.parts.append(Polygon([(x1, y0), (x1, y1), (x1 + FL_S, y1 - FL_S), (x1 + FL_S, y0 + FL_S)]))
    p.tabs.append((tab_poly((x0, y0), (x0, y1), TAB, 3, (-1, 0)), 90))     # vers la plaque
    p.tabs.append((tab_poly((x0, y0), (x1, y0), TAB, 3, (0, -1)), 0))      # vers le dessus
    p.tabs.append((tab_poly((x0, y1), (x1, y1), TAB, 3, (0, 1)), 0))       # vers le dessous
    for ln in [((x0, y0), (x0, y1)), ((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x1, y0), (x1, y1))]:
        p.folds.append((LineString(ln), "M"))
    cxm = (x0 + x1) / 2
    p.labels += [(cxm, y0 + 30, code, 4.0, 0, NUIT, "middle"), (cxm, y0 + 36, "côté boîte", 2.4, 0, "#55607A", "middle"),
                 (cxm, y0 + 42, "avant ←", 2.2, 0, "#55607A", "middle")]
    return p

def piece_fourreau(code):
    top = code == "F1"
    p = Piece("Fourreau A — dessus + côté + couvercle" if top else "Fourreau B — dessous + côté", code)
    X1, X2 = SL_W, SL_W + SL_H
    main_face = box(0, 0, X1, SL_D); side = box(X1, 0, X2, SL_D)
    p.parts += [main_face, side]
    p.tabs.append((tab_poly((X2, 0), (X2, SL_D), SL_TAB, 4, (1, 0)), 90))
    # côté : encoche micro / haut-parleur à l'arrière + fente de sangle
    p.holes.append(rrect(X1 + 18, SL_D - POCKET, X1 + 58, SL_D + 5, 3))
    p.holes.append(rrect(X1 + 23, 12, X1 + 53, 16, 2))
    p.folds += [(LineString([(X1, 0), (X1, SL_D - POCKET)]), "M"), (LineString([(X2, 0), (X2, SL_D)]), "M")]
    # le pli X1 se prolonge sous l'encoche ? non : l'encoche commence à 18 mm, le pli reste entier
    p.folds[-2] = (LineString([(X1, 0), (X1, SL_D)]), "M")
    zones = [box(INSET, INSET, X1 - INSET, SL_D - INSET), box(X1 + INSET, INSET, X2 - INSET, SL_D - INSET)]
    if top:
        lid = box(0, SL_D, X1, SL_D + LID_H)
        p.parts.append(lid)
        lt = rrect(11, SL_D + LID_H - 6, X1 - 11, SL_D + LID_H + LID_TAB, 6).difference(box(0, 0, X1, SL_D + LID_H))
        p.parts.append(lt)
        p.folds += [(LineString([(0, SL_D), (X1, SL_D)]), "M"), (LineString([(11, SL_D + LID_H), (X1 - 11, SL_D + LID_H)]), "M")]
        zones.append(box(INSET, SL_D + INSET, X1 - INSET, SL_D + LID_H - INSET))
        # mot TORIX sur le couvercle (PNG rendu localement)
        w = 74; h = w * 282 / 1205
        ix, iy = X1 / 2 - w / 2, SL_D + LID_H / 2 - h / 2
        p.images.append((ix, iy, w, h))
        p.img_excl.append(rrect(ix - 6, iy - 5, ix + w + 6, iy + h + 5, 5))
        p.decor_excl.append(rrect(X1 / 2 - 50, SL_D + LID_H - 8, X1 / 2 + 50, SL_D + LID_H - 2, 3))
        p.labels += [(X1 / 2, SL_D + LID_H + 11, "patte du couvercle · velcro au dos", 2.3, 0, NUIT, "middle"),
                     (X1 / 2, SL_D + LID_H - 4, "COUVERCLE (rabattu sur le dos du téléphone)", 2.2, 0, NUIT, "middle")]
        p.labels += [(X1 / 2, SL_D / 2, "", 0, 0, NUIT, "middle")]
    else:
        nose = rrect(SL_W / 2 - 20, -8, SL_W / 2 + 20, HOOD - 1, 8)
        p.holes.append(nose)
        vel = box(SL_W / 2 - 18, SL_D - POCKET - 6, SL_W / 2 + 18, SL_D - 3)
        p.zones_dashed.append(vel)
        p.decor_excl.append(vel.buffer(2))
        p.labels.append((SL_W / 2, SL_D - POCKET + 0.5, "zone velcro", 2.3, 0, NUIT, "middle"))
    for h in p.holes:
        p.decor_excl.append(h.buffer(1.0))
    p.decor_zones = zones
    # repères de position de la boîte (bord libre x = 0) : 28 mm et 69 mm
    for y, t in [(HOOD, "28 · plaque"), (HOOD + BOX_D, "69 · arrière boîte")]:
        p.marks.append((0, y, t))
        p.decor_excl.append(rrect(0, y - 3, 23 if y < 40 else 30, y + 3, 2.5))
    p.labels += [(X1 + SL_H / 2, 34, "CÔTÉ", 3.0, 0, NUIT, "middle"),
                 (X1 + SL_H / 2, 22, "fente sangle (option)", 2.0, 0, NUIT, "middle"),
                 (X1 + SL_H / 2, SL_D - POCKET - 2, "micro · son", 2.0, 0, NUIT, "middle"),
                 (SL_W / 2 if top else 30, 6, "↑ avant (visage)", 2.3, 0, NUIT, "middle"),
                 (SL_W / 2, 40 if top else 38, "DESSUS" if top else "DESSOUS", 3.4, 0, NUIT, "middle")]
    ax = SL_W / 2 if top else 30
    p.decor_excl += [rrect(ax - 22, 1.5, ax + 22, 9, 2.5), rrect(SL_W / 2 - 14, 33 if top else 31, SL_W / 2 + 14, 43 if top else 41, 3),
                     rrect(X1 + 22, 28, X1 + 54, 37, 3), rrect(X1 + 14, 17.5, X1 + 62, 24, 3), rrect(X1 + 22, SL_D - POCKET - 6, X1 + 54, SL_D - POCKET + 2, 3)]
    return p

def piece_anneau(kind, n):
    p = Piece("Anneau d'épaisseur (Ø int. 25,6)" if kind == "E" else "Anneau de maintien (Ø int. 22)", f"A{n}")
    p.parts.append(ring(18, 18, 18)); p.holes.append(ring(18, 18, 12.8 if kind == "E" else 11.0))
    p.labels.append((18, 35.0 + 0.0, "", 0, 0, NUIT, "middle"))
    return p

def piece_cloison():
    p = Piece("Cloison centrale (option)", "C")
    D, H = 40.0, 61.0
    p.parts.append(box(8, 8, 8 + D, 8 + H))
    p.tabs.append((tab_poly((8, 8), (8, 8 + H), 8, 3, (-1, 0)), 90))
    p.tabs.append((tab_poly((8, 8), (8 + D, 8), 8, 3, (0, -1)), 0))
    p.folds += [(LineString([(8, 8), (8, 8 + H)]), "V"), (LineString([(8, 8), (8 + D, 8)]), "M")]
    p.labels += [(28, 36, "C", 4, 0, NUIT, "middle"), (28, 42, "cloison", 2.4, 0, "#55607A", "middle"),
                 (28, 47, "(option)", 2.2, 0, "#55607A", "middle")]
    return p

def piece_cale(n):
    p = Piece("Cale en accordéon", f"K{n}")
    p.parts.append(box(0, 0, 12, 64))
    for i, y in enumerate(range(8, 64, 4)):
        p.folds.append((LineString([(0, y), (12, y)]), "M" if i % 2 == 0 else "V"))
    return p

# ---------------------------------------------------------------- vagues
def wave_comps(seed, amp, wl):
    r = random.Random(seed)
    return [(amp * r.uniform(0.6, 1.0), wl * r.uniform(0.8, 1.2), r.uniform(0, 6.28)),
            (amp * r.uniform(0.25, 0.5), wl * r.uniform(0.33, 0.5), r.uniform(0, 6.28)),
            (amp * r.uniform(0.1, 0.25), wl * r.uniform(0.15, 0.22), r.uniform(0, 6.28))]

def wave_eval(comps, x): return sum(a * math.sin(2 * math.pi * x / l + ph) for a, l, ph in comps)

def wave_params(bounds, variant, seed):
    """Paramètres des vagues (source unique pour le PDF et pour Figma)."""
    x0, y0, x1, y1 = bounds
    r = random.Random(seed)
    bands = []
    y = y0 - 6; k = 0
    while y < y1 + 6:
        k += 1
        amp = r.uniform(2.5, 7.5); wl = r.uniform(35, 90)
        top = wave_comps(seed * 100 + k, amp, wl)
        thick = wave_comps(seed * 100 + k + 50, r.uniform(1, 3), r.uniform(40, 80))
        th0 = r.uniform(3, 9)
        choice = k % 4
        styles = []
        if variant == "claire":
            col, op = [(FLAMME, 0.55), (FLAMME, 0.25), (NUIT, 0.9), (FLAMME, 0.8)][choice]
            if col == NUIT: styles.append(("line", NUIT, 0.9, 0.45))
            else:
                styles.append(("fill", col, op, 0))
                if choice == 3: styles.append(("line", NUIT, 1.0, 0.3))
        elif variant == "nuit":
            col, op = [(FLAMME, 0.85), (BLANC, 0.9), (FLAMME, 0.35), (BLANC, 0.2)][choice]
            styles.append(("fill", col, op, 0))
            if choice in (0, 2): styles.append(("line", BLANC, 0.9, 0.35))
        else:
            styles.append(("line", FLAMME if choice % 2 else NUIT, 1.0, 0.5 if choice % 2 else 0.3))
        bands.append({"y": y, "top": top, "thick": thick, "th0": th0, "styles": styles})
        y += r.uniform(4.5, 9.5)
    return {"x0": x0 - 5, "x1": x1 + 5, "bands": bands}

def make_waves(bounds, variant, seed):
    P = wave_params(bounds, variant, seed)
    xs = [P["x0"] + i * 1.5 for i in range(int((P["x1"] - P["x0"]) / 1.5) + 2)]
    shapes = []
    for b in P["bands"]:
        upper = [(x, b["y"] + wave_eval(b["top"], x)) for x in xs]
        lower = [(x, b["y"] + wave_eval(b["top"], x) + b["th0"] + wave_eval(b["thick"], x)) for x in reversed(xs)]
        for kind, col, op, sw in b["styles"]:
            g = Polygon(upper + lower).buffer(0) if kind == "fill" else LineString(upper)
            shapes.append((g, kind, col, op, sw))
    return shapes

FIGMA = {"on": False, "specs": [], "off": (0, 0)}

def decor_svg(p, variant, seed):
    if not p.decor_zones: return ""
    allowed = unary_union(p.decor_zones)
    if p.decor_excl: allowed = allowed.difference(unary_union(p.decor_excl))
    if FIGMA["on"]:
        ox, oy = FIGMA["off"]
        zones = unary_union(p.decor_zones)
        FIGMA["specs"].append({"zones": [[round(z.bounds[0] + ox, 2), round(z.bounds[1] + oy, 2), round(z.bounds[2] - z.bounds[0], 2), round(z.bounds[3] - z.bounds[1], 2)] for z in p.decor_zones],
                               "bg": NUIT if variant == "nuit" else None, "dx": ox, "dy": oy,
                               "w": wave_params(allowed.difference(unary_union(p.img_excl)) .bounds if p.img_excl else allowed.bounds, variant, seed)})
        ov = []
        if p.decor_excl:
            ov.append(f'<path d="{geom_d(zones.intersection(unary_union(p.decor_excl)))}" fill="#FFFFFF"/>')
        if p.img_excl:
            ov.append(f'<path d="{geom_d(zones.intersection(unary_union(p.img_excl)))}" fill="{NUIT if variant == "nuit" else "#FFFFFF"}"/>')
        return "".join(ov)
    out = []
    if variant == "nuit":
        out.append(f'<path d="{geom_d(allowed)}" fill="{NUIT}" fill-rule="evenodd"/>')
    if p.img_excl: allowed = allowed.difference(unary_union(p.img_excl))
    for g, kind, col, op, sw in make_waves(allowed.bounds, variant, seed):
        gi = g.intersection(allowed)
        if gi.is_empty: continue
        if kind == "fill":
            out.append(f'<path d="{geom_d(gi)}" fill="{col}" fill-opacity="{op}" fill-rule="evenodd"/>')
        else:
            out.append(f'<path d="{line_d(gi)}" fill="none" stroke="{col}" stroke-opacity="{op}" stroke-width="{sw}" stroke-linecap="round"/>')
    return "".join(out)

# ---------------------------------------------------------------- rendu d'une pièce
def png_uri(name):
    with open(os.path.join(ICI, f"torix-mot-{name}.png"), "rb") as fh:
        return "data:image/png;base64," + base64.b64encode(fh.read()).decode()

def mot_traits(x, y, w, h, col):
    """« TORIX » en tracés simples (pas de police) : 5 lettres bâton à bouts ronds."""
    lw = w / 5.6; sw = h * 0.22; g = w * 0.15
    def X(i, u): return x + i * (lw + g) + u * lw
    def Y(v): return y + v * h
    d = []
    d.append(f"M{f(X(0,0))} {f(Y(0.1))}L{f(X(0,1))} {f(Y(0.1))}M{f(X(0,0.5))} {f(Y(0.1))}L{f(X(0,0.5))} {f(Y(0.92))}")
    rx, ry = lw / 2, h * 0.41
    d.append(f"M{f(X(1,0))} {f(Y(0.5))}a{f(rx)} {f(ry)} 0 1 0 {f(lw)} 0a{f(rx)} {f(ry)} 0 1 0 {f(-lw)} 0")
    d.append(f"M{f(X(2,0.05))} {f(Y(0.92))}L{f(X(2,0.05))} {f(Y(0.1))}L{f(X(2,0.6))} {f(Y(0.1))}Q{f(X(2,1))} {f(Y(0.1))} {f(X(2,1))} {f(Y(0.3))}Q{f(X(2,1))} {f(Y(0.5))} {f(X(2,0.6))} {f(Y(0.5))}L{f(X(2,0.05))} {f(Y(0.5))}M{f(X(2,0.5))} {f(Y(0.5))}L{f(X(2,1))} {f(Y(0.92))}")
    d.append(f"M{f(X(3,0.5))} {f(Y(0.36))}L{f(X(3,0.5))} {f(Y(0.92))}M{f(X(3,0.5))} {f(Y(0.08))}L{f(X(3,0.5))} {f(Y(0.1))}")
    d.append(f"M{f(X(4,0))} {f(Y(0.1))}L{f(X(4,1))} {f(Y(0.92))}M{f(X(4,1))} {f(Y(0.1))}L{f(X(4,0))} {f(Y(0.92))}")
    return f'<path d="{"".join(d)}" fill="none" stroke="{col}" stroke-width="{f(sw)}" stroke-linecap="round" stroke-linejoin="round"/>'

def text_el(x, y, t, size, angle=0, color=NUIT, anchor="start", weight="normal"):
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    tr = f' transform="rotate({angle} {f(x)} {f(y)})"' if angle else ""
    return (f'<text x="{f(x)}" y="{f(y)}" font-family="{FONT}" font-size="{f(size)}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}"{tr}>{t}</text>')

def piece_svg(p, ox, oy, variant="claire", seed=1, images=True):
    FIGMA["off"] = (ox, oy)
    if FIGMA["on"]: images = False
    s = [f'<g id="{p.code}" transform="translate({f(ox)} {f(oy)})">']
    for t, ang in p.tabs:
        s.append(f'<path d="{geom_d(t)}" fill="{COLLE_FOND}"/>')
        c = t.centroid
        s.append(text_el(c.x, c.y + 0.9, "colle", 2.4, ang, "#55607A", "middle"))
    s.append(decor_svg(p, variant, seed))
    if images:
        for (ix, iy, w, h) in p.images:
            nm = "blanc" if variant == "nuit" else "nuit"
            s.append(f'<image x="{f(ix)}" y="{f(iy)}" width="{f(w)}" height="{f(h)}" href="{png_uri(nm)}" xlink:href="{png_uri(nm)}"/>')
    if FIGMA["on"]:
        for (ix, iy, w, h) in p.images:
            s.append(mot_traits(ix, iy, w, h, BLANC if variant == "nuit" else NUIT))
    for z in p.zones_dashed:
        s.append(f'<path d="{geom_d(z)}" fill="#FFFFFF" stroke="{NUIT}" stroke-width="0.25" stroke-dasharray="1 1"/>')
    for e in p.extra: s.append(e)
    ol = p.outline()
    for ln, k in p.folds:
        seg = ln.intersection(ol.buffer(-0.05))
        if seg.is_empty: continue
        s.append(f'<path d="{line_d(seg)}" {st_mont() if k=="M" else st_vall()}/>')
    for (x, y, t) in p.marks:
        s.append(f'<path d="M{f(x)} {f(y)}L{f(x+3.2)} {f(y-1.8)}L{f(x+3.2)} {f(y+1.8)}Z" fill="{NUIT}"/>')
        s.append(text_el(x + 4.2, y + 0.9, t, 2.1, 0, NUIT))
    for (x, y, t, size, ang, col, anc) in p.labels:
        if t: s.append(text_el(x, y, t, size, ang, col, anc, "bold" if size >= 3 else "normal"))
    s.append(f'<path d="{geom_d(ol)}" {st_cut()} fill-rule="evenodd"/>')
    s.append("</g>")
    return "".join(s)

# ---------------------------------------------------------------- éléments de page
def control_square(x, y):
    return (f'<g id="carre-controle"><rect x="{f(x)}" y="{f(y)}" width="50" height="50" fill="none" stroke="{NUIT}" stroke-width="0.3"/>'
            f'<path d="M{f(x)} {f(y+25)}h4M{f(x+46)} {f(y+25)}h4M{f(x+25)} {f(y)}v4M{f(x+25)} {f(y+46)}v4" stroke="{NUIT}" stroke-width="0.25"/>'
            + text_el(x + 25, y + 21, "50 × 50 mm", 3.4, 0, NUIT, "middle", "bold")
            + text_el(x + 25, y + 27, "mesure à la règle :", 2.3, 0, "#55607A", "middle")
            + text_el(x + 25, y + 31, "si ≠ 50 mm, réimprime", 2.3, 0, "#55607A", "middle")
            + text_el(x + 25, y + 35, "en « taille réelle / 100 % »", 2.3, 0, "#55607A", "middle") + "</g>")

def legend(x, y, compact=False):
    s = [f'<g id="legende">', text_el(x, y, "LÉGENDE", 2.8, 0, NUIT, "start", "bold")]
    rows = [(st_cut(), "coupe (trait plein)"), (st_mont(), "pli montagne : l'arête sort côté imprimé"),
            (st_vall(), "pli vallée : se replie côté imprimé")]
    yy = y + 5
    for stl, t in rows:
        s.append(f'<path d="M{f(x)} {f(yy-0.9)}h12" {stl}/>'); s.append(text_el(x + 14, yy, t, 2.3)); yy += 4.5
    s.append(f'<rect x="{f(x)}" y="{f(yy-2.8)}" width="12" height="3.6" fill="{COLLE_FOND}"/>'); s.append(text_el(x + 14, yy, "« colle » : languette à encoller", 2.3)); yy += 4.5
    s.append(f'<path d="M{f(x)} {f(yy-0.9)}l3.2 -1.8v3.6Z" fill="{NUIT}"/>'); s.append(text_el(x + 14, yy, "repère : encoche de 1 mm au cutter", 2.3)); yy += 4.5
    if not compact:
        s.append(text_el(x, yy + 1, "Rainer chaque pli (stylo vide + règle) avant de plier.", 2.3, 0, "#55607A"))
    s.append("</g>")
    return "".join(s)

def header(x, y, page, total, titre):
    return (text_el(x, y, "CARDBOARD TORIX · gabarit v0.1", 3.4, 0, NUIT, "start", "bold")
            + text_el(x + 66, y, f"page {page}/{total} — {titre}", 3.0, 0, NUIT)
            + text_el(x, y + 4.4, "Imprimer en A4, « taille réelle / 100 % » (jamais « ajuster à la page »). Face imprimée = extérieur.", 2.3, 0, "#55607A"))

def svg_doc(w, h, body, figma=False):
    size = f'width="{f(w*72/25.4)}" height="{f(h*72/25.4)}"' if figma else f'width="{f(w)}mm" height="{f(h)}mm"'
    bg = "" if FIGMA["on"] else f'<rect width="{f(w)}" height="{f(h)}" fill="#FFFFFF"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" {size} viewBox="0 0 {f(w)} {f(h)}">'
            f'{bg}{body}</svg>')

# ---------------------------------------------------------------- pages
TOTAL = 4
def page_notice():
    W, H = 210, 297
    s = []
    s.append(text_el(12, 20, "CARDBOARD TORIX", 7.0, 0, NUIT, "start", "bold"))
    s.append(text_el(12, 27, "gabarit v0.1 · notice de montage · page 1/4", 3.6, 0, NUIT))
    s.append(text_el(12, 33, "Casque VR en papier pour iPhone (≈ 147 × 72 × 8 mm), passif : ni aimant ni bouton, le jeu se pilote à la voix.", 2.8, 0, "#55607A"))
    # bandeau vagues décoratif (léger)
    deco = Piece("bandeau", "deco"); deco.decor_zones = [box(0, 0, 186, 10)]; FIGMA["off"] = (12, 37)
    s.append(f'<g transform="translate(12 37)">{decor_svg(deco, "claire", 7)}</g>')
    y = 56
    def bloc(titre, lignes, y, x=12, size=2.75, lh=4.3, w=None):
        s.append(text_el(x, y, titre, 3.4, 0, NUIT, "start", "bold")); y += 5.5
        for l in lignes:
            bold = l.startswith("!")
            s.append(text_el(x, y, l.lstrip("!"), size, 0, NUIT, "start", "bold" if bold else "normal")); y += lh
        return y + 2
    y = bloc("1. Impression", [
        "!Imprime les pages 2 à 4 en A4, option « Taille réelle » / « 100 % ». Jamais « Ajuster à la page ».",
        "Vérifie le carré de contrôle de chaque page à la règle : il doit mesurer 50 × 50 mm.",
        "Papier : Canson 224 g/m² minimum (250 à 300 g/m² idéal). Si l'imprimante refuse ce grammage, imprime",
        "sur papier ordinaire et colle la feuille entière sur le Canson (colle en bombe ou bâton) avant de découper."], y)
    y = bloc("2. Matériel", [
        "• 4 feuilles A4 de Canson ≥ 224 g/m² (+ 1 de secours)",
        "• 2 lentilles biconvexes Ø 25 mm, focale ≈ 45 mm — cherche « lentilles Cardboard 25 mm 45 mm » (Amazon.fr,",
        "   AliExpress, eBay ; quelques euros la paire, souvent plusieurs jours de livraison). Pas reçues ? Monte tout sans,",
        "   elles se posent à la fin (étape 4).",
        "• colle vinylique ou bâton forte, ou adhésif double face fin",
        "• cutter, règle métallique, tapis ou carton de coupe, ciseaux ; un stylo à bille vide pour rainer",
        "• 2 pastilles de velcro adhésif (ou un élastique large) ; option : élastique de 25 mm pour la sangle de tête"], y)
    y = bloc("3. Montage", [
        "1  Rainer tous les pointillés (règle + stylo vide), puis découpe les traits pleins. Trous et fentes au cutter.",
        "2  Boîte optique (page 2) : plie B1 vers l'arrière, face imprimée dehors. Colle les côtés B2 et B3 : leur grande",
        "    languette derrière la plaque, les deux petites à l'intérieur du dessus et du dessous. Rabats les rebords",
        "    arrière vers l'intérieur : c'est sur eux que l'écran viendra s'appuyer.",
        "3  Option : colle la cloison C au dos de la plaque, bien au milieu entre les deux trous, languette en haut.",
        "4  Lentilles (côté imprimé de la plaque) : lentille sur son trou, puis un anneau d'épaisseur A1/A2, puis un anneau",
        "    de maintien A3/A4. Colle les anneaux, jamais la lentille. Lentille plus épaisse : ajoute un anneau d'épaisseur.",
        "5  Fourreau (pages 3 et 4) : plie F1 et F2. Fais une encoche de 1 mm sur chaque repère ▶. Colle la boîte dans",
        "    F1 : plaque des lentilles au repère 28, bord arrière au repère 69 (11 mm de logement derrière). Ferme avec F2.",
        "6  Couvercle : rabats-le sur l'arrière, patte sous le casque. Velcro : une pastille sur la zone marquée sous",
        "    le casque, l'autre au dos de la patte. Sinon, un élastique autour du casque.",
        "7  Jeu : lance Laboratorix en mode casque, glisse l'iPhone à l'horizontale, écran contre les rebords, posé sur le",
        "    fond, centré (les cales K1/K2 pliées en accordéon comblent le jeu sur les côtés). Ferme. Le micro et le",
        "    haut-parleur restent dégagés par les encoches des côtés. Option : sangle élastique dans les fentes."], y, lh=4.15)
    # coupe schématique
    y0 = y + 2
    s.append(text_el(12, y0, "4. Cotes retenues (profil « Cardboard v1 »)", 3.4, 0, NUIT, "start", "bold"))
    cotes = ["écart des centres des lentilles : 60 mm", "écran → centre optique : 42 mm",
             "fond du logement → axe des lentilles : 35 mm", "lentilles : Ø 25 mm, focale ≈ 45 mm (trou Ø 23)",
             "logement téléphone : 152 × 76 × 11 mm", "visière (visage → plaque) : 28 mm",
             "image virtuelle ≈ 63 cm devant l'œil (calcul)"]
    for i, c in enumerate(cotes): s.append(text_el(12, y0 + 6 + i * 4.2, "• " + c, 2.7))
    # schéma de coupe
    sx, sy, k = 108, y0 + 3, 0.95
    def R(x, yv, w, h, **kw):
        a = " ".join(f'{kk.replace("_","-")}="{v}"' for kk, v in kw.items())
        return f'<rect x="{f(sx+x*k)}" y="{f(sy+yv*k)}" width="{f(w*k)}" height="{f(h*k)}" {a}/>'
    s.append(R(0, 0, 80, 1, fill=NUIT) + R(0, 31, 80, 1, fill=NUIT))
    s.append(R(27.5, 1, 1, 30, fill=FLAMME))
    s.append(R(69, 2, 8, 28, fill="#9AA6BC"))
    s.append(R(80, 0, 1, 32, fill=NUIT))
    s.append(f'<ellipse cx="{f(sx+28*k)}" cy="{f(sy+16*k)}" rx="{f(2.2*k)}" ry="{f(10*k)}" fill="{BLANC}" stroke="{NUIT}" stroke-width="0.25"/>')
    s.append(f'<circle cx="{f(sx+10*k)}" cy="{f(sy+16*k)}" r="{f(3*k)}" fill="none" stroke="{NUIT}" stroke-width="0.3"/>')
    for (xa, xb, t) in [(0, 28, "28"), (28, 69, "41 (≈42 optique)"), (69, 80, "11")]:
        yy = sy + 36 * k
        s.append(f'<path d="M{f(sx+xa*k)} {f(yy)}H{f(sx+xb*k)}" stroke="{NUIT}" stroke-width="0.2" marker-start="" />')
        s.append(text_el(sx + (xa + xb) / 2 * k, yy + 3.5, t, 2.2, 0, NUIT, "middle"))
    s.append(text_el(sx + 10 * k, sy - 1.5, "œil", 2.2, 0, NUIT, "middle"))
    s.append(text_el(sx + 28 * k, sy - 1.5, "lentille", 2.2, 0, NUIT, "middle"))
    s.append(text_el(sx + 74 * k, sy - 1.5, "iPhone", 2.2, 0, NUIT, "middle"))
    s.append(text_el(sx, sy + 46 * k, "coupe de côté, en mm (non à l'échelle exacte)", 2.1, 0, "#55607A"))
    # légende + carré
    s.append(legend(12, 246))
    s.append(control_square(148, 236))
    s.append(text_el(12, 289, "Gabarit Torix v0.1 — prototype non testé : rien n'a encore été monté pour de vrai. Maison Torix, Paris.", 2.2, 0, "#55607A"))
    return svg_doc(W, H, "".join(s))

def page_boite(variant):
    W, H = 297, 210
    s = [header(10, 14, 2, TOTAL, "Boîte optique (B1, B2, B3)")]
    b1 = piece_boite(); s.append(piece_svg(b1, 10, 22, variant))
    s.append(piece_svg(piece_cote("B2"), 167, 22, variant))
    s.append(piece_svg(piece_cote("B3"), 230, 22, variant))
    s.append(control_square(167, 128))
    s.append(legend(222, 132, compact=True))
    s.append(text_el(222, 165, "B1 se plie en boîte ouverte", 2.3)); s.append(text_el(222, 169, "à l'arrière ; B2 et B3", 2.3))
    s.append(text_el(222, 173, "ferment les côtés.", 2.3))
    s.append(text_el(222, 179, "Aucun décor : cette boîte", 2.3, 0, "#55607A")); s.append(text_el(222, 183, "est cachée dans le fourreau.", 2.3, 0, "#55607A"))
    return svg_doc(W, H, "".join(s))

def page_f1(variant):
    W, H = 297, 210
    s = [header(10, 14, 3, TOTAL, "Fourreau A : dessus + côté + couvercle (F1)")]
    s.append(piece_svg(piece_fourreau("F1"), 10, 21, variant, seed=11))
    s.append(control_square(176, 108))
    s.append(legend(176, 165, compact=True))
    s.append(text_el(236, 112, "Plie tout vers l'arrière", 2.3)); s.append(text_el(236, 116, "(face imprimée dehors).", 2.3))
    s.append(text_el(236, 122, "La languette « colle » de", 2.3)); s.append(text_el(236, 126, "F1 se glisse sous le bord", 2.3))
    s.append(text_el(236, 130, "libre de F2 (dessous).", 2.3))
    return svg_doc(W, H, "".join(s))

def page_f2(variant):
    W, H = 297, 210
    s = [header(10, 14, 4, TOTAL, "Fourreau B (F2) + anneaux, cloison, cales")]
    s.append(piece_svg(piece_fourreau("F2"), 10, 21, variant, seed=23))
    # petites pièces
    s.append(control_square(10, 112))
    ys = 110
    for i, (kind, cx, cy) in enumerate([("E", 70, ys), ("E", 110, ys), ("M", 70, ys + 42), ("M", 110, ys + 42)]):
        a = piece_anneau(kind, i + 1); s.append(piece_svg(a, cx, cy, variant))
        s.append(text_el(cx + 18, cy + 18.9, f"A{i+1}", 2.6, 0, NUIT, "middle", "bold"))
        s.append(text_el(cx + 18, cy + 40, "épaisseur Ø25,6" if kind == "E" else "maintien Ø22", 2.2, 0, "#55607A", "middle"))
    s.append(piece_svg(piece_cloison(), 154, 112, variant))
    s.append(piece_svg(piece_cale(1), 214, 116, variant)); s.append(piece_svg(piece_cale(2), 232, 116, variant))
    s.append(text_el(214, 113, "K1", 2.6, 0, NUIT, "start", "bold")); s.append(text_el(232, 113, "K2", 2.6, 0, NUIT, "start", "bold"))
    s.append(text_el(214, 186, "cales en accordéon", 2.2, 0, "#55607A"))
    s.append(legend(10, 170, compact=True))
    s.append(text_el(252, 112, "Anneaux : 2 d'épaisseur", 2.3)); s.append(text_el(252, 116, "(A1, A2) et 2 de", 2.3))
    s.append(text_el(252, 120, "maintien (A3, A4).", 2.3))
    s.append(text_el(252, 126, "Cloison C : option,", 2.3)); s.append(text_el(252, 130, "évite de voir l'image", 2.3)); s.append(text_el(252, 134, "de l'autre œil.", 2.3))
    return svg_doc(W, H, "".join(s))

VARIANTES = {"claire": "vagues sur fond blanc (recommandée, économe en encre)",
             "nuit": "vagues sur fond bleu nuit (gourmande en encre)",
             "traits": "vagues au trait (la plus économe)"}

if __name__ == "__main__":
    import cairosvg
    from pypdf import PdfWriter, PdfReader
    import io
    svgdir, figdir = os.path.join(RACINE, "svg"), os.path.join(RACINE, "svg-figma")
    notice = page_notice()
    for variant in VARIANTES:
        pages = [("p1-notice", notice), ("p2-boite-optique", page_boite(variant)),
                 ("p3-fourreau-A", page_f1(variant)), ("p4-fourreau-B-petites-pieces", page_f2(variant))]
        writer = PdfWriter()
        for nom, svg in pages:
            fn = f"{nom}.svg" if nom == "p1-notice" else f"{nom}-{variant}.svg"
            with open(os.path.join(svgdir, fn), "w") as fh: fh.write(svg)
            pdf = cairosvg.svg2pdf(bytestring=svg.encode())
            for pg in PdfReader(io.BytesIO(pdf)).pages: writer.add_page(pg)
        out = os.path.join(RACINE, f"cardboard-torix-v0.1-{variant}.pdf")
        writer.add_metadata({"/Title": f"Cardboard Torix — gabarit v0.1 ({variant})"})
        with open(out, "wb") as fh: writer.write(fh)
        print("écrit", out)
    # SVG pour Figma : 1 mm = 2,8346 unités, sans texte (ajouté dans Figma en Inter), sans image (PNG importé à part)
    for variant in VARIANTES:
        for code, maker, kw in [("F1", lambda: piece_fourreau("F1"), {"seed": 11}), ("F2", lambda: piece_fourreau("F2"), {"seed": 23}),
                                ("B1", piece_boite, {}), ("B2", lambda: piece_cote("B2"), {}), ("B3", lambda: piece_cote("B3"), {}),
                                ("C", piece_cloison, {})]:
            if variant != "claire" and code not in ("F1", "F2"): continue
            p = maker(); p.labels = []; p.tabs = [(t, a) for t, a in p.tabs]
            x0, y0, x1, y1 = p.bounds()
            body = piece_svg(p, -x0 + 1, -y0 + 1, variant, images=False, **kw)
            body = re.sub(r"<text[^>]*>.*?</text>", "", body)
            w, h = x1 - x0 + 2, y1 - y0 + 2
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w*72/25.4)}" height="{f(h*72/25.4)}" viewBox="0 0 {f(w)} {f(h)}">{body}</svg>')
            with open(os.path.join(figdir, f"{code}-{variant}.svg"), "w") as fh: fh.write(svg)
    print("svg figma ok")

# ---------------------------------------------------------------- vue montée (oblique simple) + SVG pleine page pour Figma
def vue_montee(variant, seed=11):
    """Casque vu de l'arrière-dessus : couvercle de face, dessus et côté en oblique. Unités mm."""
    p = piece_fourreau("F1")
    fond = NUIT if variant == "nuit" else "#FFFFFF"
    faces = []
    def face(zone, excl, img=False):
        q = Piece("f", "f"); q.decor_zones = [zone]; q.decor_excl = []
        q.img_excl = p.img_excl if img else []
        return decor_svg(q, variant, seed)
    X1, X2 = SL_W, SL_W + SL_H
    top = box(0, 0, X1, SL_D); side = box(X1, 0, X2, SL_D); lid = box(0, SL_D, X1, SL_D + LID_H)
    s = []
    # dessus : (u=x, v=y) -> X = u - 0.45 v + 36 ; Y = 0.35 v - 28
    s.append(f'<g transform="matrix(1 0 -0.45 0.35 36 -28)"><path d="{geom_d(top)}" fill="{fond}"/>{face(top, None)}'
             f'<path d="{geom_d(top)}" fill="#FFFFFF" fill-opacity="0.12" stroke="{NUIT}" stroke-width="0.6"/></g>')
    # côté : u = x-152 (hauteur), v = y -> X = -0.45 v + 188 ; Y = u + 0.35 v - 28
    s.append(f'<g transform="matrix(0 1 -0.45 0.35 188 -28) translate(-152 0)"><path d="{geom_d(side)}" fill="{fond}"/>{face(side, None)}'
             f'<path d="{geom_d(side)}" fill="{NUIT}" fill-opacity="0.18" stroke="{NUIT}" stroke-width="0.6"/></g>')
    # couvercle de face
    w = 74; h = w * 282 / 1205
    s.append(f'<g transform="translate(0 -80)"><path d="{geom_d(lid)}" fill="{fond}"/>{face(lid, None, img=True)}'
             f'<image x="{f(X1/2-w/2)}" y="{f(SL_D+LID_H/2-h/2)}" width="{f(w)}" height="{f(h)}" href="{png_uri("blanc" if variant=="nuit" else "nuit")}"/>'
             f'<path d="{geom_d(lid)}" fill="none" stroke="{NUIT}" stroke-width="0.6"/></g>')
    body = f'<g transform="translate(4 34)">{"".join(s)}</g>'
    W, H = 200, 116
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(W*72/25.4)}" height="{f(H*72/25.4)}" viewBox="0 0 {W} {H}">{body}</svg>')

if __name__ == "__main__":
    figp = os.path.join(RACINE, "svg-figma")
    for v in VARIANTES:
        with open(os.path.join(figp, f"vue-montee-{v}.svg"), "w") as fh: fh.write(vue_montee(v))
    # pages complètes en points (1 mm = 2,8346 pt) pour import Figma
    for fn in sorted(os.listdir(os.path.join(RACINE, "svg"))):
        s = open(os.path.join(RACINE, "svg", fn)).read()
        s = re.sub(r'width="([\d.]+)mm" height="([\d.]+)mm"', lambda m: f'width="{f(float(m.group(1))*72/25.4)}" height="{f(float(m.group(2))*72/25.4)}"', s, count=1)
        open(os.path.join(figp, "page-" + fn), "w").write(s)
    print("vues + pages figma ok")

if __name__ == "__main__":
    import json
    FIGMA["on"] = True
    bundles = {}
    jobs = [("P1", "claire", page_notice), ("P2", "claire", page_boite)] + [(f"P{n}", v, fn) for v in VARIANTES for n, fn in ((3, page_f1), (4, page_f2))]
    for code, v, fn in jobs:
        FIGMA["specs"] = []
        svg = fn() if fn is page_notice else fn(v)
        svg = re.sub(r'width="([\d.]+)mm" height="([\d.]+)mm"', lambda m: f'width="{f(float(m.group(1))*72/25.4)}" height="{f(float(m.group(2))*72/25.4)}"', svg, count=1)
        specs = json.loads(json.dumps(FIGMA["specs"]), parse_float=lambda x: round(float(x), 3))
        bundles[f"{code}-{v}"] = {"svg": svg, "decor": specs}
    os.makedirs(os.path.join(RACINE, "source", "figma"), exist_ok=True)
    for k, b in bundles.items():
        with open(os.path.join(RACINE, "source", "figma", k + ".json"), "w") as fh: json.dump(b, fh, ensure_ascii=False, separators=(",", ":"))
        print(k, len(b["svg"]), len(json.dumps(b["decor"], separators=(",", ":"))))

if __name__ == "__main__":
    # cartouche + mot TORIX en tracés, en coordonnées du couvercle (mm), pour la vue montée Figma
    p = piece_fourreau("F1"); (ix, iy, w, h) = p.images[0]
    for v in VARIANTES:
        car = p.img_excl[0]
        car = affinity.translate(car, 0, -SL_D)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(SL_W*72/25.4)}" height="{f(LID_H*72/25.4)}" viewBox="0 0 {f(SL_W)} {f(LID_H)}">'
               f'<path d="{geom_d(car)}" fill="{NUIT if v == "nuit" else "#FFFFFF"}"/>{mot_traits(ix, iy - SL_D, w, h, BLANC if v == "nuit" else NUIT)}</svg>')
        open(os.path.join(RACINE, "source", "figma", f"vue-couvercle-{v}.svg"), "w").write(svg)
