"""Avatares montados por partes (estilo Kahoot/Duolingo), desenhados pelo próprio OpenJam.

Cada parte é um ITEM de uma categoria (cabelo, olhos, boca, rosto, óculos, chapéu,
instrumento), descrito num `avatar.toml` como formas simples numa caixa de 0 a 100 —
círculo, elipse, retângulo, polígono, linha, arco — ou como uma imagem PNG do mesmo tamanho.
Cores podem ser fixas ("#ff3366") ou ligadas às escolhas do aluno: "$pele", "$cabelo",
"$camiseta" (e "$pele_sombra", um tom mais escuro da pele).

Os itens vêm em PACOTES:
  * `openjam/assets/avatar/avatar.toml` — os itens que vêm com o programa;
  * pacotes instalados (um .zip com `avatar.toml` + PNGs) em
    ~/.local/share/openjam/avatar_itens/<id>/ — ex.: um pacote de Natal.

Um pacote (ou item) pode ter `periodo = { de = "12-01", ate = "01-06" }`: fora do período o
item não aparece para escolher, mas quem já está usando continua com ele.

O avatar do aluno é um dicionário guardado no perfil:
  {"fundo": 3, "pele": 1, "camiseta": 0, "cor_cabelo": 2,
   "cabelo": "base/curto", "olhos": "base/normais", "boca": "base/sorriso",
   "rosto": None, "oculos": None, "chapeu": "natal/gorro-noel", "instrumento": "base/guitarra"}
"""
from __future__ import annotations

import datetime
import json
import os
import random
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Optional
from .i18n import tt

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10
    import tomli as tomllib          # type: ignore

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "avatar")
MANIFEST = "avatar.toml"

# categorias de itens, na ordem do editor; as "opcionais" aceitam "nenhum"
CATEGORIES = [("cabelo", "Cabelo", True), ("olhos", "Olhos", False), ("boca", "Boca", False),
              ("rosto", "Rosto", True), ("oculos", "Óculos", True), ("chapeu", "Chapéu", True),
              ("instrumento", "Instrumento", True)]
CATEGORY_IDS = [c[0] for c in CATEGORIES]
# ordem de desenho (de trás para a frente); "atras" de cada item vem antes da cabeça
LAYERS = ["rosto", "olhos", "boca", "cabelo", "oculos", "chapeu", "instrumento"]

# paletas (índices guardados no avatar)
SKIN = [("#f9dcc4", "Clara"), ("#f1c27d", "Média clara"), ("#e0ac69", "Média"),
        ("#c68642", "Morena"), ("#8d5524", "Escura"), ("#5c3a21", "Retinta"),
        ("#9be37a", "Alienígena"), ("#8fd3ff", "Azul")]
HAIR = [("#2b2420", "Preto"), ("#6b4226", "Castanho"), ("#e8c15a", "Loiro"),
        ("#c4532b", "Ruivo"), ("#b9b9c0", "Grisalho"), ("#3d7bff", "Azul"),
        ("#ff6fb5", "Rosa"), ("#3ccf7a", "Verde"), ("#9b5cff", "Roxo")]
SHIRT = [("#5aaaff", "Azul"), ("#ff6eaa", "Rosa"), ("#fad250", "Amarelo"),
         ("#5adc78", "Verde"), ("#9678ff", "Roxo"), ("#ff8c5a", "Laranja"),
         ("#2b2d3a", "Preta"), ("#f0f0f5", "Branca")]
BACKGROUND = [("#2d5bd7", "Azul"), ("#d7435b", "Vermelho"), ("#f0b429", "Amarelo"),
              ("#2fae6a", "Verde"), ("#8a4fe0", "Roxo"), ("#e0703a", "Laranja"),
              ("#27a3b8", "Turquesa"), ("#3a3f55", "Grafite"), ("#ff8fc2", "Rosa")]
PALETTES = {"fundo": BACKGROUND, "pele": SKIN, "camiseta": SHIRT, "cor_cabelo": HAIR}


class AvatarError(ValueError):
    pass


