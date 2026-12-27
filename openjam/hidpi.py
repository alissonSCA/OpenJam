"""Desenho na resolução do monitor, com bordas suaves.

Todas as telas do OpenJam desenham em 1280 × 720 unidades. Antes, esse desenho era esticado para
o monitor e o texto ficava borrado. `install(k)` troca as poucas funções do pygame que o OpenJam
usa por versões que recebem as mesmas unidades e pintam `k` vezes maior: as letras saem na
resolução do monitor, e círculos e cantos arredondados ganham suavização. As telas não mudam.

  canvas = install(1.5)     # superfície de 1280 × 720 unidades (1920 × 1080 pontos)
  uninstall()               # volta ao pygame puro (testes)

`OPENJAM_HIDPI=0` desliga (computador muito lento ou problema na placa de vídeo).
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

import pygame

_Surface = pygame.Surface
_Font = pygame.font.Font
_draw = {n: getattr(pygame.draw, n) for n in ("rect", "circle", "line", "lines", "polygon", "arc", "ellipse",
                                              "aaline", "aalines")}
_smoothscale = pygame.transform.smoothscale
_flip, _update = pygame.display.flip, pygame.display.update
_get_surface = pygame.display.get_surface
_get_pos = pygame.mouse.get_pos
_event_get, _event_poll = pygame.event.get, pygame.event.poll

K = 1.0
_canvas: Optional["HiSurface"] = None
_on = False


def enabled() -> bool:
    return os.environ.get("OPENJAM_HIDPI", "1") != "0"


def scale_for(desktop: tuple[int, int], w: int = 1280, h: int = 720) -> float:
    """Quantos pontos por unidade: os do monitor, entre 1 e 2 (acima disso a placa amplia)."""
    return max(1.0, min(2.0, desktop[0] / w, desktop[1] / h))


def _p(v) -> int:
    return int(round(v * K))


def _rect(r) -> pygame.Rect:
    """Retângulo em pontos: arredonda as BORDAS, para vizinhos continuarem encostados."""
    r = r if isinstance(r, pygame.Rect) else pygame.Rect(r) if not _is_float(r) else r
    if isinstance(r, pygame.Rect):
        x, y, w, h = r.x, r.y, r.w, r.h
    else:
        x, y, w, h = _flat(r)
    x0, y0 = _p(x), _p(y)
    return pygame.Rect(x0, y0, max(_p(x + w) - x0, 1 if w > 0 else 0), max(_p(y + h) - y0, 1 if h > 0 else 0))


def _flat(r):
    return (r[0], r[1], r[2], r[3]) if len(r) == 4 else (*r[0], *r[1])


def _is_float(r) -> bool:
    try:
        return any(isinstance(v, float) for v in _flat(r))
    except (TypeError, IndexError):
        return False


class HiSurface(_Surface):
    """Superfície medida em unidades e guardada em pontos. O tamanho em unidades sai do tamanho
    real, então cópias, recortes e conversões continuam certos."""

    def __init__(self, size, flags=0, *a):
        w, h = size
        super().__init__((max(_p(w), 1 if w > 0 else 0), max(_p(h), 1 if h > 0 else 0)), flags, *a)

    # ---- medidas em unidades
    def get_width(self):
        return int(round(super().get_width() / K))

    def get_height(self):
        return int(round(super().get_height() / K))

    def get_size(self):
        return self.get_width(), self.get_height()

    def get_rect(self, **kw):
        r = pygame.Rect((0, 0), self.get_size())
        for k, v in kw.items():
            setattr(r, k, v)
        return r

    def points(self) -> tuple[int, int]:
        """O tamanho real, em pontos."""
        return super().get_size()

    # ---- pintura
    def fill(self, color, rect=None, special_flags=0):
        super().fill(color, None if rect is None else _rect(rect), special_flags)
        return pygame.Rect(rect) if rect is not None else self.get_rect()

    def blit(self, source, dest, area=None, special_flags=0):
        x, y = (dest.x, dest.y) if isinstance(dest, pygame.Rect) else (dest[0], dest[1])
        w, h = source.get_size()
        if not isinstance(source, HiSurface):                 # imagem de fora: 1 ponto = 1 unidade
            source = pygame.transform.smoothscale(source, (w, h)) if K != 1 else source
        super().blit(source, (_p(x), _p(y)), None if area is None else _rect(area), special_flags)
        return pygame.Rect(int(x), int(y), w, h)

    def set_clip(self, rect=None):
        super().set_clip(None if rect is None else _rect(rect))

    def get_clip(self):
        r = super().get_clip()
        if (r.x, r.y, r.w, r.h) == (0, 0, *self.points()):
            return self.get_rect()
        x0, y0 = round(r.x / K), round(r.y / K)
        return pygame.Rect(x0, y0, round(r.right / K) - x0, round(r.bottom / K) - y0)

    def subsurface(self, *rect):
        r = _rect(rect[0] if len(rect) == 1 else rect)
        return super().subsurface(r.clip((0, 0, *self.points())))


def _wrap(s: _Surface) -> HiSurface:
    """Uma superfície já em pontos como HiSurface."""
    out = HiSurface.__new__(HiSurface)
    _Surface.__init__(out, _Surface.get_size(s), pygame.SRCALPHA)
    _Surface.blit(out, s, (0, 0))
    return out


class HiFont(_Font):
    def __init__(self, name=None, size=20):
        super().__init__(name, max(1, int(round(size * K))))
        self._cache: dict = {}

    def render(self, text, antialias, color, background=None):
        key = (text, tuple(color) if not isinstance(color, str) else color,
               None if background is None else tuple(background))
        s = self._cache.get(key)
        if s is None:
            if len(self._cache) > 400:
                self._cache.clear()
            s = self._cache[key] = _wrap(super().render(text, True, color, background))
        return s

    def size(self, text):
        w, h = super().size(text)
        return int(round(w / K)), int(round(h / K))

    def get_height(self):
        return int(round(super().get_height() / K))

    def get_linesize(self):
        return int(round(super().get_linesize() / K))

    def get_ascent(self):
        return int(round(super().get_ascent() / K))


# --------------------------------------------------------------- formas suaves
SS = 4                                    # desenha 4× maior e reduz: borda suave


@lru_cache(maxsize=3000)
def _disc(r: int, w: int, color: tuple) -> _Surface:
    """Disco (w = 0) ou anel de raio `r` e espessura `w`, em pontos."""
    d = 2 * r
    big = _Surface((d * SS, d * SS), pygame.SRCALPHA)
    big.fill((*color, 0))
    _draw["circle"](big, (*color, 255), (r * SS, r * SS), r * SS)
    if w and w < r:
        _draw["circle"](big, (*color, 0), (r * SS, r * SS), (r - w) * SS)
    return _smoothscale(big, (d, d))


def _solid(color) -> Optional[tuple]:
    """(r, g, b) se a cor é opaca; None se tem transparência."""
    c = pygame.Color(color) if isinstance(color, (str, int)) else color
    if len(c) == 4 and c[3] < 255:
        return None
    return int(c[0]), int(c[1]), int(c[2])


def _w(width) -> int:
    return 0 if not width else max(1, _p(width))


def rect(s, color, r, width=0, border_radius=-1, *corners, **kw):
    if not isinstance(s, HiSurface):
        return _draw["rect"](s, color, r, width, border_radius, *corners, **kw)
    R = _rect(r)
    w, rad = _w(width), min(_p(max(border_radius, 0)), R.w // 2, R.h // 2)
    c = _solid(color)
    if corners or kw or c is None or rad < 2 or rad > 200:
        most = min(R.w, R.h) // 2                 # canto maior que meio lado deforma o desenho
        kw = {k: min(_p(v), most) if v > 0 else v for k, v in kw.items()}
        _draw["rect"](s, color, R, w, rad if border_radius > 0 else -1,
                      *[min(_p(v), most) if v > 0 else v for v in corners], **kw)
        return pygame.Rect(r)
    fill, blit, d = super(HiSurface, s).fill, super(HiSurface, s).blit, _disc(rad, w, c)
    x0, y0, x1, y1 = R.x, R.y, R.right, R.bottom
    for x, y, ax, ay in ((x0, y0, 0, 0), (x1 - rad, y0, rad, 0), (x0, y1 - rad, 0, rad), (x1 - rad, y1 - rad, rad, rad)):
        blit(d, (x, y), (ax, ay, rad, rad))
    if w:
        for b in ((x0 + rad, y0, R.w - 2 * rad, w), (x0 + rad, y1 - w, R.w - 2 * rad, w),
                  (x0, y0 + rad, w, R.h - 2 * rad), (x1 - w, y0 + rad, w, R.h - 2 * rad)):
            fill(c, b)
    else:
        fill(c, (x0 + rad, y0, R.w - 2 * rad, R.h))
        fill(c, (x0, y0 + rad, rad, R.h - 2 * rad))
        fill(c, (x1 - rad, y0 + rad, rad, R.h - 2 * rad))
    return pygame.Rect(r)


def circle(s, color, center, radius, width=0, *a, **kw):
    if not isinstance(s, HiSurface):
        return _draw["circle"](s, color, center, radius, width, *a, **kw)
    x, y, rp = _p(center[0]), _p(center[1]), max(1, _p(radius))
    c = _solid(color)
    if a or kw or c is None or rp > 200:
        _draw["circle"](s, color, (x, y), rp, _w(width), *a, **kw)
    else:
        super(HiSurface, s).blit(_disc(rp, _w(width), c), (x - rp, y - rp))
    return pygame.Rect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)


def _pts(points):
    return [(p[0] * K, p[1] * K) for p in points]


def line(s, color, a, b, width=1):
    if not isinstance(s, HiSurface):
        return _draw["line"](s, color, a, b, width)
    w = _w(width)
    if w and _solid(color) is not None and (a[0] == b[0] or a[1] == b[1]):     # reta: retângulo nítido
        x0, x1 = sorted((_p(a[0]), _p(b[0])))
        y0, y1 = sorted((_p(a[1]), _p(b[1])))
        h = w // 2
        r = (x0 - h, y0, w, y1 - y0 + 1) if a[0] == b[0] else (x0, y0 - h, x1 - x0 + 1, w)
        super(HiSurface, s).fill(_solid(color), r)
    else:
        pa, pb = _pts((a, b))
        _draw["line"](s, color, pa, pb, w)
        if w == 1 and not s.get_flags() & pygame.SRCALPHA:
            _draw["aaline"](s, color, pa, pb)


def lines(s, color, closed, points, width=1):
    if not isinstance(s, HiSurface):
        return _draw["lines"](s, color, closed, points, width)
    ps, w = _pts(points), _w(width)
    _draw["lines"](s, color, closed, ps, w)
    c = _solid(color)
    if c and w > 2:                                       # emendas redondas
        d, h = _disc(max(1, w // 2), 0, c), max(1, w // 2)
        for x, y in ps:
            super(HiSurface, s).blit(d, (round(x) - h, round(y) - h))


def polygon(s, color, points, width=0):
    if not isinstance(s, HiSurface):
        return _draw["polygon"](s, color, points, width)
    ps = _pts(points)
    _draw["polygon"](s, color, ps, _w(width))
    if not width and _solid(color) and not s.get_flags() & pygame.SRCALPHA:
        _draw["aalines"](s, color, True, ps)


def arc(s, color, r, a0, a1, width=1):
    if not isinstance(s, HiSurface):
        return _draw["arc"](s, color, r, a0, a1, width)
    _draw["arc"](s, color, _rect(r), a0, a1, _w(width))


def ellipse(s, color, r, width=0):
    if not isinstance(s, HiSurface):
        return _draw["ellipse"](s, color, r, width)
    _draw["ellipse"](s, color, _rect(r), _w(width))


def smoothscale(s, size, *dest):
    if dest:
        return _smoothscale(s, size, *dest)
    w, h = max(1, _p(size[0])), max(1, _p(size[1]))
    if _Surface.get_bitsize(s) < 24:
        s = s.convert_alpha() if _get_surface() else s.convert(32)
    return _wrap(_smoothscale(s, (w, h)))


# -------------------------------------------------------------- janela e mouse
def _to_units(pos):
    d = _get_surface()
    if d is None:
        return pos
    w, h = _Surface.get_size(d)
    return int(pos[0] * _canvas.get_width() / w), int(pos[1] * _canvas.get_height() / h)


def _event(ev):
    if ev.type not in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) or _canvas is None:
        return ev
    d = dict(ev.dict)
    d["pos"] = _to_units(d["pos"])
    if "rel" in d:
        d["rel"] = _to_units(d["rel"])
    return pygame.event.Event(ev.type, d)


def flip():
    d = _get_surface()
    if d is not None and _canvas is not None:
        if _Surface.get_size(d) == _canvas.points():
            d.blit(_canvas, (0, 0))
        else:
            _smoothscale(_canvas, _Surface.get_size(d), d) if d.get_bitsize() == _canvas.get_bitsize() else \
                d.blit(_smoothscale(_canvas, _Surface.get_size(d)), (0, 0))
    _flip()


def install(k: float, size=(1280, 720)) -> HiSurface:
    """Liga o desenho em alta resolução e devolve a tela (em unidades)."""
    global K, _canvas, _on
    if _on and k == K and _canvas is not None:
        return _canvas
    K = float(k)
    _disc.cache_clear()
    pygame.Surface, pygame.font.Font = HiSurface, HiFont
    for name in ("rect", "circle", "line", "lines", "polygon", "arc", "ellipse"):
        setattr(pygame.draw, name, globals()[name])
    pygame.transform.smoothscale = smoothscale
    pygame.display.flip, pygame.display.update = flip, lambda *a: flip()
    pygame.display.get_surface = lambda: _canvas if _get_surface() is not None else None
    pygame.mouse.get_pos = lambda: _to_units(_get_pos())
    pygame.event.get = lambda *a, **kw: [_event(e) for e in _event_get(*a, **kw)]
    pygame.event.poll = lambda: _event(_event_poll())
    _canvas = HiSurface(size, 0, 32)
    _on = True
    return _canvas


def uninstall() -> None:
    global K, _canvas, _on
    K, _canvas, _on = 1.0, None, False
    pygame.Surface, pygame.font.Font = _Surface, _Font
    for name in ("rect", "circle", "line", "lines", "polygon", "arc", "ellipse"):
        setattr(pygame.draw, name, _draw[name])
    pygame.transform.smoothscale = _smoothscale
    pygame.display.flip, pygame.display.update = _flip, _update
    pygame.display.get_surface, pygame.mouse.get_pos = _get_surface, _get_pos
    pygame.event.get, pygame.event.poll = _event_get, _event_poll
