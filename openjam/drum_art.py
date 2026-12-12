"""Desenho da bateria em SVG (feito aqui, sem direitos de terceiros) → PNGs do app.

Cada peça é uma CAMADA do kit inteiro (mesma tela, fundo transparente), em vista de
frente: o painel do app empilha as camadas e acende só a peça tocada. Os ícones das pistas
são as mesmas peças, sem a estante, recortadas.

As PNGs ficam em `openjam/assets/bateria/` (vêm com o programa). Para refazê-las depois de
mudar o desenho:  python -m openjam.drum_art   (precisa do resvg-py, já nas dependências).

As cores das peças são as das pistas (drums.LANE_COLOR), para a pista e o kit "conversarem".
"""
from __future__ import annotations

import os

W, H = 600, 440
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "bateria")

# ordem de desenho (de trás para a frente)
LAYERS = ["conducao", "ataque", "surdo", "tom1", "tom2", "bumbo", "caixa", "chimbal"]


def _hex(c, k=1.0):
    r, g, b = (max(0, min(255, int(v * k))) for v in c)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _grad(gid, col, vertical=False):
    """Casco brilhante: escuro nas bordas, claro no meio (cilindro)."""
    x2, y2 = ("0", "1") if vertical else ("1", "0")
    return (f'<linearGradient id="{gid}" x1="0" y1="0" x2="{x2}" y2="{y2}">'
            f'<stop offset="0" stop-color="{_hex(col, 0.45)}"/>'
            f'<stop offset="0.35" stop-color="{_hex(col, 1.0)}"/>'
            f'<stop offset="0.5" stop-color="{_hex(_mix(col, (255, 255, 255), 0.45))}"/>'
            f'<stop offset="0.65" stop-color="{_hex(col, 0.95)}"/>'
            f'<stop offset="1" stop-color="{_hex(col, 0.4)}"/></linearGradient>')


CHROME = "#c9ced8"
CHROME_D = "#7d8594"
HEAD = "#eef0f4"


def _drum(lid, col, cx, top, w, h, head_h, lugs=4, legs=False, stand=False):
    """Tambor visto de frente (um pouco de cima): pele elíptica + casco + aros."""
    g = f"g_{lid}"
    x0 = cx - w / 2
    out = [f"<defs>{_grad(g, col)}</defs>"]
    if legs:                          # surdo: 3 pés
        for dx, ex in ((-0.42, -0.62), (0.42, 0.62), (0.0, 0.05)):
            out.append(f'<line x1="{cx + dx * w}" y1="{top + h * 0.55}" x2="{cx + ex * w}" '
                       f'y2="{top + h + 70}" stroke="{CHROME_D}" stroke-width="5" stroke-linecap="round"/>')
    if stand:                         # caixa: tripé
        base = top + h + 95
        out.append(f'<line x1="{cx}" y1="{top + h}" x2="{cx}" y2="{base - 30}" stroke="{CHROME_D}" stroke-width="6"/>')
        for ex in (-0.5, 0.5, 0.05):
            out.append(f'<line x1="{cx}" y1="{base - 30}" x2="{cx + ex * w}" y2="{base}" '
                       f'stroke="{CHROME_D}" stroke-width="5" stroke-linecap="round"/>')
    # casco
    out.append(f'<path d="M{x0},{top} L{x0},{top + h} A{w / 2},{head_h / 2} 0 0 0 {x0 + w},{top + h} '
               f'L{x0 + w},{top} Z" fill="url(#{g})" stroke="{_hex(col, 0.3)}" stroke-width="2"/>')
    # canoas (afinadores)
    for k in range(lugs):
        lx = x0 + w * (k + 0.5) / lugs
        out.append(f'<rect x="{lx - 4}" y="{top + h * 0.3}" width="8" height="{h * 0.4}" rx="3" '
                   f'fill="{CHROME}" stroke="{CHROME_D}" stroke-width="1"/>')
    # aro de baixo
    out.append(f'<path d="M{x0},{top + h} A{w / 2},{head_h / 2} 0 0 0 {x0 + w},{top + h}" '
               f'fill="none" stroke="{CHROME}" stroke-width="5"/>')
    # pele de cima + aro
    out.append(f'<ellipse cx="{cx}" cy="{top}" rx="{w / 2}" ry="{head_h / 2}" fill="{HEAD}" '
               f'stroke="{CHROME}" stroke-width="5"/>')
    out.append(f'<ellipse cx="{cx}" cy="{top}" rx="{w / 2 - 9}" ry="{head_h / 2 - 3}" fill="none" '
               f'stroke="#d9dde5" stroke-width="2"/>')
    return "".join(out)