@dataclass
class Item:
    id: str                       # "pacote/item"
    category: str
    name: str
    shapes: list = field(default_factory=list)
    back: list = field(default_factory=list)     # formas atrás da cabeça (cabelo comprido)
    image: Optional[str] = None                  # PNG (caminho completo)
    period: Optional[tuple[str, str]] = None     # ("12-01", "01-06")
    pack: str = "base"
    pack_name: str = ""
    fun: bool = False
    box: Optional[tuple] = None                  # onde a imagem vai: (x, y, w, h) na caixa 0–100
    sticker: bool = False                        # "adesivo": por cima do recorte redondo

    def available(self, today: Optional[datetime.date] = None) -> bool:
        if not self.period:
            return True
        today = today or datetime.date.today()
        md = today.strftime("%m-%d")
        a, b = self.period
        return a <= md <= b if a <= b else (md >= a or md <= b)    # pode virar o ano

    @property
    def season_label(self) -> str:
        if not self.period:
            return ""
        d, m = self.period[1][3:], self.period[1][:2]
        return tt("{0} · até {1}/{2}", tt(self.pack_name), d, m)


# ----------------------------------------------------------------- catálogo
def packs_dir() -> str:
    from .store import data_dir
    return os.path.join(data_dir(), "avatar_itens")


_PERIOD = re.compile(r"^\d\d-\d\d$")


def _period(raw, where: str) -> Optional[tuple[str, str]]:
    if raw is None:
        return None
    try:
        a, b = str(raw["de"]), str(raw["ate"])
    except (KeyError, TypeError):
        raise AvatarError(tt("{0}: periodo = {{ de = \"12-01\", ate = \"01-06\" }}", where))
    if not (_PERIOD.match(a) and _PERIOD.match(b)):
        raise AvatarError(tt("{0}: datas do período no formato MM-DD (ex.: \"12-01\")", where))
    return a, b


SHAPE_KEYS = {"circulo": ("x", "y", "r"), "elipse": ("x", "y", "w", "h"),
              "retangulo": ("x", "y", "w", "h"), "poligono": ("pontos",),
              "linha": ("pontos",), "arco": ("x", "y", "w", "h", "de", "ate")}


def _check_shapes(shapes, where: str) -> list:
    if not isinstance(shapes, list):
        raise AvatarError(tt("{0}: formas deve ser uma lista", where))
    for sh in shapes:
        kind = sh.get("tipo") if isinstance(sh, dict) else None
        if kind not in SHAPE_KEYS:
            raise AvatarError(tt("{0}: forma com tipo desconhecido ({1}); use ", where, kind)
                              + ", ".join(SHAPE_KEYS))
        for k in SHAPE_KEYS[kind]:
            if k not in sh:
                raise AvatarError(tt("{0}: {1} precisa de {2}", where, kind, k))
        _color(sh.get("cor", "#000000"), {}, where)
    return shapes


def load_pack(folder: str) -> list[Item]:
    path = os.path.join(folder, MANIFEST)
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise AvatarError(f"{MANIFEST}: {e}")
    pid = re.sub(r"[^a-z0-9-]", "", str(data.get("id", "")).lower())
    if not pid:
        raise AvatarError(tt("o pacote precisa de um id (letras minúsculas, números e -)"))
    pname = str(data.get("nome", pid))
    pperiod = _period(data.get("periodo"), "pacote")
    items = []
    for i, raw in enumerate(data.get("item", []), 1):
        where = f"item {i}"
        cat = raw.get("categoria")
        if cat not in CATEGORY_IDS:
            raise AvatarError(tt("{0}: categoria deve ser {1}", where, ', '.join(CATEGORY_IDS)))
        iid = re.sub(r"[^a-z0-9-]", "", str(raw.get("id", "")).lower())
        if not iid:
            raise AvatarError(tt("{0}: falta o id", where))
        image = None
        if raw.get("imagem"):
            rel = os.path.normpath(str(raw["imagem"]))
            if os.path.isabs(rel) or rel.startswith("..") or not rel.lower().endswith(".png"):
                raise AvatarError(tt("{0}: imagem deve ser um .png dentro do pacote", where))
            image = os.path.join(folder, rel)
            if not os.path.exists(image):
                raise AvatarError(tt("{0}: não encontrei {1}", where, raw['imagem']))
        box = None
        if raw.get("caixa") is not None:
            c = raw["caixa"]
            try:
                box = tuple(float(c[k]) for k in ("x", "y", "w", "h"))
            except (KeyError, TypeError, ValueError):
                raise AvatarError(tt("{0}: caixa = {{ x = 60, y = 60, w = 40, h = 40 }}", where))
            if not (-20 <= box[0] <= 120 and -20 <= box[1] <= 120 and 0 < box[2] <= 140
                    and 0 < box[3] <= 140):
                raise AvatarError(tt("{0}: caixa fora da área do avatar (0 a 100)", where))
        items.append(Item(f"{pid}/{iid}", cat, str(raw.get("nome", iid)),
                          _check_shapes(raw.get("formas", []), where),
                          _check_shapes(raw.get("atras", []), where), image,
                          _period(raw.get("periodo"), where) or pperiod, pid, pname,
                          bool(raw.get("divertido", False)), box=box,
                          sticker=bool(raw.get("selo", False))))
    if not items:
        raise AvatarError(tt("o pacote não tem nenhum [[item]]"))
    return items


