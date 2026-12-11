#!/usr/bin/env python3
"""Compara uma sessão gravada com --gravar-sessao: o que o app leu em tempo real, o que estava
de fato na voz (reanalisando a gravação com calma) e as notas da música.

Uso:
  python -m openjam musica.txt --gravar-sessao          # canta; ao sair, grava em ./sessoes/...
  python ferramentas/comparar_sessao.py sessoes/2026-12-11_193000_Minha_musica

Responde, nesta ordem:
  1. O app analisou o áudio direito?  quadros por segundo, buracos (tela travada), e se a
     reanálise das mesmas amostras dá a mesma altura (tem de dar).
  2. A pontuação bate?  a nota do app × a mesma conta refeita com a gravação inteira.
  3. A latência está certa?  a latência que daria a maior pontuação a esta gravação. Se ficar
     longe da configurada, calibre de novo (F3) — ou você canta adiantado/atrasado.
  4. Onde você errou?  nota a nota: desvio mediano em cents e quando você entrou.
Gera também um gráfico (notas-alvo, sua voz reanalisada e o que o app mostrou) e uma tabela
por nota (CSV), na própria pasta da sessão.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openjam.model import Note, Voice                    # noqa: E402
from openjam.pitch import YinDetector, midi_to_name      # noqa: E402
from openjam.scoring import Scorer, cents_off            # noqa: E402

FRAME = 2048


# ------------------------------------------------------------------ leitura
def carregar(pasta: str) -> dict:
    import soundfile as sf
    meta = json.load(open(os.path.join(pasta, "sessao.json")))
    audio, sr = sf.read(os.path.join(pasta, "voz.flac"), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    blocos = np.atleast_2d(np.genfromtxt(os.path.join(pasta, "blocos.csv"), delimiter=",",
                                         skip_header=1))
    with open(os.path.join(pasta, "quadros.csv")) as f:
        linhas = list(csv.DictReader(f))
    num = lambda v: float(v) if v not in ("", None) else math.nan
    q = {k: np.array([num(l[k]) for l in linhas]) for k in linhas[0]} if linhas else {}
    notas = [Note(s, e, m, golden=g, scored=sc) for s, e, m, g, sc in meta["notas"]]
    return dict(meta=meta, audio=audio, sr=sr, blocos=blocos, q=q, pasta=pasta,
                voz=Voice(meta.get("nome_voz", "voz"), notas))


def detector(meta: dict, sr: int):
    if meta.get("instrumento") == "guitarra":
        from openjam.guitar import guitar_detector
        return guitar_detector(sr)
    return YinDetector(sr, threshold=0.15, min_rms=0.008)        # o mesmo do app (Singer)


def ultima_tomada(d: dict) -> int:
    """Índice do 1º quadro da última tomada (depois do último "recomeçar")."""
    i0 = 0
    for ev in d["meta"].get("eventos", []):
        if ev["evento"] == "recomecar":
            i0 = ev["quadro"]
    return i0


def mapa_tempo(blocos: np.ndarray, sr: int):
    """Função amostra → relógio da música, a partir de quando cada bloco chegou.
    Desvio de cada bloco = relógio − amostras/sr; suaviza com uma mediana móvel (o
    callback não é pontual) e respeita saltos (pular/recomeçar/pausa)."""
    n = blocos[:, 0]
    off = blocos[:, 1] - n / sr
    suave = off.copy()
    k = 25
    for i in range(len(off)):
        a, b = max(0, i - k), min(len(off), i + k + 1)
        seg = off[a:b]
        seg = seg[np.abs(seg - off[i]) < 0.15]          # não mistura antes/depois de um salto
        suave[i] = float(np.median(seg))

    def t_de(amostra):
        amostra = np.asarray(amostra, float)
        i = np.clip(np.searchsorted(n, amostra), 0, len(n) - 1)
        return amostra / sr + suave[i]
    return t_de


# ------------------------------------------------------------------ análises
def ritmo_dos_quadros(q: dict, i0: int) -> dict:
    t = q["t"][i0:]
    dt = np.diff(t)
    dt = dt[(dt > 0) & (dt < 1.0)]                      # tira pausas e saltos
    if not len(dt):
        return dict(qps=0, p95_ms=0, max_ms=0, buracos=0)
    return dict(qps=1 / np.median(dt), p95_ms=1000 * np.percentile(dt, 95),
                max_ms=1000 * dt.max(), buracos=int(np.sum(dt > 0.05)))


def consistencia(d: dict, i0: int) -> float:
    """% dos quadros em que reanalisar as mesmas amostras dá a mesma altura (±1 cent)."""
    q, audio, det = d["q"], d["audio"], detector(d["meta"], d["sr"])
    iguais = tot = 0
    for hz, n in zip(q["hz"][i0:], q["amostras"][i0:]):
        if math.isnan(n) or n < FRAME or n > len(audio):
            continue
        r = det.detect(audio[int(n) - FRAME:int(n)])
        a, b = r.hz or 0.0, hz or 0.0
        tot += 1
        iguais += (a == 0 and b == 0) or (a > 0 and b > 0 and abs(1200 * math.log2(a / b)) < 1)
    return 100 * iguais / tot if tot else float("nan")


def reanalisar(d: dict, i0: int):
    """Altura da gravação inteira, quadro a quadro (60/s), com o fim de cada quadro no relógio
    da música — como o app faz, mas sem perder quadros. Devolve (relógio, midi|NaN)."""
    q, audio, sr = d["q"], d["audio"], d["sr"]
    det = detector(d["meta"], sr)
    t_de = mapa_tempo(d["blocos"], sr)
    am = q["amostras"][i0:]
    am = am[~np.isnan(am)]
    ini = int(max(FRAME, am.min())) if len(am) else FRAME
    fim = int(min(len(audio), am.max())) if len(am) else len(audio)
    hop = int(round(sr / 60))
    fins = np.arange(ini, fim + 1, hop)
    midi = np.full(len(fins), np.nan)
    for k, n in enumerate(fins):
        r = det.detect(audio[n - FRAME:n])
        if r.hz and r.confidence > 0.5:
            midi[k] = 69 + 12 * math.log2(r.hz / 440)
    return t_de(fins), midi


def pontuar(d: dict, ts: np.ndarray, midi: np.ndarray, rigoroso: bool = False) -> float:
    """Pontuação com a regra do app (ou, rigoroso, quadro a quadro, sem folga nem média)."""
    m = d["meta"]
    g, w = (0.0, 0.0) if rigoroso else (m.get("folga_ataque", 0.0), m.get("janela_media", 0.0))
    sc = Scorer(d["voz"], m["tolerancia"], m.get("oitava_livre", True),
                attack_grace=g, window=w)
    for t, x in zip(ts, midi):
        sc.feed(float(t), None if math.isnan(x) else float(x))
    return sc.percent()


def melhor_latencia(d: dict, relogio: np.ndarray, midi: np.ndarray):
    """Latência que melhor encaixa a voz nas notas. Usa a pontuação rigorosa (quadro a quadro):
    com a folga no ataque, vários deslocamentos dariam 100% e o máximo ficaria indefinido.
    Devolve (latência, pontuação do app com ela)."""
    lat = d["meta"]["latencia"]
    grade = np.round(np.arange(lat - 0.3, lat + 0.301, 0.01), 3)
    grade = grade[grade >= 0]
    pts = np.array([pontuar(d, relogio - L, midi, rigoroso=True) for L in grade])
    topo = grade[pts >= pts.max() - 0.5]                 # centro do platô do máximo
    L = float(np.round(np.median(topo), 3))
    return L, pontuar(d, relogio - L, midi), dict(zip(grade.tolist(), pts.tolist()))


def por_nota(d: dict, i0: int, relogio, midi, lat: float) -> list[dict]:
    m, q = d["meta"], d["q"]
    livre, tol = m.get("oitava_livre", True), m["tolerancia"]
    folga = m.get("folga_ataque", 0.0)
    ts_off = relogio - lat
    # para "quando você entrou", o centro do quadro (o fim dele atrasa a detecção ~23 ms)
    ts_meio = ts_off - FRAME / 2 / d["sr"]
    ts_rt, c_rt = q["ts"][i0:], q["cents"][i0:]
    out = []
    anterior = None
    for n in d["voz"].notes:
        if not n.scored:
            continue
        prev, anterior = anterior, n
        # tempo real: os desvios que o app calculou durante a nota (depois da folga)
        g = min(folga, 0.3 * n.duration)
        sel = (ts_rt >= n.start + g) & (ts_rt < n.end)
        rt = c_rt[sel]
        acerto_rt = 100 * np.sum(np.abs(rt[~np.isnan(rt)]) <= tol) / max(1, sel.sum())
        # reanálise: desvio mediano e quando a voz chegou perto da nota (±100 cents, 3 quadros)
        sel_o = (ts_off >= n.start + g) & (ts_off < n.end) & ~np.isnan(midi)
        dev = [cents_off(x, n.midi, livre) for x in midi[sel_o]]
        # (a partir do fim da nota anterior; se ela é a mesma nota, não dá para saber)
        de = n.start - 0.3 if prev is None else max(n.start - 0.3, prev.end)
        janela = (ts_meio >= de) & (ts_meio < n.end)
        perto = np.array([not math.isnan(x) and abs(cents_off(x, n.midi, livre)) <= 100
                          for x in midi[janela]])
        entrada = None
        mesma = prev is not None and abs(cents_off(prev.midi, n.midi, livre)) <= 100 \
            and n.start - prev.end < 0.3
        if not mesma:
            for k in range(len(perto) - 2):
                if perto[k:k + 3].all():
                    entrada = float(ts_meio[janela][k] - n.start)
                    break
        out.append(dict(inicio=round(n.start, 3), nota=midi_to_name(n.midi, pt=True),
                        duracao=round(n.duration, 3),
                        acerto_app=round(acerto_rt, 1),
                        desvio_mediano=round(float(np.median(dev)), 1) if dev else None,
                        cantou=round(100 * sel_o.sum() / max(1, ((ts_off >= n.start + g) &
                                                                 (ts_off < n.end)).sum()), 1),
                        entrada_ms=round(1000 * entrada) if entrada is not None else None))
    return out


# ------------------------------------------------------------------ gráfico
def grafico(d: dict, i0: int, relogio, midi, lat: float, base: str) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    m, q, voz = d["meta"], d["q"], d["voz"]
    livre = m.get("oitava_livre", True)

    def na_oitava_da_nota(t, x):
        if not livre or math.isnan(x):
            return x
        n = voz.note_at(t) or min(voz.notes, key=lambda n: min(abs(n.start - t), abs(n.end - t)))
        return n.midi + cents_off(x, n.midi, True) / 100

    ts_off = relogio - lat
    off = np.array([na_oitava_da_nota(t, x) for t, x in zip(ts_off, midi)])
    ts_rt, mo = q["ts"][i0:], q["mostrada"][i0:]
    rt = np.array([na_oitava_da_nota(t, x) for t, x in zip(ts_rt, mo)])
    ini = max(0.0, min(n.start for n in voz.notes) - 1)
    fim = max(n.end for n in voz.notes) + 1
    if len(ts_rt):
        fim = min(fim, float(np.nanmax(ts_rt)) + 1)
    LINHA, POR_ARQ = 15.0, 6
    linhas = int(math.ceil((fim - ini) / LINHA))
    arquivos = []
    for a in range(0, linhas, POR_ARQ):
        k = min(POR_ARQ, linhas - a)
        fig, eixos = plt.subplots(k, 1, figsize=(14, 2.6 * k), squeeze=False)
        for j in range(k):
            ax = eixos[j, 0]
            x0 = ini + (a + j) * LINHA
            x1 = x0 + LINHA
            vis = [n for n in voz.notes if n.end > x0 and n.start < x1]
            for n in vis:
                ax.add_patch(plt.Rectangle((n.start, n.midi - 0.5), n.duration, 1.0,
                                           color="#f2c14e" if n.golden else "#d9d9d9", lw=0))
            s1 = (ts_off >= x0) & (ts_off < x1)
            s2 = (ts_rt >= x0) & (ts_rt < x1)
            ax.plot(ts_off[s1], off[s1], ".", ms=2.5, color="#222", label="sua voz (reanálise)")
            ax.plot(ts_rt[s2], rt[s2], "-", lw=1, color="#3b7dd8", alpha=0.8,
                    label="o que o app mostrou")
            alt = [n.midi for n in vis] or [60]
            ax.set_ylim(min(alt) - 4, max(alt) + 4)
            ax.set_xlim(x0, x1)
            ax.set_ylabel("MIDI")
            ax.grid(axis="y", color="#eee")
        eixos[0, 0].set_title(f"{m['musica']} — {m['nome_voz']} · latência {1000 * lat:.0f} ms"
                              f" · ±{m['tolerancia']:.0f} cents", fontsize=10)
        eixos[0, 0].legend(frameon=False, fontsize=8, loc="upper right")
        eixos[-1, 0].set_xlabel("tempo da música (s)")
        fig.tight_layout()
        nome = f"{base}_{a // POR_ARQ + 1}.png"
        fig.savefig(nome, dpi=95)
        plt.close(fig)
        arquivos.append(nome)
    return arquivos


# ------------------------------------------------------------------ principal
def comparar(pasta: str, desenhar: bool = True, verbose: bool = True) -> dict:
    d = carregar(pasta)
    m = d["meta"]
    pr = print if verbose else (lambda *a, **k: None)
    i0 = ultima_tomada(d)
    lat = m["latencia"]
    pr(f"\n{m['musica']} — {m['nome_voz']} ({m['instrumento']}) · {m['inicio']}"
       f" · versão {m.get('versao') or '?'}")
    pr(f"latência {1000 * lat:.0f} ms · tolerância ±{m['tolerancia']:.0f} cents"
       f" · nível {m.get('nivel') or '—'} · {len(d['audio']) / d['sr']:.0f} s gravados")
    if i0:
        pr(f"(analisando a última tomada, a partir do quadro {i0})")

    rq = ritmo_dos_quadros(d["q"], i0)
    cons = consistencia(d, i0)
    pr("\n1. O app analisou o áudio direito?")
    pr(f"   {rq['qps']:.0f} quadros/s · 95% dos intervalos até {rq['p95_ms']:.0f} ms · maior "
       f"{rq['max_ms']:.0f} ms · {rq['buracos']} buracos de mais de 50 ms")
    pr(f"   reanálise das mesmas amostras: {cons:.1f}% dos quadros com a mesma altura")

    relogio, midi = reanalisar(d, i0)
    ts_rt = d["q"]["ts"][i0:]
    mo = d["q"]["mostrada"][i0:]
    p_rt = pontuar(d, ts_rt, mo)
    p_off = pontuar(d, relogio - lat, midi)
    L, p_L, curva = melhor_latencia(d, relogio, midi)
    res = m.get("resultado", {})
    pr("\n2. A pontuação bate?")
    if res.get("precisao") is not None:
        pr(f"   app: precisão {res['precisao']:.1f}% (nota {res['nota']:.0f})"
           f"{'' if res.get('terminou') else ' — a música não chegou ao fim'}")
    pr(f"   refeita com os quadros do app: {p_rt:.1f}% · com a gravação inteira: {p_off:.1f}%")
    pr("\n3. A latência está certa?")
    pr(f"   configurada {1000 * lat:.0f} ms → {p_off:.1f}% · melhor para esta gravação: "
       f"{1000 * L:.0f} ms → {p_L:.1f}%")
    pr("   (a melhor costuma ficar ~25 ms acima da real: o app marca a altura no fim da janela"
       " de análise de 46 ms, e ela representa o meio)")
    if abs(L - lat) >= 0.05 and p_L - p_off >= 2:
        lado = "maior" if L > lat else "menor"
        pr(f"   ⚠️  {abs(L - lat) * 1000:.0f} ms {lado} daria +{p_L - p_off:.1f} pontos de precisão:"
           " recalibre (F3) — ou você está cantando "
           f"{'atrasado' if L > lat else 'adiantado'}.")
    else:
        pr("   ✅ a latência configurada está perto da melhor.")

    notas = por_nota(d, i0, relogio, midi, lat)
    entradas = [n["entrada_ms"] for n in notas if n["entrada_ms"] is not None]
    devs = [n["desvio_mediano"] for n in notas if n["desvio_mediano"] is not None]
    pr("\n4. Onde você errou?")
    if devs:
        pr(f"   desvio mediano das notas: {np.median(devs):+.0f} cents "
           f"({'acima' if np.median(devs) > 0 else 'abaixo'} da nota, em média); "
           f"{sum(abs(x) > m['tolerancia'] for x in devs)} de {len(devs)} notas fora de "
           f"±{m['tolerancia']:.0f}")
    if entradas:
        pr(f"   entrada nas notas (mediana): {np.median(entradas):+.0f} ms "
           "(negativo = antes do tempo)")
    piores = sorted([n for n in notas if n["desvio_mediano"] is not None],
                    key=lambda n: -abs(n["desvio_mediano"]))[:8]
    if piores:
        pr(f"   {'início':>7} {'nota':>6} {'desvio':>8} {'cantou':>7} {'app':>6} {'entrada':>8}")
        for n in piores:
            e = "—" if n["entrada_ms"] is None else f"{n['entrada_ms']:+d} ms"
            pr(f"   {n['inicio']:7.2f} {n['nota']:>6} {n['desvio_mediano']:+7.0f}¢ "
               f"{n['cantou']:6.0f}% {n['acerto_app']:5.0f}% {e:>8}")

    base = os.path.join(pasta, "comparacao")
    if notas:
        with open(base + "_notas.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(notas[0].keys()))
            w.writeheader(); w.writerows(notas)
    figs = grafico(d, i0, relogio, midi, lat, base) if desenhar else []
    pr(f"\nTabela por nota: {base}_notas.csv")
    for f in figs:
        pr(f"Gráfico: {f}")
    return dict(ritmo=rq, consistencia=cons, pontuacao_app=res.get("precisao"),
                pontuacao_quadros=p_rt, pontuacao_reanalise=p_off, melhor_latencia=L,
                pontuacao_melhor=p_L, notas=notas, graficos=figs)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pasta", help="pasta da sessão (criada por --gravar-sessao)")
    ap.add_argument("--sem-grafico", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.pasta, "sessao.json")):
        sys.exit(f"Não achei sessao.json em {a.pasta}")
    comparar(a.pasta, desenhar=not a.sem_grafico)


if __name__ == "__main__":
    main()
