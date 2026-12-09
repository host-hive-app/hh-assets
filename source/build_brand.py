#!/usr/bin/env python3
"""Build the HostHive brand package from geometry: every SVG and PNG in this repo's brand folders.

The mark is a pointy-top hexagon read as a cube: a navy top, a blue and a light-blue face, navy walls,
a chevron roof over a house cut from the bottom (with a 2x2 window), and two calendar rings on top.
All coordinates are in "design units" on the 1024-unit grid the original app icon was drawn on, so the
mark here matches that icon exactly; nothing is traced from pixels at render time.

    python3 source/build_brand.py          # writes everything, from the repo root or anywhere

Needs Pillow, shapely and fontTools, the Inter font (OFL) for the wordmark, and vectorcraft-cli, which turns
each SVG master into the editable sources in logo/source/ (.ai, .eps, .pdf, .vectorcraft).
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from shapely.affinity import scale as shp_scale, translate
from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------- brand
NAVY = "#00446d"
BLUE = "#3b9dff"
SKY = "#6fb5ef"
WHITE = "#ffffff"
INK = "#0b1220"
COLORS = {
    "navy": {"hex": NAVY, "use": "Top, walls, roof, rings, wordmark"},
    "blue": {"hex": BLUE, "use": "Left face, window, links and buttons"},
    "sky": {"hex": SKY, "use": "Right face, light accents"},
    "white": {"hex": WHITE, "use": "Backgrounds, the house"},
}
FONT_CANDIDATES = [
    Path.home() / "Library/Fonts/InterSemiBold.ttf",
    Path("/Library/Fonts/InterSemiBold.ttf"),
]
WORDMARK = "HostHive"

# ---------------------------------------------------------------- mark geometry (design units)
CX, CY, R = 510.0, 494.0, 376.0          # hexagon centre and circumradius
T30 = math.tan(math.radians(30))
HW = R * math.cos(math.radians(30))      # half width of the hexagon
WALL = HW / 2                            # house side walls sit at CX +/- WALL
GAP, BAND = 42.0, 44.0                   # white chevron gap, navy roof band
RING_DX, RING_R, RING_TOP, RING_BOTTOM = 190.0, 26.0, 136.0, 292.0
HALO_R = 50.0                            # white clearance around each ring
WIN_CY, WIN_SQ, WIN_GAP = 707.0, 27.0, 14.0
ARC = 16                                 # segments per quarter circle


def _hexagon() -> Polygon:
    pts = [(CX + R * math.cos(math.radians(a)), CY + R * math.sin(math.radians(a))) for a in range(-90, 270, 60)]
    return Polygon(pts)


def _below(offset: float) -> Polygon:
    """Everything below the chevron line y = CY + offset + |x - CX| * tan30, within a big frame."""
    far = 2000.0
    return Polygon([(CX - far, CY + offset + far * T30), (CX, CY + offset), (CX + far, CY + offset + far * T30),
                    (CX + far, 4000), (CX - far, 4000)])


def _pill(cx: float, top: float, bottom: float, r: float) -> Polygon:
    return unary_union([box(cx - r, top + r, cx + r, bottom - r),
                        Point(cx, top + r).buffer(r, quad_segs=ARC), Point(cx, bottom - r).buffer(r, quad_segs=ARC)])


def mark_layers() -> list[tuple[str, object]]:
    """(role, geometry) from back to front; roles are navy / blue / sky."""
    hexagon = _hexagon()
    T = (CX, CY - R)
    mUL, mUR = (CX - WALL, CY - 0.75 * R), (CX + WALL, CY - 0.75 * R)
    P, Q = (CX, CY - R / 2), (CX, CY)
    top = Polygon([T, mUR, P, mUL])
    left_face = Polygon([(CX - HW, CY - R / 2), mUL, P, Q, (CX - WALL, CY + WALL * T30), (CX - HW, CY)])
    right_face = shp_scale(left_face, xfact=-1, origin=(CX, CY))
    house = box(CX - WALL, 0, CX + WALL, 4000)
    left_wall = Polygon([(CX - HW, CY), (CX - WALL, CY + WALL * T30), (CX - WALL, CY + R / 2 + WALL * T30),
                         (CX - HW, CY + R / 2)])                              # face bottom down to the hexagon edge
    lower = unary_union([left_wall, shp_scale(left_wall, xfact=-1, origin=(CX, CY))])
    roof = house.intersection(_below(GAP)).difference(_below(GAP + BAND))  # navy chevron band
    halos, rings = [], []
    for sx in (-1, 1):
        x = CX + sx * RING_DX
        c = RING_BOTTOM - RING_R
        halos.append(unary_union([box(x - HALO_R, -1000, x + HALO_R, c), Point(x, c).buffer(HALO_R, quad_segs=ARC)]))
        rings.append(_pill(x, RING_TOP, RING_BOTTOM, RING_R))
    halo = unary_union(halos)
    half = WIN_SQ + WIN_GAP / 2
    window = unary_union([box(CX + dx, WIN_CY + dy, CX + dx + WIN_SQ, WIN_CY + dy + WIN_SQ)
                          for dx in (-half, WIN_GAP / 2) for dy in (-half, WIN_GAP / 2)])
    return [
        ("navy", unary_union([top.difference(halo), lower, roof])),
        ("blue", left_face.difference(halo)),
        ("sky", right_face.difference(halo)),
        ("blue", window),
        ("navy", unary_union(rings)),
    ]


# ---------------------------------------------------------------- wordmark (font outlines -> polygons)
class _FlatPen(BasePen):
    def __init__(self, glyphset, steps: int = 10):
        super().__init__(glyphset)
        self.contours: list[list[tuple[float, float]]] = []
        self._cur: list[tuple[float, float]] = []
        self.steps = steps

    def _moveTo(self, p):
        self._cur = [p]

    def _lineTo(self, p):
        self._cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self._cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1 - t
            self._cur.append((mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0],
                              mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self._cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1 - t
            self._cur.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                              mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))

    def _closePath(self):
        if len(self._cur) > 2:
            self.contours.append(self._cur)
        self._cur = []

    _endPath = _closePath


def _font_path() -> Path:
    for p in FONT_CANDIDATES:
        if p.exists():
            return p
    raise SystemExit("Inter SemiBold not found; install Inter (OFL) to build the wordmark")


def wordmark(cap_height: float, tracking: float = -0.004):
    """The wordmark as one geometry, baseline at y=0, left at x=0, y down; returns (geometry, width)."""
    font = TTFont(str(_font_path()))
    upm = font["head"].unitsPerEm
    cap = font["OS/2"].sCapHeight or 0.727 * upm
    k = cap_height / cap
    gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
    kern = _kerning(font)
    x, parts, prev = 0.0, [], None
    for ch in WORDMARK:
        name = cmap[ord(ch)]
        if prev is not None:
            x += kern.get((prev, name), 0)
        pen = _FlatPen(gs)
        gs[name].draw(pen)
        # nonzero fill: outlines one way add, counters the other way subtract (overlapping strokes stay solid)
        fills, holes = [], []
        for c in pen.contours:
            ring = [(x + px, -py) for px, py in c]
            area2 = sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]))
            (fills if area2 > 0 else holes).append(Polygon(ring).buffer(0))
        parts.append(unary_union(fills).difference(unary_union(holes)) if holes else unary_union(fills))
        x += hmtx[name][0] + tracking * upm
        prev = name
    g = shp_scale(unary_union(parts), xfact=k, yfact=k, origin=(0, 0))
    return g, (x - tracking * upm) * k


def _kerning(font) -> dict:
    """Pair kerning for the wordmark's letters from GPOS (format 1 pairs and class pairs)."""
    pairs: dict = {}
    if "GPOS" not in font:
        return pairs
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for st in lookup.SubTable:
            st = getattr(st, "ExtSubTable", st)
            if getattr(st, "LookupType", None) != 2 and type(st).__name__ != "PairPos":
                continue
            cov = st.Coverage.glyphs
            if st.Format == 1:
                for i, first in enumerate(cov):
                    for rec in st.PairSet[i].PairValueRecord:
                        v = getattr(rec.Value1, "XAdvance", 0) if rec.Value1 else 0
                        if v:
                            pairs.setdefault((first, rec.SecondGlyph), v)
            elif st.Format == 2:
                c1, c2 = st.ClassDef1.classDefs, st.ClassDef2.classDefs
                for first in cov:
                    row = st.Class1Record[c1.get(first, 0)]
                    for second, cls2 in list(c2.items()):
                        rec = row.Class2Record[cls2]
                        v = getattr(rec.Value1, "XAdvance", 0) if rec.Value1 else 0
                        if v:
                            pairs.setdefault((first, second), v)
    return pairs