class Catalog:
    def __init__(self, extra_dirs: Optional[list[str]] = None):
        self.items: dict[str, Item] = {}
        self.errors: list[str] = []
        dirs = [ASSETS]
        root = packs_dir()
        if os.path.isdir(root):
            dirs += sorted(os.path.join(root, d) for d in os.listdir(root)
                           if os.path.isdir(os.path.join(root, d)))
        for d in dirs + list(extra_dirs or []):
            try:
                for it in load_pack(d):
                    self.items[it.id] = it
            except AvatarError as e:
                self.errors.append(f"{os.path.basename(d)}: {e}")

    def options(self, category: str, today: Optional[datetime.date] = None,
                keep: Optional[str] = None) -> list[Optional[str]]:
        """Itens que dá para escolher nesta categoria (None = nenhum, se opcional). O item
        `keep` (o que o aluno já usa) fica na lista mesmo fora do período."""
        optional = dict((c, o) for c, _n, o in CATEGORIES)[category]
        out: list[Optional[str]] = [None] if optional else []
        out += [i.id for i in self.items.values() if i.category == category
                and (i.available(today) or i.id == keep)]
        return out

    def get(self, item_id: Optional[str]) -> Optional[Item]:
        return self.items.get(item_id) if item_id else None

    def seasonal(self, today: Optional[datetime.date] = None) -> list[Item]:
        return [i for i in self.items.values() if i.period and i.available(today)]


_catalog: Optional[Catalog] = None


def catalog(reload: bool = False) -> Catalog:
    global _catalog
    if _catalog is None or reload:
        _catalog = Catalog()
        _cache.clear()
    return _catalog