def _cymbal(lid, col, cx, cy, w, tilt, stand_to=None, hh=False, flat=0.085):
    """Prato: elipse dourada (puxada para a cor da pista), cúpula no meio, estante."""
    gold = (214, 170, 70)
    c = _mix(gold, col, 0.45)
    g = f"c_{lid}"
    out = [f'<defs><radialGradient id="{g}" cx="0.5" cy="0.45" r="0.6">'
           f'<stop offset="0" stop-color="{_hex(_mix(c, (255, 255, 255), 0.5))}"/>'
           f'<stop offset="0.25" stop-color="{_hex(c)}"/>'
           f'<stop offset="0.85" stop-color="{_hex(c, 0.75)}"/>'
           f'<stop offset="1" stop-color="{_hex(c, 0.5)}"/></radialGradient></defs>']
    if stand_to is not None:
        out.append(f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{stand_to}" stroke="{CHROME_D}" '
                   f'stroke-width="5"/>')
        for ex in (-28, 28):
            out.append(f'<line x1="{cx}" y1="{stand_to - 26}" x2="{cx + ex}" y2="{stand_to}" '
                       f'stroke="{CHROME_D}" stroke-width="4" stroke-linecap="round"/>')
    out.append(f'<g transform="rotate({tilt} {cx} {cy})">')
    gap = 9 * flat / 0.085
    layers = [(cy, 1.0)] if not hh else [(cy + gap, 1.0), (cy, 1.0)]
    for yy, _k in layers:
        out.append(f'<ellipse cx="{cx}" cy="{yy}" rx="{w / 2}" ry="{w * flat}" fill="url(#{g})" '
                   f'stroke="{_hex(c, 0.45)}" stroke-width="2"/>')
        out.append(f'<ellipse cx="{cx}" cy="{yy - 2}" rx="{w * 0.12}" ry="{w * flat * 0.47}" '
                   f'fill="{_hex(_mix(c, (255, 255, 255), 0.35))}" stroke="{_hex(c, 0.5)}" stroke-width="1.5"/>')
        for k in (0.32, 0.4):         # sulcos
            out.append(f'<ellipse cx="{cx}" cy="{yy}" rx="{w * k}" ry="{w * k * flat * 2.35}" fill="none" '
                       f'stroke="{_hex(c, 0.65)}" stroke-width="1" opacity="0.7"/>')
    out.append("</g>")
    return "".join(out)


