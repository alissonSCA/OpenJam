#!/usr/bin/env python3
"""Bancada de teste do reconhecimento de ACORDES da guitarra (fora do app).

Você escolhe o acorde que vai tocar, palheta, e a tela mostra o que o OpenJam viu:

* as BATIDAS detectadas (▲ brancos embaixo da onda — as mesmas marcas da base da tela do
  jogo: é o `OnsetTracker`, o mesmo detector de palhetadas do app);
* para a última batida, CORDA POR CORDA, o que a conferência de hoje (`chord_presence`)
  concluiu — e os dois números que decidem isso: quanto da energia da nota é NOVA (limiar
  0,30) e quão forte ela é perto da nota mais forte do acorde (limiar 0,08);
* o croma da energia nova (12 notas), os acordes maiores/menores que mais combinam com ele
  e o castigo "parece outro acorde";
* uma leitura EXPERIMENTAL independente: quais notas a batida trouxe, achadas uma a uma por
  estimativa-e-cancelamento de harmônicos (não usa o acorde esperado). Serve para comparar.

Tudo é gravado: ao sair, `ferramentas/resultados/acordes/<data>.wav` (o sinal cru) e
`<data>.json` (batidas, acorde esperado em cada momento e as leituras). Com isso dá para
reanalisar depois, sem tocar de novo, enquanto mexemos no algoritmo:

  python ferramentas/testar_acordes.py                          # entrada escolhida no menu (F8)
  python ferramentas/testar_acordes.py --dispositivo 3 --canal 1
  python ferramentas/testar_acordes.py --acorde Am              # começa em Am
  python ferramentas/testar_acordes.py --arquivo ferramentas/resultados/acordes/X.wav
        # reanalisa uma gravação (usa os acordes do .json ao lado; ou --acorde)

Teclas: ← → (ou 1–9, 0) trocam o acorde esperado · ESPAÇO limpa a tela · ESC sai e salva.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import queue
import sys
import wave
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Optional

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from openjam.chords import OPEN_SHAPES, OPEN_TUNING, label, shape_notes  # noqa: E402
from openjam.guitar import (CHORD_FULL, GUITAR, ONSET_BUFFER, SpectrumHistory,  # noqa: E402
                            _TRIADS, _cos, _harmonic_sum, _template)
from openjam.pitch import NOTE_NAMES_PT, midi_to_hz, midi_to_name  # noqa: E402

RESULTADOS = os.path.join(AQUI, "resultados", "acordes")
ACORDES = list(OPEN_SHAPES)                       # C D Dm E Em G A Am E7 A7 D7 G7 C7
NOMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
TRIAD_NAMES = [NOMES[r] + q for r in range(12) for q in ("", "m")]   # mesma ordem de _TRIADS
HOP = 512                                          # ~12 ms entre análises
SETTLE = SpectrumHistory.N / 44100 + 0.01          # como em PluckScorer._chord_feed
JUDGE = GUITAR.judge                               # 0,20 s de quadros por batida
LIM_NOVA, LIM_FORCA = 0.3, 0.08                    # limiares de chord_presence


# ------------------------------------------------------------------ análise
def detalhe_presenca(hist: SpectrumHistory, onset: float, expected: list[float],
                     lowest: int = GUITAR.tuning[0]) -> Optional[dict]:
    """O MESMO cálculo de `guitar.chord_presence`, devolvendo também os números do meio.
    Se mexer em `chord_presence`, mexa aqui também (conferido igual em 13 batidas sintéticas)."""
    before, now = hist.before(onset - 0.005), hist.latest()
    if before is None or now is None or not expected:
        return None
    sr, nfft = hist.sr, hist.NFFT
    new = np.maximum(0.0, now - before)
    hs_new = [_harmonic_sum(new, m, sr, nfft, 4) for m in expected]
    hs_now = [_harmonic_sum(now, m, sr, nfft, 4) for m in expected]
    top = max(hs_new) + 1e-12
    nova = [hn / (hw + 1e-12) for hn, hw in zip(hs_new, hs_now)]
    forca = [hn / top for hn in hs_new]
    found = [hn >= LIM_NOVA * (hw + 1e-12) and hn >= LIM_FORCA * top
             for hn, hw in zip(hs_new, hs_now)]
    lo = min(expected)
    w = [2.0 if m == lo else 1.0 for m in expected]
    frac = sum(wi for wi, f in zip(w, found) if f) / sum(w)
    df = sr / nfft
    chroma = np.zeros(12)
    for m in range(lowest, lowest + 40):
        f0 = midi_to_hz(m)
        for h, g in ((1, 1.0), (2, 0.7)):
            i = h * f0 / df
            a, b = int(i * 0.985), int(math.ceil(i * 1.015)) + 1
            if b < len(new):
                chroma[m % 12] += g * float(new[a:b].max())
    pcs = {int(round(m)) % 12 for m in expected}
    cos_exp = _cos(chroma, _template(pcs))
    cos_tri = [_cos(chroma, t) for t in _TRIADS]
    if max(cos_tri) <= 1e-9:  # nada de energia nova (cordas abafadas): igual a chord_presence
        found = [False] * len(expected)
        frac, ratio = 0.0, 0.0
    else:
        ratio = cos_exp / max(cos_tri)
    penalty = max(0.0, min(1.0, (ratio - 0.85) / 0.10))
    return dict(presenca=frac * penalty, found=found, nova=nova, forca=forca, frac=frac,
                chroma=chroma, cos_exp=cos_exp, cos_tri=cos_tri, ratio=ratio, penalty=penalty,
                new=new, now=now)


def notas_ouvidas(new: np.ndarray, sr: int, nfft: int, lo: int = 40, hi: int = 80,
                  max_notas: int = 6, rel: float = 0.18) -> list[tuple[int, float]]:
    """EXPERIMENTAL — notas que a batida trouxe, sem saber o acorde esperado: estimativa e
    cancelamento iterativos (à Klapuri). Em cada rodada escolhe a nota cuja série de
    harmônicos melhor explica a energia que sobrou — com "suavidade espectral": a amplitude
    de cada harmônico é limitada pela média com os vizinhos, o que impede a oitava de baixo
    de ganhar só com os harmônicos pares — e tira essa série do espectro. Para quando a
    próxima nota é mais fraca que `rel` × a primeira. Devolve [(midi, força relativa)]."""
    # Trabalha com os PICOS do espectro (máximos locais, frequência interpolada), não com
    # faixas de bins: no grave, o lóbulo do quadro de 4096 (±21 Hz) é mais largo que um
    # semitom (5 Hz no Mi2), e uma faixa de bins faz o Fá2 "achar" o pico do Mi2. Com picos,
    # cada harmônico só casa com um pico a até ±35 cents de onde deveria estar.
    df = sr / nfft
    kmax = min(len(new) - 2, int(5000 / df))
    s = new[:kmax + 2]
    thr = 0.005 * float(s.max() + 1e-12)
    idx = np.nonzero((s[1:-1] > s[:-2]) & (s[1:-1] >= s[2:]) & (s[1:-1] > thr))[0] + 1
    if not len(idx):
        return []
    a_, b_, c_ = s[idx - 1], s[idx], s[idx + 1]
    den = a_ - 2 * b_ + c_
    off = np.where(np.abs(den) > 1e-12, 0.5 * (a_ - c_) / np.where(den == 0, 1, den), 0.0)
    pf = (idx + off) * df                          # frequência de cada pico
    pa = (b_ - 0.25 * (a_ - c_) * off).astype(float)   # amplitude (resto, vai sendo cancelada)
    lpf = np.log2(pf)
    n_h = 10
    tol = 35 / 1200

    def serie(m):
        """[(índice do pico ou -1, amplitude)] para os harmônicos 1..n_h de m."""
        f0 = midi_to_hz(m)
        out = []
        for h in range(1, n_h + 1):
            if h * f0 > 5000:
                break
            j0, j1 = np.searchsorted(lpf, [math.log2(h * f0) - tol, math.log2(h * f0) + tol])
            if j1 > j0:
                j = j0 + int(np.argmax(pa[j0:j1]))
                out.append((j, float(pa[j])))
            else:
                out.append((-1, 0.0))
        return out

    def suave(v):
        return [min(v[k], (v[max(0, k - 1)] + v[k] + v[min(len(v) - 1, k + 1)]) / 3)
                for k in range(len(v))]

    achadas, first = [], None
    for _ in range(max_notas):
        best = None
        for m in range(lo, hi + 1):
            sr_ = serie(m)
            if not sr_ or sr_[0][1] + (sr_[1][1] if len(sr_) > 1 else 0) <= 0:
                continue                           # nem fundamental nem 2º harmônico: não é nota
            sm = suave([x[1] for x in sr_])
            sal = sum(a / (h + 1) ** 0.5 for h, a in enumerate(sm))
            if best is None or sal > best[0]:
                best = (sal, m, sr_, sm)
        if best is None:
            break
        sal, m, sr_, sm = best
        if first is None:
            first = sal
        if sal < rel * first or sal <= 0:
            break
        achadas.append((m, sal / first))
        for (j, _a), amp in zip(sr_, sm):          # cancela a série
            if j >= 0:
                pa[j] = max(0.0, pa[j] - amp)
    return achadas


def estado_exp(m: int, ouvidas) -> str:
    """Leitura experimental de uma nota esperada: ✓ ouvida; ~ só em outra oitava (a mesma
    classe de altura — a oitava de uma corda mais grave esconde a dela); ✗ não ouvida."""
    if m in ouvidas:
        return "✓"
    return "~" if any((o - m) % 12 == 0 for o in ouvidas) else "✗"


def fora_do_acorde(acorde: str, ouvidas) -> list[str]:
    pcs = {m % 12 for m, _c, _f in shape_notes(OPEN_SHAPES[acorde])}
    return sorted({NOTE_NAMES_PT[o % 12] for o in ouvidas if o % 12 not in pcs})


@dataclass
class Batida:
    t: float
    acorde: str
    quadros: list = field(default_factory=list)      # dicts de detalhe_presenca
    ouvidas: list = field(default_factory=list)      # [[midi, ...]] por quadro
    pronta: bool = False
    resumo: dict = field(default_factory=dict)

    def fechar(self) -> None:
        self.pronta = True
        q = self.quadros
        if not q:
            self.resumo = dict(presenca=None)
            return
        k = len(q[0]["found"])
        cont = {}
        for lst in self.ouvidas:
            for m in set(lst):
                cont[m] = cont.get(m, 0) + 1
        ouvidas = sorted(m for m, c in cont.items() if c * 2 >= len(self.ouvidas))
        chroma = np.mean([f["chroma"] for f in q], axis=0)
        tri = np.mean([f["cos_tri"] for f in q], axis=0)
        rank = sorted(range(24), key=lambda i: -tri[i])[:3]
        self.resumo = dict(
            presenca=float(np.median([f["presenca"] for f in q])),
            found=[sum(f["found"][i] for f in q) * 2 >= len(q) for i in range(k)],
            nova=[float(np.median([f["nova"][i] for f in q])) for i in range(k)],
            forca=[float(np.median([f["forca"][i] for f in q])) for i in range(k)],
            frac=float(np.median([f["frac"] for f in q])),
            penalty=float(np.median([f["penalty"] for f in q])),
            ratio=float(np.median([f["ratio"] for f in q])),
            cos_exp=float(np.median([f["cos_exp"] for f in q])),
            chroma=(chroma / (chroma.max() + 1e-12)).tolist(),
            parecidos=[(TRIAD_NAMES[i], float(tri[i])) for i in rank],
            ouvidas=ouvidas, n_quadros=len(q))

    def para_json(self) -> dict:
        r = {k: v for k, v in self.resumo.items()}
        return dict(t=round(self.t, 4), acorde=self.acorde, **r)


class Analisador:
    """Recebe o áudio em pedaços (ao vivo ou de um arquivo) e faz, a cada HOP amostras, o
    mesmo que o app faz a cada quadro: palhetadas (OnsetTracker), espectros (SpectrumHistory)
    e, de ~0,1 s a ~0,3 s depois de cada batida, a conferência do acorde."""

    def __init__(self, sr: int = 44100, acorde: str = "Em"):
        self.sr = sr
        self.onsets = GUITAR.onset_tracker(sr)
        self.hist = SpectrumHistory(sr)
        self.buf = np.zeros(max(ONSET_BUFFER, SpectrumHistory.N), np.float32)
        self.pend = np.zeros(0, np.float32)
        self.n = 0                                   # amostras já analisadas
        self.acorde = acorde
        self.trocas = [(0.0, acorde)]
        self.batidas: list[Batida] = []
        self.env: list[tuple[float, float]] = []     # (t, dB) para o desenho
        self.gravado: list[np.ndarray] = []
        self.novas: list[Batida] = []                # fechadas desde a última consulta
        self.saturou = -math.inf                     # último instante com pico > −3 dBFS

    @property
    def t(self) -> float:
        return self.n / self.sr

    def trocar(self, acorde: str) -> None:
        self.acorde = acorde
        self.trocas.append((round(self.t, 4), acorde))

    def esperado(self, acorde: str) -> list[tuple[int, int, int]]:
        return shape_notes(OPEN_SHAPES[acorde])     # [(midi, corda, casa)] grave → aguda

    def feed(self, x: np.ndarray) -> None:
        x = np.asarray(x, np.float32)
        self.gravado.append(x.copy())
        self.pend = np.concatenate([self.pend, x])
        while len(self.pend) >= HOP:
            blk, self.pend = self.pend[:HOP], self.pend[HOP:]
            self.buf = np.concatenate([self.buf[HOP:], blk])
            self.n += HOP
            self._passo()

    def _passo(self) -> None:
        t = self.t
        rms = float(np.sqrt(np.mean(self.buf[-HOP:] ** 2)))
        self.env.append((t, 20 * math.log10(rms + 1e-7)))
        pk = float(np.abs(self.buf[-HOP:]).max())
        if pk > 0.7:                                 # −3 dBFS: perto de saturar
            self.saturou = t
        if len(self.env) > 2000:
            del self.env[:500]
        self.hist.push(t, self.buf)
        for to in self.onsets.update(self.buf[-ONSET_BUFFER:], t):
            self.batidas.append(Batida(to, self._acorde_em(to)))
        for b in self.batidas[-6:]:
            if b.pronta:
                continue
            if t > b.t + SETTLE + JUDGE:
                b.fechar()
                self.novas.append(b)
                continue
            if t < b.t + SETTLE:
                continue
            exp = [m for m, _c, _f in self.esperado(b.acorde)]
            d = detalhe_presenca(self.hist, b.t, exp)
            if d is None:
                continue
            b.quadros.append({k: v for k, v in d.items() if k not in ("new", "now")})
            b.ouvidas.append([m for m, _s in notas_ouvidas(d["new"], self.sr, self.hist.NFFT)])

    def _acorde_em(self, t: float) -> str:
        cur = self.trocas[0][1]
        for tt, a in self.trocas:
            if tt <= t:
                cur = a
        return cur

    def tomar_novas(self) -> list[Batida]:
        out, self.novas = self.novas, []
        return out

    # ------------------------------------------------------------ texto
    def linha(self, b: Batida) -> str:
        r = b.resumo
        if r.get("presenca") is None:
            return f"{b.t:7.2f}s  {label(b.acorde):5s}  (sem quadros)"
        exp = self.esperado(b.acorde)
        cordas = " ".join(f"{c}{'✓' if ok else '✗'}" for (m, c, f), ok in zip(exp, r["found"]))
        ouv = " ".join(midi_to_name(m, pt=True) for m in r["ouvidas"])
        nota = min(1.0, r["presenca"] / CHORD_FULL)
        par = ", ".join(f"{label(n)} {c:.2f}" for n, c in r["parecidos"])
        fora = " ".join(fora_do_acorde(b.acorde, r["ouvidas"])) or "—"
        return (f"{b.t:7.2f}s  {label(b.acorde):5s}  nota {nota:4.0%}  cordas {cordas}  "
                f"frac {r['frac']:.2f} castigo×{r['penalty']:.2f} (razão {r['ratio']:.2f}; "
                f"parece {par})  | ouvidas: {ouv}  (fora do acorde: {fora})")

    def salvar(self, base: str, fonte: str = "") -> tuple[str, str]:
        os.makedirs(os.path.dirname(base), exist_ok=True)
        wav_p, js_p = base + ".wav", base + ".json"
        sig = np.concatenate(self.gravado) if self.gravado else np.zeros(0, np.float32)
        with wave.open(wav_p, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sr)
            w.writeframes((np.clip(sig, -1, 1) * 32767).astype("<i2").tobytes())
        for b in self.batidas:
            if not b.pronta:
                b.fechar()
        with open(js_p, "w", encoding="utf-8") as f:
            json.dump(dict(sr=self.sr, fonte=fonte, trocas=self.trocas,
                           batidas=[b.para_json() for b in self.batidas]),
                      f, ensure_ascii=False, indent=1)
        return wav_p, js_p


# ------------------------------------------------------------------ tela
STRING_COLORS = {1: (190, 110, 255), 2: (90, 210, 120), 3: (255, 150, 50),
                 4: (80, 150, 255), 5: (245, 215, 60), 6: (240, 80, 80)}
BG, PANEL, TEXT, MUTED = (16, 18, 26), (28, 31, 44), (235, 238, 245), (130, 136, 160)
GREEN, ORANGE, RED, WHITE = (90, 210, 120), (245, 160, 60), (240, 80, 80), (250, 250, 250)
W, H = 1180, 760
JANELA = 6.0                                        # segundos de onda na tela


def rodar_ao_vivo(a) -> None:
    import pygame
    import sounddevice as sd
    from openjam import __main__ as cli
    from openjam.chords import draw_diagram

    dev, chans = cli._input_choice(SimpleNamespace(dispositivo=a.dispositivo,
                                                   canais=str(a.canal) if a.canal else None,
                                                   dueto=False))
    canal = int(str(chans).split(",")[0]) - 1
    sr = 44100
    q: queue.Queue = queue.Queue()

    def cb(indata, frames, tinfo, status):
        q.put(indata[:, canal].copy())

    stream = sd.InputStream(samplerate=sr, channels=canal + 1, dtype="float32", blocksize=256,
                            device=dev, callback=cb)
    info = sd.query_devices(stream.device, "input")
    fonte = f"{info['name']} · canal {canal + 1}"
    print(f"Entrada: {fonte}")

    an = Analisador(sr, a.acorde)
    pygame.init()
    tela = pygame.display.set_mode((W, H))
    pygame.display.set_caption("OpenJam — teste de acordes")
    fn = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    F = {k: pygame.font.Font(fn, s) for k, s in (("p", 13), ("m", 16), ("g", 24), ("G", 40))}
    relogio = pygame.time.Clock()
    inicio = 0.0
    stream.start()
    rodando = True
    try:
        while rodando:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    rodando = False
                elif ev.type == pygame.KEYDOWN:
                    k = ev.key
                    i = ACORDES.index(an.acorde)
                    if k == pygame.K_ESCAPE:
                        rodando = False
                    elif k in (pygame.K_RIGHT, pygame.K_DOWN):
                        an.trocar(ACORDES[(i + 1) % len(ACORDES)])
                    elif k in (pygame.K_LEFT, pygame.K_UP):
                        an.trocar(ACORDES[(i - 1) % len(ACORDES)])
                    elif pygame.K_1 <= k <= pygame.K_9 and k - pygame.K_1 < len(ACORDES):
                        an.trocar(ACORDES[k - pygame.K_1])
                    elif k == pygame.K_0 and len(ACORDES) > 9:
                        an.trocar(ACORDES[9])
                    elif k == pygame.K_SPACE:
                        inicio = an.t
            while True:
                try:
                    an.feed(q.get_nowait())
                except queue.Empty:
                    break
            for b in an.tomar_novas():
                print(an.linha(b), flush=True)
            desenhar(tela, F, an, fonte, inicio, draw_diagram)
            pygame.display.flip()
            relogio.tick(60)
    finally:
        stream.stop()
        stream.close()
        pygame.quit()
        base = os.path.join(RESULTADOS, _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        if an.batidas:
            wav_p, js_p = an.salvar(base, fonte)
            print(f"\nGravado: {wav_p}\n         {js_p}")
            resumo_final(an)


def _txt(s, F, k, txt, pos, col=TEXT, centro=False):
    img = F[k].render(txt, True, col)
    x, y = pos
    if centro:
        x -= img.get_width() / 2
    s.blit(img, (x, y))
    return img.get_width()


def _cor_nota(v: Optional[float]):
    if v is None:
        return MUTED
    return GREEN if v >= 0.999 else ORANGE if v >= 0.5 else RED


def desenhar(s, F, an: Analisador, fonte: str, inicio: float, draw_diagram) -> None:
    import pygame
    s.fill(BG)
    # --- cabeçalho
    _txt(s, F, "p", "Acorde esperado (← → ou 1–9, 0 trocam · ESPAÇO limpa · ESC sai e salva)",
         (20, 12), MUTED)
    _txt(s, F, "G", label(an.acorde), (20, 30))
    x = 120
    for i, c in enumerate(ACORDES):
        tecla = f"{(i + 1) % 10}·" if i < 10 else ""
        x += _txt(s, F, "m", f"{tecla}{label(c)}", (x, 54),
                  (240, 192, 32) if c == an.acorde else MUTED) + 14
    _txt(s, F, "p", f"Entrada: {fonte}", (120, 30), MUTED)
    draw_diagram(s, pygame.Rect(W - 150, 14, 110, 120), OPEN_SHAPES[an.acorde], 6, F["p"])

    # --- onda (envelope) com as batidas
    r = pygame.Rect(20, 150, W - 40, 150)
    pygame.draw.rect(s, PANEL, r, border_radius=6)
    t1 = an.t
    t0 = t1 - JANELA
    pts = [(r.left + (t - t0) / JANELA * r.width,
            r.bottom - 22 - max(0.0, min(1.0, (db + 70) / 70)) * (r.height - 34))
           for t, db in an.env if t >= t0]
    if len(pts) > 1:
        pygame.draw.lines(s, (90, 170, 255), False, pts, 2)
    # volume mínimo para o detector aceitar uma batida (floor_rms do OnsetTracker)
    piso = 20 * math.log10(an.onsets.floor_rms)
    yp = r.bottom - 22 - (piso + 70) / 70 * (r.height - 34)
    for xx in range(r.left, r.right, 12):
        pygame.draw.line(s, (110, 116, 140), (xx, yp), (xx + 6, yp), 1)
    _txt(s, F, "p", f"volume da entrada (dB) · tracejado: mínimo para contar batida ({piso:.0f} dB)",
         (r.left + 8, r.bottom - 18), MUTED)
    if an.saturou >= t1 - 3.0:
        _txt(s, F, "m", "SATURANDO — baixe o ganho da interface", (20, 112), RED)
    for b in an.batidas:
        if b.t < max(t0, inicio):
            continue
        x = r.left + (b.t - t0) / JANELA * r.width
        pygame.draw.line(s, (70, 74, 96), (x, r.top + 18), (x, r.bottom - 20), 1)
        pygame.draw.polygon(s, WHITE, [(x, r.bottom - 18), (x - 6, r.bottom - 6),
                                       (x + 6, r.bottom - 6)])
        pres = b.resumo.get("presenca") if b.pronta else None
        nota = None if pres is None else min(1.0, pres / CHORD_FULL)
        txt = "…" if not b.pronta else ("—" if nota is None else f"{nota:.0%}")
        _txt(s, F, "p", f"{label(b.acorde)} {txt}", (x, r.top + 4), _cor_nota(nota), centro=True)
    _txt(s, F, "p", f"{an.t:.1f} s", (r.right - 50, r.bottom - 18), MUTED)

    # --- última batida pronta
    ultima = next((b for b in reversed(an.batidas) if b.pronta and b.t >= inicio), None)
    y0 = 320
    pygame.draw.rect(s, PANEL, (20, y0, 640, 270), border_radius=6)
    pygame.draw.rect(s, PANEL, (680, y0, W - 700, 270), border_radius=6)
    if ultima is None or ultima.resumo.get("presenca") is None:
        _txt(s, F, "g", "Palhete o acorde…", (40, y0 + 20), MUTED)
    else:
        desenhar_cordas(s, F, an, ultima, (20, y0))
        desenhar_croma(s, F, an, ultima, (680, y0))

    # --- histórico
    y = 606
    _txt(s, F, "m", "Batidas (mais recente em cima) — a mesma linha sai no terminal", (20, y), MUTED)
    y += 24
    for b in [b for b in reversed(an.batidas) if b.pronta and b.t >= inicio][:6]:
        rr = b.resumo
        if rr.get("presenca") is None:
            continue
        nota = min(1.0, rr["presenca"] / CHORD_FULL)
        e = an.esperado(b.acorde)
        x = 20
        x += _txt(s, F, "p", f"{b.t:6.2f}s  {label(b.acorde):5s}", (x, y)) + 8
        x += _txt(s, F, "p", f"nota {nota:4.0%}", (x, y), _cor_nota(nota)) + 12
        for (m, c, f), ok in zip(e, rr["found"]):
            x += _txt(s, F, "p", f"{c}{'✓' if ok else '✗'}", (x, y),
                      STRING_COLORS[c] if ok else (90, 94, 110)) + 6
        x += 10
        x += _txt(s, F, "p", f"castigo ×{rr['penalty']:.2f}  parece {label(rr['parecidos'][0][0])}",
                  (x, y), MUTED) + 14
        ouv = " ".join(midi_to_name(m, pt=True) for m in rr["ouvidas"])
        fora = " ".join(fora_do_acorde(b.acorde, rr["ouvidas"]))
        x += _txt(s, F, "p", f"ouvidas: {ouv}", (x, y), (180, 190, 220)) + 10
        if fora:
            _txt(s, F, "p", f"fora: {fora}", (x, y), ORANGE)
        y += 20


def desenhar_cordas(s, F, an, b: Batida, org) -> None:
    import pygame
    x0, y0 = org
    rr = b.resumo
    exp = {c: (m, f, i) for i, (m, c, f) in enumerate(an.esperado(b.acorde))}
    nota = min(1.0, rr["presenca"] / CHORD_FULL)
    _txt(s, F, "m", f"Última batida ({b.t:.2f} s, {label(b.acorde)}): ", (x0 + 16, y0 + 10))
    _txt(s, F, "g", f"nota {nota:.0%}", (x0 + 330, y0 + 4), _cor_nota(nota))
    _txt(s, F, "p", f"= cordas {rr['frac']:.2f} × castigo {rr['penalty']:.2f} ÷ 0,6",
         (x0 + 450, y0 + 12), MUTED)
    hx = x0 + 16
    cab = [("corda", 0), ("esperada", 70), ("app", 168), ("energia nova (≥0,30)", 212),
           ("força (≥0,08)", 382), ("exp.", 556)]
    for t, dx in cab:
        _txt(s, F, "p", t, (hx + dx, y0 + 40), MUTED)
    ouvidas = set(rr["ouvidas"])
    for k, c in enumerate(range(1, 7)):
        y = y0 + 62 + k * 33
        col = STRING_COLORS[c]
        pygame.draw.circle(s, col, (hx + 12, y + 10), 11)
        _txt(s, F, "p", str(c), (hx + 12, y + 3), (18, 20, 28), centro=True)
        _txt(s, F, "p", NOTE_NAMES_PT[OPEN_TUNING[c - 1] % 12], (hx + 28, y + 3), col)
        if c not in exp:
            _txt(s, F, "m", "x (não toca)", (hx + 70, y + 1), (90, 94, 110))
            continue
        m, f, i = exp[c]
        _txt(s, F, "m", f"{f}  {midi_to_name(m, pt=True)}", (hx + 70, y + 1))
        ok = rr["found"][i]
        _txt(s, F, "g", "✓" if ok else "✗", (hx + 172, y - 4), GREEN if ok else RED)
        for dx, v, lim in ((212, rr["nova"][i], LIM_NOVA), (382, rr["forca"][i], LIM_FORCA)):
            bw = 120
            pygame.draw.rect(s, (44, 48, 66), (hx + dx, y + 4, bw, 14), border_radius=3)
            vv = max(0.0, min(1.0, v))
            pygame.draw.rect(s, col if v >= lim else (110, 70, 70),
                             (hx + dx, y + 4, int(bw * vv), 14), border_radius=3)
            lx = hx + dx + int(bw * lim)
            pygame.draw.line(s, WHITE, (lx, y + 1), (lx, y + 20), 1)
            _txt(s, F, "p", f"{v:.2f}", (hx + dx + bw + 4, y + 3), MUTED)
        st = estado_exp(m, ouvidas)
        _txt(s, F, "g", st, (hx + 566, y - 4), {"✓": GREEN, "~": ORANGE}.get(st, RED))


def desenhar_croma(s, F, an, b: Batida, org) -> None:
    import pygame
    x0, y0 = org
    rr = b.resumo
    _txt(s, F, "m", "Croma da energia nova", (x0 + 16, y0 + 10))
    pcs = {m % 12 for m, _c, _f in an.esperado(b.acorde)}
    bw = 30
    base = y0 + 170
    for pc in range(12):
        v = rr["chroma"][pc]
        x = x0 + 16 + pc * (bw + 6)
        col = (240, 192, 32) if pc in pcs else (90, 100, 130)
        pygame.draw.rect(s, (44, 48, 66), (x, base - 120, bw, 120))
        pygame.draw.rect(s, col, (x, base - int(120 * v), bw, int(120 * v)))
        _txt(s, F, "p", NOMES[pc], (x + bw / 2, base + 4), TEXT if pc in pcs else MUTED, centro=True)
    y = base + 28
    par = "   ".join(f"{label(n)} {c:.2f}" for n, c in rr["parecidos"])
    _txt(s, F, "p", f"mais parecidos: {par}", (x0 + 16, y), TEXT)
    _txt(s, F, "p", f"esperado {label(b.acorde)}: {rr['cos_exp']:.2f}   razão {rr['ratio']:.2f}"
         f" → castigo ×{rr['penalty']:.2f}", (x0 + 16, y + 20), MUTED)
    ouv = " ".join(midi_to_name(m, pt=True) for m in rr["ouvidas"])
    _txt(s, F, "p", f"experimental ouviu: {ouv or '—'}", (x0 + 16, y + 40), (180, 190, 220))
    fora = " ".join(fora_do_acorde(b.acorde, rr["ouvidas"]))
    _txt(s, F, "p", f"notas fora do acorde: {fora or 'nenhuma'}", (x0 + 16, y + 60),
         ORANGE if fora else GREEN)


# ------------------------------------------------------------------ arquivo
def rodar_arquivo(a) -> None:
    from openjam.importers.audio import read_audio
    sig, sr = read_audio(a.arquivo)
    trocas = None
    js = os.path.splitext(a.arquivo)[0] + ".json"
    if not a.acorde_dado and os.path.exists(js):
        with open(js, encoding="utf-8") as f:
            trocas = [tuple(x) for x in json.load(f).get("trocas", [])]
    an = Analisador(sr, trocas[0][1] if trocas else a.acorde)
    if trocas:
        an.trocas = trocas
    for i in range(0, len(sig), 4096):
        an.feed(sig[i:i + 4096])
        for b in an.tomar_novas():
            print(an.linha(b))
    an.feed(np.zeros(int(sr * 0.5), np.float32))
    for b in an.tomar_novas():
        print(an.linha(b))
    resumo_final(an)


def resumo_final(an: Analisador) -> None:
    prontas = [b for b in an.batidas if b.pronta and b.resumo.get("presenca") is not None]
    if not prontas:
        print("Nenhuma batida analisada.")
        return
    print(f"\n{len(prontas)} batidas. Por acorde (nota média | cordas ✓ pela conferência do app"
          " | cordas ✓/~ pela experimental | batidas com nota fora do acorde):")
    por = {}
    for b in prontas:
        por.setdefault(b.acorde, []).append(b)
    for ac, bs in por.items():
        exp = an.esperado(ac)
        notas = [min(1.0, b.resumo["presenca"] / CHORD_FULL) for b in bs]
        app = [sum(b.resumo["found"]) / len(exp) for b in bs]
        ex = [sum(estado_exp(m, b.resumo["ouvidas"]) != "✗" for m, _c, _f in exp) / len(exp)
              for b in bs]
        fora = sum(bool(fora_do_acorde(ac, b.resumo["ouvidas"])) for b in bs)
        print(f"  {label(ac):5s} ×{len(bs):2d}   nota {np.mean(notas):4.0%}   "
              f"app {np.mean(app):4.0%}   experimental {np.mean(ex):4.0%}   fora {fora}/{len(bs)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--acorde", default=None, help="acorde inicial: " + " ".join(ACORDES))
    ap.add_argument("--dispositivo", help="entrada (número ou nome); padrão: a escolhida no F8")
    ap.add_argument("--canal", type=int, help="canal da interface (1, 2…)")
    ap.add_argument("--arquivo", help="reanalisa uma gravação (WAV) em vez de ouvir ao vivo")
    a = ap.parse_args()
    a.acorde_dado = a.acorde is not None
    a.acorde = a.acorde or "Em"
    if a.acorde not in OPEN_SHAPES:
        ap.error(f"acorde desconhecido: {a.acorde} (use um de: {' '.join(ACORDES)})")
    if a.arquivo:
        rodar_arquivo(a)
    else:
        rodar_ao_vivo(a)


if __name__ == "__main__":
    main()