def install_pack(zip_path: str) -> tuple[str, int]:
    """Instala um pacote de itens (.zip com avatar.toml + PNGs). Devolve (nome, nº de itens).
    Só entram avatar.toml e .png; nada sai da pasta do pacote."""
    tmp = tempfile.mkdtemp(prefix="openjam-avatar-")
    try:
        try:
            z = zipfile.ZipFile(zip_path)
        except (OSError, zipfile.BadZipFile):
            raise AvatarError(tt("o arquivo não é um .zip válido"))
        with z:
            names = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == MANIFEST
                     and n.count("/") <= 1]
            if not names:
                raise AvatarError(tt("este zip não é um pacote de itens de avatar (falta "
                                      "{0})", MANIFEST))
            prefix = min(names, key=lambda n: n.count("/"))[:-len(MANIFEST)]
            infos = [i for i in z.infolist() if not i.is_dir() and i.filename.startswith(prefix)]
            if len(infos) > 300 or sum(i.file_size for i in infos) > 50 * 1024 * 1024:
                raise AvatarError(tt("pacote grande demais (máx. 300 arquivos, 50 MB)"))
            root = os.path.realpath(tmp)
            for info in infos:
                rel = info.filename[len(prefix):]
                if not (rel == MANIFEST or rel.lower().endswith(".png")):
                    continue
                if ".." in rel.split("/") or os.path.isabs(rel) or ":" in rel:
                    raise AvatarError(tt("caminho perigoso no zip: {0}", info.filename))
                target = os.path.realpath(os.path.join(root, rel))
                if not target.startswith(root + os.sep):
                    raise AvatarError(tt("caminho perigoso no zip: {0}", info.filename))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
        items = load_pack(tmp)                       # valida antes de instalar
        pid, pname = items[0].pack, items[0].pack_name
        dest = os.path.join(packs_dir(), pid)
        if os.path.exists(dest):
            shutil.rmtree(dest)
        os.makedirs(packs_dir(), exist_ok=True)
        shutil.move(tmp, dest)
        tmp = None
        catalog(reload=True)
        return pname, len(items)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def is_pack_zip(path: str) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return any(n.rsplit("/", 1)[-1] == MANIFEST and n.count("/") <= 1
                       for n in z.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


# ------------------------------------------------------------ o avatar
def default_avatar() -> dict:
    return {"fundo": 0, "pele": 1, "camiseta": 0, "cor_cabelo": 1, "cabelo": "base/curto",
            "olhos": "base/normais", "boca": "base/sorriso", "rosto": None, "oculos": None,
            "chapeu": None, "instrumento": None, "traco": "openjam", "dicebear": {}}


TRACO_OPENJAM = ("openjam", "OpenJam")


def tracos() -> list[tuple[str, str]]:
    """Traços que este computador consegue desenhar: o do OpenJam e os do DiceBear
    (se dicebear-core, dicebear-styles e resvg-py estiverem instalados)."""
    from . import tracos as T
    return [TRACO_OPENJAM] + (list(T.STYLES) if T.available() else [])


def random_avatar(cat: Optional[Catalog] = None, rnd: Optional[random.Random] = None,
                  today: Optional[datetime.date] = None, fun_chance: float = 0.25,
                  traco: str = "openjam", keep: Optional[dict] = None) -> dict:
    """Avatar sorteado. `fun_chance`: chance de cada parte ser um item "divertido"
    (0 = só itens sóbrios; 1 = só divertidos, quando houver)."""
    cat = cat or catalog()
    rnd = rnd or random.Random()
    a = {k: rnd.randrange(len(p)) for k, p in PALETTES.items()}
    a["pele"] = rnd.randrange(6)                    # o sorteio fica nos tons humanos
    a["cor_cabelo"] = rnd.choice([0, 0, 1, 1, 2, 3, 4, rnd.randrange(len(HAIR))])
    chance_none = {"rosto": 0.6, "oculos": 0.65, "chapeu": 0.6, "instrumento": 0.4,
                   "cabelo": 0.1}
    for c in CATEGORY_IDS:
        opts = cat.options(c, today)
        real = [o for o in opts if o is not None]
        if None in opts and (not real or rnd.random() < chance_none.get(c, 0)):
            a[c] = None
            continue
        sober = [o for o in real if not cat.items[o].fun]
        fun = [o for o in real if cat.items[o].fun]
        pool = fun if fun and (not sober or rnd.random() < fun_chance) else sober
        a[c] = rnd.choice(pool) if pool else None
    a["traco"] = traco
    a["dicebear"] = dict((keep or {}).get("dicebear") or {})
    if traco != "openjam":
        from . import tracos as T
        a["dicebear"][traco] = T.random_choice(traco, rnd)
        if keep:      # sorteio num traço do DiceBear: as escolhas do traço OpenJam ficam
            for key in list(PALETTES) + CATEGORY_IDS:
                if key not in ("fundo", "instrumento") and key in keep:
                    a[key] = keep[key]
    return a


def normalize(a: Optional[dict]) -> dict:
    out = default_avatar()
    if isinstance(a, dict):
        out.update({k: v for k, v in a.items() if k in out})
    for k, p in PALETTES.items():
        if not isinstance(out[k], int) or not 0 <= out[k] < len(p):
            out[k] = 0
    if not isinstance(out.get("dicebear"), dict):
        out["dicebear"] = {}
    return out


# --------------------------------------------------------------- desenho
def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _color(c, tokens: dict, where: str = "") -> tuple:
    if isinstance(c, str) and c.startswith("$"):
        if not tokens:
            if c[1:] not in ("pele", "pele_sombra", "cabelo", "camiseta"):
                raise AvatarError(tt("{0}: cor {1} desconhecida ($pele, $pele_sombra, "
                                      "$cabelo, $camiseta)", where, c))
            return (0, 0, 0)
        return tokens.get(c[1:], (255, 0, 255))
    if isinstance(c, str) and re.match(r"^#[0-9a-fA-F]{6}$", c):
        return _hex(c)
    if isinstance(c, list) and len(c) in (3, 4):
        return tuple(int(x) for x in c)
    raise AvatarError(tt("{0}: cor inválida {1!r} (use \"#rrggbb\" ou $pele/$cabelo/$camiseta)", where, c))


def _draw_shapes(surf, shapes, k: float, tokens: dict):
    import math

    import pygame
    for sh in shapes:
        col = _color(sh.get("cor", "#000000"), tokens)
        w = int(round(sh.get("borda", 0) * k))
        kind = sh["tipo"]
        if kind == "circulo":
            pygame.draw.circle(surf, col, (sh["x"] * k, sh["y"] * k), sh["r"] * k, w)
        elif kind == "elipse":
            r = pygame.Rect(0, 0, sh["w"] * k, sh["h"] * k)
            r.center = (sh["x"] * k, sh["y"] * k)
            pygame.draw.ellipse(surf, col, r, w)
        elif kind == "retangulo":
            r = pygame.Rect(sh["x"] * k, sh["y"] * k, sh["w"] * k, sh["h"] * k)
            pygame.draw.rect(surf, col, r, w, border_radius=int(sh.get("raio", 0) * k))
        elif kind == "poligono":
            pygame.draw.polygon(surf, col, [(x * k, y * k) for x, y in sh["pontos"]], w)
        elif kind == "linha":
            lw = max(1, int(round(sh.get("largura", 2) * k)))
            pts = [(x * k, y * k) for x, y in sh["pontos"]]
            pygame.draw.lines(surf, col, False, pts, lw)
            for p in (pts[0], pts[-1]):                     # pontas arredondadas
                pygame.draw.circle(surf, col, p, lw / 2)
        elif kind == "arco":
            r = pygame.Rect(0, 0, sh["w"] * k, sh["h"] * k)
            r.center = (sh["x"] * k, sh["y"] * k)
            lw = max(1, int(round(sh.get("largura", 2) * k)))
            pygame.draw.arc(surf, col, r, math.radians(sh["de"]), math.radians(sh["ate"]), lw)


_cache: dict = {}
_images: dict = {}


def render(avatar: Optional[dict], size: int, cat: Optional[Catalog] = None,
           ring: Optional[tuple] = None):
    """Superfície redonda (size × size, com transparência) com o avatar."""
    import pygame
    a = normalize(avatar)
    key = (json.dumps(a, sort_keys=True), size, ring)
    if key in _cache:
        return _cache[key]
    cat = cat or catalog()
    ss = 2                                               # desenha em dobro e reduz (suaviza)
    S = size * ss
    k = S / 100.0
    traco = a.get("traco") or "openjam"
    if traco != "openjam":
        from . import tracos as T
        if T.available() and traco in T.NAMES:
            try:
                out = _render_dicebear(a, traco, S, k, cat, size, ring)
                _cache[key] = out
                return out
            except Exception as e:                    # traço com problema: cai no do OpenJam
                print(f"Aviso: avatar no traço {traco}:", e)
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    skin = _hex(SKIN[a["pele"]][0])
    tokens = {"pele": skin, "pele_sombra": tuple(int(c * 0.8) for c in skin),
              "cabelo": _hex(HAIR[a["cor_cabelo"]][0]),
              "camiseta": _hex(SHIRT[a["camiseta"]][0])}
    surf.fill(_hex(BACKGROUND[a["fundo"]][0]))
    items = {c: cat.get(a.get(c)) for c in CATEGORY_IDS}
    for c in LAYERS:                                     # partes de trás (cabelo comprido)
        if items.get(c) and items[c].back:
            _draw_shapes(surf, items[c].back, k, tokens)
    base = [  # ombros, pescoço, orelhas, cabeça
        {"tipo": "elipse", "x": 50, "y": 103, "w": 86, "h": 46, "cor": "$camiseta"},
        {"tipo": "retangulo", "x": 43, "y": 64, "w": 14, "h": 18, "cor": "$pele_sombra"},
        {"tipo": "circulo", "x": 25.5, "y": 50, "r": 5.5, "cor": "$pele"},
        {"tipo": "circulo", "x": 74.5, "y": 50, "r": 5.5, "cor": "$pele"},
        {"tipo": "elipse", "x": 50, "y": 47, "w": 50, "h": 54, "cor": "$pele"},
    ]
    _draw_shapes(surf, base, k, tokens)
    stickers = []
    for c in LAYERS:
        it = items.get(c)
        if it is None:
            continue
        if it.sticker:                  # adesivo: vem depois do recorte redondo
            stickers.append(it)
            continue
        _draw_shapes(surf, it.shapes, k, tokens)
        _blit_image(surf, it, k, S)
    # recorte redondo
    mask = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (S / 2, S / 2), S / 2)
    surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    for it in stickers:
        _draw_shapes(surf, it.shapes, k, tokens)
        _blit_image(surf, it, k, S)
    out = pygame.transform.smoothscale(surf, (size, size))
    if ring is not None:                    # (fração 0..1, cor, cor do fundo do anel)
        out = _with_ring(out, size, *ring)
    _cache[key] = out
    if len(_cache) > 200:
        _cache.pop(next(iter(_cache)))
    return out