# ---------------------------------------------------------------- artwork = colored layers + frame
@dataclass
class Art:
    layers: list[tuple[str, object]]   # (hex color, geometry)
    bounds: tuple[float, float, float, float]

    def fit(self, w: float, h: float, fraction: float, center=True) -> "Art":
        """Scale so the art's larger side is `fraction` of the frame's matching side, centered in (0,0,w,h)."""
        x0, y0, x1, y1 = self.bounds
        aw, ah = x1 - x0, y1 - y0
        k = min(w * fraction / aw, h * fraction / ah)
        ox, oy = (w - aw * k) / 2 - x0 * k, (h - ah * k) / 2 - y0 * k
        layers = [(c, translate(shp_scale(g, xfact=k, yfact=k, origin=(0, 0)), ox, oy)) for c, g in self.layers]
        return Art(layers, (0, 0, w, h))


def colored_mark(scheme: str = "color") -> Art:
    palette = {
        "color": {"navy": NAVY, "blue": BLUE, "sky": SKY},
        "on-dark": {"navy": WHITE, "blue": BLUE, "sky": SKY},
        "navy": {"navy": NAVY, "blue": NAVY, "sky": NAVY},
        "white": {"navy": WHITE, "blue": WHITE, "sky": WHITE},
    }[scheme]
    layers = [(palette[role], g) for role, g in mark_layers()]
    if scheme in ("navy", "white"):
        # one color: faces merge into one shape; the halos, chevron gap and house stay cut out
        layers = [(palette["navy"], unary_union([g for _, g in layers]))]
    return Art(layers, unary_union([g for _, g in layers]).bounds)