def piece_svg(lane: str, colors: dict, stand: bool = True) -> str:
    """Uma camada (W×H) com a peça no lugar dela no kit."""
    col = colors[lane]
    if lane == "bumbo":
        cx, cy, r = 300, 312, 100
        body = (f'<defs>{_grad("g_bumbo", col)}</defs>'
                f'<line x1="{cx - 70}" y1="{cy + 60}" x2="{cx - 112}" y2="{cy + 112}" stroke="{CHROME_D}" stroke-width="5" stroke-linecap="round"/>'
                f'<line x1="{cx + 70}" y1="{cy + 60}" x2="{cx + 112}" y2="{cy + 112}" stroke="{CHROME_D}" stroke-width="5" stroke-linecap="round"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r + 9}" fill="{_hex(col, 0.55)}"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r + 9}" fill="none" stroke="{CHROME}" stroke-width="7"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r - 3}" fill="#1d2030"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r - 3}" fill="none" stroke="url(#g_bumbo)" stroke-width="16"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r * 0.42}" fill="none" stroke="{_hex(col, 0.9)}" stroke-width="5"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r * 0.16}" fill="{_hex(col)}"/>')
        for k in range(8):
            import math
            a = k * math.pi / 4 + math.pi / 8
            x, y = cx + (r + 9) * math.cos(a), cy + (r + 9) * math.sin(a)
            body += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{CHROME}" stroke="{CHROME_D}"/>'
        return body
    if lane == "tom1":
        post = f'<line x1="300" y1="230" x2="262" y2="200" stroke="{CHROME_D}" stroke-width="6"/>' if stand else ""
        return post + _drum("tom1", col, 248, 150, 96, 58, 34, lugs=4)
    if lane == "tom2":
        post = f'<line x1="300" y1="230" x2="346" y2="204" stroke="{CHROME_D}" stroke-width="6"/>' if stand else ""
        return post + _drum("tom2", col, 358, 152, 108, 64, 38, lugs=4)
    if lane == "surdo":
        return _drum("surdo", col, 478, 250, 124, 110, 46, lugs=5, legs=stand)
    if lane == "caixa":
        return _drum("caixa", col, 140, 262, 124, 44, 44, lugs=5, stand=stand)
    # ícone (sem estante): o prato um pouco mais "de cima", para não virar um risco
    flat = 0.085 if stand else 0.17
    if lane == "chimbal":
        return _cymbal("chimbal", col, 62, 196, 124, -4 if stand else 0,
                       stand_to=430 if stand else 262, hh=True, flat=flat)
    if lane == "ataque":
        return _cymbal("ataque", col, 150, 82, 176, -12 if stand else 0,
                       stand_to=430 if stand else 150, flat=flat)
    if lane == "conducao":
        return _cymbal("conducao", col, 478, 112, 196, 10 if stand else 0,
                       stand_to=430 if stand else 180, flat=flat)
    raise ValueError(lane)


def svg_doc(inner: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}">{inner}</svg>')


def build_assets(outdir: str = ASSETS, scale: float = 2.0) -> list[str]:
    """Gera kit_<peça>.png (camadas) e icone_<peça>.png (sem estante, recortado)."""
    import io

    import resvg_py
    from .drums import LANE_COLOR
    os.makedirs(outdir, exist_ok=True)
    out = []
    for lane in LAYERS:
        for kind, stand in (("kit", True), ("icone", False)):
            svg = svg_doc(piece_svg(lane, LANE_COLOR, stand))
            png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(W * scale),
                                              height=int(H * scale)))
            if kind == "icone":
                png = _crop_png(png)
            p = os.path.join(outdir, f"{kind}_{lane}.png")
            with open(p, "wb") as f:
                f.write(png)
            out.append(p)
            if kind == "kit":
                with open(os.path.join(outdir, f"{lane}.svg"), "w", encoding="utf-8") as f:
                    f.write(svg)
    return out


def _crop_png(png: bytes) -> bytes:
    """Recorta a área com desenho (alfa > 0) e deixa quadrada, com uma margem."""
    import io
    import os as _os
    _os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    surf = pygame.image.load(io.BytesIO(png), "x.png")
    r = surf.get_bounding_rect(min_alpha=8)
    side = int(max(r.width, r.height) * 1.08)
    sq = pygame.Surface((side, side), pygame.SRCALPHA)
    sq.blit(surf, ((side - r.width) // 2 - r.left, (side - r.height) // 2 - r.top))
    buf = io.BytesIO()
    pygame.image.save(sq, buf, "x.png")
    return buf.getvalue()


if __name__ == "__main__":
    for p in build_assets():
        print(p)