def _render_dicebear(a: dict, traco: str, S: int, k: float, cat: Catalog, size: int, ring):
    """Avatar num traço do DiceBear + o instrumento (adesivo) e o anel, como no do OpenJam."""
    import pygame

    from . import tracos as T
    bg = BACKGROUND[a["fundo"]][0].lstrip("#")
    surf = T.render(traco, (a.get("dicebear") or {}).get(traco), bg, S).convert_alpha() \
        if pygame.display.get_surface() else T.render(traco, (a.get("dicebear") or {})
                                                      .get(traco), bg, S)
    out = pygame.Surface((S, S), pygame.SRCALPHA)
    out.blit(surf, (0, 0))
    mask = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (S / 2, S / 2), S / 2)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    it = cat.get(a.get("instrumento"))
    if it is not None:
        _draw_shapes(out, it.shapes, k, {"pele": (0, 0, 0), "pele_sombra": (0, 0, 0),
                                         "cabelo": (0, 0, 0), "camiseta": (0, 0, 0)})
        _blit_image(out, it, k, S)
    out = pygame.transform.smoothscale(out, (size, size))
    if ring is not None:
        out = _with_ring(out, size, *ring)
    return out


def _blit_image(surf, it: Item, k: float, S: int):
    """Imagem PNG do item: na `caixa` (x, y, w, h em 0–100) ou cobrindo o avatar inteiro."""
    import pygame
    if not it.image:
        return
    img = _images.get(it.image)
    if img is None:
        try:
            img = pygame.image.load(it.image)
            img = img.convert_alpha() if pygame.display.get_surface() else img
        except pygame.error:
            img = False
        _images[it.image] = img
    if not img:
        return
    if it.box:
        x, y, w, h = it.box
        surf.blit(pygame.transform.smoothscale(img, (max(1, int(w * k)), max(1, int(h * k)))),
                  (int(x * k), int(y * k)))
    else:
        surf.blit(pygame.transform.smoothscale(img, (S, S)), (0, 0))