def lockup(kind: str, scheme: str = "color") -> Art:
    m = colored_mark(scheme)
    mx0, my0, mx1, my1 = m.bounds
    mh = my1 - my0
    text_color = {"color": NAVY, "on-dark": WHITE, "navy": NAVY, "white": WHITE}[scheme]
    if kind == "horizontal":
        g, tw = wordmark(cap_height=0.40 * mh)
        gap = 0.20 * mh
        tx = mx1 + gap
        ty = my0 + mh / 2 + 0.20 * mh       # cap height centered on the mark
        text = translate(g, tx, ty)
    else:  # stacked
        g, tw = wordmark(cap_height=0.26 * mh)
        tx = (mx0 + mx1) / 2 - tw / 2
        ty = my1 + 0.18 * mh + 0.26 * mh
        text = translate(g, tx, ty)
    layers = m.layers + [(text_color, text)]
    return Art(layers, unary_union([gg for _, gg in layers]).bounds)


# ---------------------------------------------------------------- writers
def _polys(g):
    if isinstance(g, Polygon):
        return [] if g.is_empty else [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for gg in getattr(g, "geoms", []) for p in _polys(gg)]


def _d(g) -> str:
    out = []
    for p in _polys(g):
        for ring in [p.exterior, *p.interiors]:
            pts = list(ring.coords)[:-1]
            out.append("M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z")
    return " ".join(out)


def write_svg(art: Art, path: Path, pad: float = 0.0, background: str | None = None, title: str = "HostHive"):
    x0, y0, x1, y1 = art.bounds
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w, h = x1 - x0, y1 - y0
    body = [f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{background}"/>'] if background else []
    body += [f'<path fill="{c}" fill-rule="evenodd" d="{_d(g)}"/>' for c, g in art.layers]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.2f} {y0:.2f} {w:.2f} {h:.2f}" '
           f'role="img" aria-label="{title}"><title>{title}</title>' + "".join(body) + "</svg>\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg)


def render(art: Art, w: int, h: int, background: str | None = None, ss: int = 4) -> Image.Image:
    """Rasterize art already fitted to (0,0,w,h), supersampled ss times, as RGBA."""
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0) if background is None else _rgba(background))
    for color, g in art.layers:
        mask = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(mask)
        for p in _polys(g):
            d.polygon([(x * ss, y * ss) for x, y in p.exterior.coords], fill=255)
            for ring in p.interiors:
                d.polygon([(x * ss, y * ss) for x, y in ring.coords], fill=0)
        layer = Image.new("RGBA", (W, H), _rgba(color))
        img = Image.composite(layer, img, mask) if background is not None else _over(img, layer, mask)
    return img.resize((w, h), Image.LANCZOS)


def _over(base: Image.Image, layer: Image.Image, mask: Image.Image) -> Image.Image:
    layer = layer.copy()
    layer.putalpha(mask)
    return Image.alpha_composite(base, layer)


