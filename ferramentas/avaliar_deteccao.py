#!/usr/bin/env python3
"""Avalia a leitura de notas do OpenJam: o autofalante toca notas de afinação conhecida,
o microfone grava, e o detector do próprio OpenJam (YinDetector) analisa.

Cada nota sai com um desvio aleatório de até ±40 cents, então o erro medido é o do
detector + caminho de áudio, não o arredondamento para a nota mais próxima.

Mede, por nota:  % de quadros com altura detectada, erro mediano e p90 (cents),
erros de oitava, % de quadros "afinados" (o que a pontuação vê, ±50 cents) e o tempo
até reconhecer a nota. Mede também a latência de ida e volta (saída → microfone).

Uso (de qualquer pasta; os resultados vão para ferramentas/resultados/):
  python ferramentas/avaliar_deteccao.py --entrada "parte do nome do microfone"
  python ferramentas/avaliar_deteccao.py --entrada ... --timbre fraca --nome fraca
  python ferramentas/avaliar_deteccao.py --entrada ... --timbre pluck --detector guitarra --de E2 --ate E5
  python ferramentas/avaliar_deteccao.py --simular                    # sem áudio: sala simulada
Timbres: voz (harmônicos suaves), fraca (fundamental 15 dB abaixo do 2º harmônico),
         seno, pluck (corda pinçada que decai), vibrato (voz com vibrato ±40 cents a 5,5 Hz)
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import sys
import time

import numpy as np

NOTAS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
DUR, GAP, INICIO = 0.7, 0.25, 2.0          # nota, pausa, espera depois do sinal de sincronia
FRAME, HOP = 2048, 256
RESULTADOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resultados")

# o OpenJam está na pasta acima desta (ferramentas/ fica na raiz do repositório)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def nome_midi(s: str) -> int:
    s = s.strip().upper().replace("♯", "#")
    nome, oit = (s[:2], s[2:]) if len(s) > 2 and s[1] == "#" else (s[:1], s[1:])
    return NOTAS.index(nome) + 12 * (int(oit) + 1)


def nome(m: float) -> str:
    r = int(round(m))
    return f"{NOTAS[r % 12]}{r // 12 - 1}"


def hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


# ------------------------------------------------------------------ sinais de teste
def chirp(sr: int, dur: float = 0.08) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    f0, f1 = 800.0, 5000.0
    ph = 2 * np.pi * (f0 * t + (f1 - f0) * t ** 2 / (2 * dur))
    return (np.sin(ph) * np.hanning(len(t))).astype(np.float32)


def tom(m: float, sr: int, timbre: str) -> np.ndarray:
    t = np.arange(int(DUR * sr)) / sr
    f = hz(m)
    ph = 2 * np.pi * f * t
    if timbre == "vibrato":
        # frequência f·(1 + δ·sen(2π·5,5·t)), δ = ±40 cents; a fase é a integral disso
        dlt = 2 ** (0.4 / 12) - 1
        ph -= (f * dlt / 5.5) * np.cos(2 * np.pi * 5.5 * t)
    if timbre == "seno":
        w = np.sin(ph)
    elif timbre == "fraca":
        amps = [0.18, 1.0, 0.6, 0.4, 0.25, 0.15]
        w = sum(a * np.sin((k + 1) * ph) for k, a in enumerate(amps))
    elif timbre == "pluck":
        w = sum(abs(np.sin(np.pi * k * 0.18)) / k * np.sin(k * ph) * np.exp(-t * k * 1.5)
                for k in range(1, 9))
        w *= np.exp(-t / (0.9 * (110 / f) ** 0.35))
    else:                                           # voz / vibrato
        w = sum(0.8 ** k * np.sin((k + 1) * ph) for k in range(8))
    a = int(0.015 * sr)
    env = np.ones_like(t)
    if timbre != "pluck":
        env[:a] = np.linspace(0, 1, a)
    env[-a:] *= np.linspace(1, 0, a)
    w = w * env
    return (w / (np.abs(w).max() or 1)).astype(np.float32)


def montar(midis: list[float], sr: int, timbre: str, vol: float):
    sync = chirp(sr)
    total = INICIO + len(midis) * (DUR + GAP) + 1.0
    x = np.zeros(int(total * sr), np.float32)
    x[: len(sync)] = sync * 0.5
    inicios = []
    for i, m in enumerate(midis):
        t0 = INICIO + i * (DUR + GAP)
        s = tom(m, sr, timbre)
        k = int(t0 * sr)
        x[k:k + len(s)] += s
        inicios.append(t0)
    return x * vol, sync, inicios


# ------------------------------------------------------------------ tocar e gravar
def tocar_gravar(x: np.ndarray, sr: int, entrada, saida) -> np.ndarray:
    import sounddevice as sd
    info_in = sd.query_devices(entrada, "input")
    info_out = sd.query_devices(saida, "output")
    print(f"Saída:   {info_out['name']}\nEntrada: {info_in['name']}")
    blocos = []

    def cb(indata, frames, t, status):
        blocos.append(indata[:, 0].copy())

    with sd.InputStream(device=entrada, samplerate=sr, channels=1, dtype="float32",
                        blocksize=512, callback=cb):
        time.sleep(0.5)
        blocos.clear()
        print(f"Tocando {len(x) / sr:.0f} s de teste... (silêncio na sala, por favor)")
        sd.play(x, sr, device=saida, blocking=True)
        time.sleep(0.6)
    return np.concatenate(blocos)


def simular(x: np.ndarray, sr: int, rng) -> np.ndarray:
    """Sala de mentira: 35 ms de atraso, alto-falante sem graves (< 150 Hz), eco, ruído."""
    from numpy.fft import irfft, rfft, rfftfreq
    n = len(x) + sr
    X = rfft(x, n)
    f = rfftfreq(n, 1 / sr)
    X *= (f / 150) ** 2 / (1 + (f / 150) ** 2) / (1 + (f / 9000) ** 4)       # passa-faixa
    y = irfft(X, n)
    ir = np.zeros(int(0.3 * sr)); ir[0] = 1
    k = rng.integers(200, len(ir), 40); ir[k] += rng.normal(0, 0.12, 40) * np.exp(-k / (0.08 * sr))
    y = np.convolve(y, ir)[: n]
    d = int(0.035 * sr)
    y = np.r_[np.zeros(d), y][: n]
    return (y + rng.normal(0, 10 ** (-62 / 20), n)).astype(np.float32)


# ------------------------------------------------------------------ análise
def latencia(rec: np.ndarray, sync: np.ndarray, sr: int) -> float:
    janela = rec[: int((INICIO - 0.1) * sr)]      # até ~1,9 s (caixas Bluetooth passam de 0,5 s)
    n = 1 << (len(janela) + len(sync)).bit_length()
    cc = np.fft.irfft(np.fft.rfft(janela, n) * np.conj(np.fft.rfft(sync, n)), n)[: len(janela)]
    return int(np.argmax(np.abs(cc))) / sr


def detector(tipo: str, sr: int):
    from openjam.pitch import YinDetector
    if tipo == "guitarra":
        from openjam.guitar import guitar_detector
        return guitar_detector(sr)
    return YinDetector(sr, threshold=0.15, min_rms=0.008)       # o mesmo do canto no app


def analisar(rec, sr, midis, inicios, lat, det, tol):
    linhas = []
    for m, t0 in zip(midis, inicios):
        a, b = t0 + lat, t0 + lat + DUR
        recentes, quadros = [], []
        i = int((a - 0.05) * sr)
        while i + FRAME <= min(len(rec), int((b + 0.05) * sr)):
            tc = (i + FRAME / 2) / sr - lat - t0          # centro do quadro, em relação à nota
            r = det.detect(rec[i:i + FRAME])
            mm = r.midi if (r.hz and r.confidence > 0.5) else None
            recentes = (recentes + [mm])[-5:]              # mesma suavização do app.py
            val = [p for p in recentes if p is not None]
            suave = float(np.median(val[-3:])) if mm is not None and val else None
            te = tc + FRAME / 2 / sr                       # fim do quadro = quando o app o vê
            quadros.append((tc, suave, te))
            i += HOP
        # avalia só quadros totalmente dentro da nota (como a pontuação faz com a nota esperada)
        dentro = [(tc, p) for tc, p, _ in quadros if FRAME / 2 / sr <= tc <= DUR - FRAME / 2 / sr]
        det_ = [(tc, (p - m) * 100) for tc, p in dentro if p is not None]
        erros = np.array([c for _, c in det_]) if det_ else np.array([])
        oit = int(np.sum(np.abs(erros) > 600)) if len(erros) else 0
        finos = erros[np.abs(erros) < 300] if len(erros) else erros
        acerto = int(np.sum(np.abs(erros) <= tol)) if len(erros) else 0
        # tempo real até o app mostrar a nota certa: o app analisa as últimas FRAME amostras,
        # então conta a partir do fim do quadro (inclui o atraso da janela de 46 ms)
        rec_t = next((te for tc, p, te in quadros if p is not None and te >= 0
                      and abs((p - m) * 100) <= tol), None)
        linhas.append(dict(
            nota=nome(m), alvo_hz=round(hz(m), 2), desvio_tocado=round((m - round(m)) * 100),
            detectado=round(100 * len(det_) / max(1, len(dentro))),
            afinado=round(100 * acerto / max(1, len(dentro))),
            erro_med=round(float(np.median(finos)), 1) if len(finos) else None,
            erro_p90=round(float(np.percentile(np.abs(finos), 90)), 1) if len(finos) else None,
            oitava=oit,
            reconhece_ms=round(rec_t * 1000) if rec_t is not None else None))
    return linhas


def relatorio(linhas, lat, tol, saida_csv):
    print(f"\nLatência de ida e volta (alto-falante → microfone): {lat * 1000:.0f} ms")
    print("  → é a ordem de grandeza para --latencia / calibração (F3) quando usar caixas.")
    if lat > INICIO - 0.15:
        print("  ⚠️  No limite da busca: a latência real pode ser maior e a tabela, inválida.")
    print()
    print(f"{'nota':>5} {'Hz':>7} {'tocado':>7} {'detect.':>8} {'afinado':>8} "
          f"{'erro med':>9} {'p90':>6} {'oitava':>7} {'reconhece':>10}")
    for l in linhas:
        em = "—" if l["erro_med"] is None else f"{l['erro_med']:+.1f}"
        p9 = "—" if l["erro_p90"] is None else f"{l['erro_p90']:.1f}"
        rc = "—" if l["reconhece_ms"] is None else f"{l['reconhece_ms']} ms"
        flag = "" if l["afinado"] >= 80 else "  ⚠️"
        print(f"{l['nota']:>5} {l['alvo_hz']:>7.1f} {l['desvio_tocado']:>+6d}¢ {l['detectado']:>7d}% "
              f"{l['afinado']:>7d}% {em:>9} {p9:>6} {l['oitava']:>7d} {rc:>10}{flag}")
    af = np.array([l["afinado"] for l in linhas])
    errs = [l["erro_p90"] for l in linhas if l["erro_p90"] is not None]
    rts = [l["reconhece_ms"] for l in linhas if l["reconhece_ms"] is not None]
    print(f"\nResumo: {np.mean(af):.0f}% dos quadros dentro de ±{tol:.0f} cents "
          f"| notas com ≥80% afinado: {int(np.sum(af >= 80))}/{len(linhas)}"
          f" | erro p90 típico: {np.median(errs):.1f} cents" if errs else "")
    if rts:
        print(f"Tempo até reconhecer (mediana): {np.median(rts):.0f} ms depois de a nota chegar ao"
              " microfone (já descontada a latência; inclui a janela de análise)")
    ruins = [l["nota"] for l in linhas if l["afinado"] < 80]
    if ruins:
        print(f"Notas com problema: {', '.join(ruins)}")
        graves = [l for l in linhas if l["afinado"] < 80 and l["alvo_hz"] < 150]
        if graves and len(graves) == len(ruins):
            print("  Só as graves: alto-falantes pequenos quase não reproduzem graves — teste com"
                  " uma caixa maior ou --timbre fraca para ver se é a caixa ou o detector.")
    with open(saida_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader(); w.writerows(linhas)
    print(f"Tabela salva em {saida_csv}")


def grafico(linhas, caminho, titulo):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    x = np.arange(len(linhas))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    a1.bar(x, [l["afinado"] for l in linhas], color="#3b7dd8")
    a1.axhline(80, color="#999", lw=0.8, ls="--")
    a1.set_ylabel("% quadros afinados"); a1.set_ylim(0, 105); a1.set_title(titulo)
    med = [np.nan if l["erro_med"] is None else l["erro_med"] for l in linhas]
    p90 = [np.nan if l["erro_p90"] is None else l["erro_p90"] for l in linhas]
    a2.plot(x, med, "o-", label="erro mediano", color="#3b7dd8")
    a2.plot(x, p90, "s--", label="|erro| p90", color="#d8833b")
    a2.axhline(0, color="#999", lw=0.8)
    a2.set_ylabel("cents"); a2.legend(frameon=False)
    a2.set_xticks(x); a2.set_xticklabels([l["nota"] for l in linhas], rotation=90, fontsize=8)
    fig.tight_layout(); fig.savefig(caminho, dpi=110)
    print(f"Gráfico salvo em {caminho}")


def executar(timbre="voz", tipo_detector="voz", de="A2", ate="A5", passo=1, tolerancia=50.0,
             simulado=False, entrada=None, saida=None, volume=0.3, taxa=48000, semente=7):
    """Toca (ou simula), grava e analisa. Devolve (gravação, latência_s, linhas por nota)."""
    det = detector(tipo_detector, taxa)
    rng = np.random.default_rng(semente)
    base = list(range(nome_midi(de), nome_midi(ate) + 1, passo))
    midis = [m + rng.uniform(-0.4, 0.4) for m in base]          # desvio de até ±40 cents
    x, sync, inicios = montar(midis, taxa, timbre, volume)
    rec = simular(x, taxa, rng) if simulado else tocar_gravar(x, taxa, entrada, saida)
    lat = latencia(rec, sync, taxa)
    return rec, lat, analisar(rec, taxa, midis, inicios, lat, det, tolerancia)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entrada", help="microfone: índice ou parte do nome")
    ap.add_argument("--saida", help="alto-falante: índice ou parte do nome (padrão: o do sistema)")
    ap.add_argument("--de", default="A2", help="nota mais grave (padrão A2)")
    ap.add_argument("--ate", default="A5", help="nota mais aguda (padrão A5)")
    ap.add_argument("--passo", type=int, default=1, help="semitons entre notas (padrão 1)")
    ap.add_argument("--timbre", default="voz", choices=["voz", "fraca", "seno", "pluck", "vibrato"])
    ap.add_argument("--detector", default="voz", choices=["voz", "guitarra"])
    ap.add_argument("--tolerancia", type=float, default=50.0, help="cents (padrão 50)")
    ap.add_argument("--volume", type=float, default=0.3, help="0–1 (padrão 0,3)")
    ap.add_argument("--taxa", type=int, default=48000)
    ap.add_argument("--simular", action="store_true", help="sem áudio: sala simulada")
    ap.add_argument("--nome", default="deteccao",
                    help="nome dos arquivos de saída (vão para ferramentas/resultados/)")
    a = ap.parse_args()

    disp = lambda d: int(d) if d and d.isdigit() and len(d) <= 3 else d
    rec, lat, linhas = executar(a.timbre, a.detector, a.de, a.ate, a.passo, a.tolerancia,
                                a.simular, disp(a.entrada), disp(a.saida), a.volume, a.taxa)
    pico = float(np.abs(rec).max())
    if pico >= 0.99:
        print("⚠️  O microfone saturou: baixe --volume ou o volume da caixa.")
    elif pico < 0.02:
        print("⚠️  Gravação muito baixa: aumente --volume / o volume da caixa, ou confira --entrada.")

    os.makedirs(RESULTADOS, exist_ok=True)
    base = os.path.join(RESULTADOS, a.nome)
    relatorio(linhas, lat, a.tolerancia, f"{base}.csv")
    grafico(linhas, f"{base}.png",
            f"timbre {a.timbre} · detector {a.detector} · ±{a.tolerancia:.0f} cents")
    import wave
    with wave.open(f"{base}.wav", "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(a.taxa)
        f.writeframes((np.clip(rec, -1, 1) * 32767).astype("<i2").tobytes())
    print(f"Gravação salva em {base}.wav")


if __name__ == "__main__":
    main()