def _with_ring(av, size, frac, color, track):
    """Anel de progresso em volta do avatar (meta da semana)."""
    import math

    import pygame
    pad = max(3, size // 12)
    S = size + 2 * pad
    out = pygame.Surface((S, S), pygame.SRCALPHA)
    lw = max(2, pad - 1)
    c = S / 2
    pygame.draw.circle(out, track, (c, c), c, lw)
    if frac >= 1:
        pygame.draw.circle(out, color, (c, c), c, lw)
    elif frac > 0:                          # arco grosso como polígono (sem serrilhado)
        n = max(8, int(64 * frac))
        angs = [-math.pi / 2 + 2 * math.pi * frac * i / n for i in range(n + 1)]
        outer = [(c + c * math.cos(a), c + c * math.sin(a)) for a in angs]
        inner = [(c + (c - lw) * math.cos(a), c + (c - lw) * math.sin(a)) for a in reversed(angs)]
        pygame.draw.polygon(out, color, outer + inner)
        for a in (angs[0], angs[-1]):        # pontas arredondadas
            pygame.draw.circle(out, color, (c + (c - lw / 2) * math.cos(a),
                                            c + (c - lw / 2) * math.sin(a)), lw / 2)
    out.blit(av, (pad, pad))
    return out


def draw_flame(surf, center, h: float, color=(255, 140, 40), inner=(255, 220, 90)):
    """Chaminha da sequência de dias (estilo "ofensiva" do Duolingo)."""
    import pygame
    x, y = center
    w = h * 0.7
    outer = [(x, y - h / 2), (x + w * 0.45, y - h * 0.05), (x + w * 0.5, y + h * 0.2),
             (x + w * 0.3, y + h * 0.45), (x, y + h / 2), (x - w * 0.3, y + h * 0.45),
             (x - w * 0.5, y + h * 0.2), (x - w * 0.42, y - h * 0.1), (x - w * 0.2, y + h * 0.02)]
    pygame.draw.polygon(surf, color, outer)
    inn = [(x, y - h * 0.05), (x + w * 0.22, y + h * 0.22), (x + w * 0.12, y + h * 0.42),
           (x, y + h * 0.46), (x - w * 0.12, y + h * 0.42), (x - w * 0.22, y + h * 0.22)]
    pygame.draw.polygon(surf, inner, inn)


def draw_initials(surf, profile, center, size: int, font):
    """Sem avatar montado: círculo colorido com as iniciais (como antes)."""
    import pygame
    pygame.draw.circle(surf, profile.rgb, center, size / 2)
    t = font.render(profile.initials, True, (18, 20, 28))
    surf.blit(t, (center[0] - t.get_width() / 2, center[1] - t.get_height() / 2))