def _rgba(hexcolor: str):
    h = hexcolor.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def png(art: Art, path: Path, w: int, h: int, fraction: float, background: str | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    render(art.fit(w, h, fraction), w, h, background).save(path, optimize=True)


def png_by_height(art: Art, path: Path, height: int, pad_ratio: float = 0.0, background: str | None = None):
    x0, y0, x1, y1 = art.bounds
    ratio = (x1 - x0) / (y1 - y0)
    inner = height / (1 + 2 * pad_ratio)
    w = round(inner * ratio + 2 * pad_ratio * inner)
    png(art, path, w, height, 1 / (1 + 2 * pad_ratio), background)


# ---------------------------------------------------------------- the package
def build():
    mark = colored_mark("color")
    written: list[Path] = []

    def out(rel: str) -> Path:
        p = ROOT / rel
        written.append(p)
        return p

    # vector masters
    for scheme in ("color", "on-dark", "navy", "white"):
        write_svg(colored_mark(scheme), out(f"logo/svg/hosthive-mark-{scheme}.svg"))
        write_svg(lockup("horizontal", scheme), out(f"logo/svg/hosthive-logo-horizontal-{scheme}.svg"))
        write_svg(lockup("stacked", scheme), out(f"logo/svg/hosthive-logo-stacked-{scheme}.svg"))

    # editable sources for Illustrator, VectorCraft and print: one per SVG master
    masters = sorted((ROOT / "logo/svg").glob("*.svg"))
    with ThreadPoolExecutor(max_workers=6) as pool:
        for paths in pool.map(_editable_sources, masters):
            written.extend(paths)

    # raster logos (transparent): mark by size, lockups by height
    for scheme in ("color", "on-dark", "navy", "white"):
        m = colored_mark(scheme)
        for size in (256, 512, 1024, 2048):
            png(m, out(f"logo/png/hosthive-mark-{scheme}-{size}.png"), size, size, 1.0)
        for height in (128, 256, 512):
            png_by_height(lockup("horizontal", scheme), out(f"logo/png/hosthive-logo-horizontal-{scheme}-{height}h.png"), height)
        png_by_height(lockup("stacked", scheme), out(f"logo/png/hosthive-logo-stacked-{scheme}-1024h.png"), 1024)

    # web: favicons, touch icon, PWA icons
    write_svg(mark, out("web/favicon.svg"))
    for s in (16, 32, 48):
        png(mark, out(f"web/favicon-{s}x{s}.png"), s, s, 0.94)
    ico_imgs = [render(mark.fit(s, s, 0.94), s, s) for s in (16, 32, 48)]
    ico_path = out("web/favicon.ico")
    ico_imgs[-1].save(ico_path, sizes=[(16, 16), (32, 32), (48, 48)], append_images=ico_imgs[:-1])
    png(mark, out("web/apple-touch-icon.png"), 180, 180, 0.66, WHITE)       # iOS draws transparency as black
    for s in (192, 512):
        png(mark, out(f"web/android-chrome-{s}x{s}.png"), s, s, 0.80)
        png(mark, out(f"web/maskable-{s}x{s}.png"), s, s, 0.58, WHITE)        # inside the 80% safe circle

    # app icons
    png(mark, out("app-icons/ios-app-icon-1024.png"), 1024, 1024, 0.64, WHITE)
    png(mark, out("app-icons/android-adaptive-foreground-1024.png"), 1024, 1024, 0.48)
    Image.new("RGBA", (1024, 1024), _rgba(WHITE)).save(out("app-icons/android-adaptive-background-1024.png"))
    png(colored_mark("white"), out("app-icons/android-monochrome-1024.png"), 1024, 1024, 0.48)

    # email: square, transparent; templates show it at 140 px wide, so 420 px is 3x
    png(mark, out("email/hosthive-email-logo-420.png"), 420, 420, 0.70)
    png_by_height(lockup("horizontal"), out("email/hosthive-email-header-120h.png"), 120, 0.15)

    # social: profile avatar (circle-safe), default share card
    png(mark, out("social/profile-avatar-1024.png"), 1024, 1024, 0.58, WHITE)
    _share_card(out("social/share-card-1200x630.png"))

    # legacy names at the repo root: same files apps and emails already load by URL
    legacy = {
        "favicon.ico": ico_path,
        "favicon-16x16.png": ROOT / "web/favicon-16x16.png",
        "apple-touch-icon.png": ROOT / "web/apple-touch-icon.png",
        "android-chrome-192x192.png": ROOT / "web/android-chrome-192x192.png",
        "android-chrome-512x512.png": ROOT / "web/android-chrome-512x512.png",
        "mobile_icon.png": ROOT / "app-icons/ios-app-icon-1024.png",
        "mobile_adaptive-icon.png": ROOT / "app-icons/android-adaptive-foreground-1024.png",
        "hosthive_email_logo.png": ROOT / "email/hosthive-email-logo-420.png",
    }
    for name, src in legacy.items():
        (ROOT / name).write_bytes(src.read_bytes())
        written.append(ROOT / name)

    (ROOT / "brand").mkdir(exist_ok=True)
    (ROOT / "brand/colors.json").write_text(json.dumps(COLORS, indent=2) + "\n")
    written.append(ROOT / "brand/colors.json")
    _brand_sheet(out("brand/hosthive-brand-sheet.png"))
    return written


VECTORCRAFT = shutil.which("vectorcraft-cli") or str(Path.home() / ".local/bin/vectorcraft-cli")
SOURCE_FORMATS = {
    "ai": {},                                                                   # PDF-compatible, opens in Illustrator
    "eps": {"cmykPostScript": False, "previewFormat": "none", "thumbnails": False},  # brand RGB, no raster preview
    "pdf": {},
    "vectorcraft": {},
}


def _editable_sources(svg: Path) -> list[Path]:
    """Convert one SVG master to every editable format with VectorCraft's headless CLI."""
    if not Path(VECTORCRAFT).exists():
        raise SystemExit("vectorcraft-cli not found; install it with the /craft skill's scripts/install.sh")
    out_dir = ROOT / "logo/source"
    out_dir.mkdir(parents=True, exist_ok=True)
    args, paths = [VECTORCRAFT, "run", "--in", str(svg)], []
    for fmt, options in SOURCE_FORMATS.items():
        dest = out_dir / f"{svg.stem}.{fmt}"
        args += ["--cmd", "document.export", "--params",
                 json.dumps({"path": str(dest), "format": fmt, **options})]
        paths.append(dest)
    done = subprocess.run(args, capture_output=True, text=True, timeout=300)
    missing = [p for p in paths if not p.exists()]
    if done.returncode or missing:
        raise SystemExit(f"vectorcraft-cli failed on {svg.name}: {done.stderr[-800:] or missing}")
    return paths


def _share_card(path: Path):
    w, h = 1200, 630
    art = lockup("horizontal")
    img = render(art.fit(w, h, 0.56), w, h, WHITE)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)


def _brand_sheet(path: Path):
    """One page: the lockups, the mark on light and dark, the colors, clear space."""
    W, H = 2400, 1500
    sheet = Image.new("RGBA", (W, H), _rgba("#f5f7fa"))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(_font_path()), 34)
    small = ImageFont.truetype(str(_font_path()), 26)
    d.text((80, 60), "HostHive brand", fill=_rgba(INK), font=ImageFont.truetype(str(_font_path()), 56))

    def card(x, y, w, h, bg, art, frac, label):
        d.rounded_rectangle((x, y, x + w, y + h), 24, fill=_rgba(bg), outline=_rgba("#e3e8ef"))
        sheet.alpha_composite(render(art.fit(w, h, frac), w, h), (x, y))
        d.text((x, y + h + 14), label, fill=_rgba("#5b6675"), font=small)

    card(80, 170, 1100, 420, WHITE, lockup("horizontal"), 0.62, "Horizontal lockup")
    card(1220, 170, 520, 420, WHITE, lockup("stacked"), 0.70, "Stacked lockup")
    card(1780, 170, 540, 420, NAVY, colored_mark("on-dark"), 0.62, "Mark on dark")
    card(80, 680, 420, 420, WHITE, colored_mark("color"), 0.70, "Mark")
    card(540, 680, 420, 420, WHITE, colored_mark("navy"), 0.70, "One color")
    card(1000, 680, 420, 420, BLUE, colored_mark("white"), 0.70, "Reversed")
    x = 1480
    for name, info in COLORS.items():
        d.rounded_rectangle((x, 680, x + 190, 870), 20, fill=_rgba(info["hex"]), outline=_rgba("#e3e8ef"))
        d.text((x, 885), name.capitalize(), fill=_rgba(INK), font=font)
        d.text((x, 928), info["hex"].upper(), fill=_rgba("#5b6675"), font=small)
        x += 215
    d.text((80, 1190), "Clear space: keep at least one ring's width of empty space on every side of the mark. "
           "Smallest size: 16 px (favicon), 24 px elsewhere.", fill=_rgba("#5b6675"), font=small)
    d.text((80, 1240), "Wordmark: Inter SemiBold, navy, outlined. Built by source/build_brand.py; "
           "regenerate rather than edit the PNGs.", fill=_rgba("#5b6675"), font=small)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(path, optimize=True)


if __name__ == "__main__":
    files = build()
    for f in files:
        print(f.relative_to(ROOT))
