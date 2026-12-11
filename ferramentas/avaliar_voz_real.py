#!/usr/bin/env python3
"""Leitura de notas com VOZ HUMANA de verdade, comparada com a altura anotada por músicos.

Usa o vocadito (40 trechos de canto solo, 7 idiomas, cantores de vários níveis, curva de f0
anotada; CC BY 4.0 — Bittner et al., Spotify/IRCAM, 2021, https://zenodo.org/records/5578807).
Na 1ª vez baixa o zip (58 MB) para ferramentas/dados/ (fora do git).

Dois modos:
  direto (padrão)       arquivo → detector: mede só o detector + a suavização do app
  --entrada/--saida     arquivo → caixa → sala → microfone → detector: mede o caminho todo

Assim dá para separar o que é variação da própria voz (está na anotação) do que é erro do
detector (não está), e comparar suavizações:
  bruto      YIN sem suavização (confiança > 0,5)
  app        o que o app faz hoje: mediana dos 3 últimos válidos (janela de 5)
  continua   candidata: histerese de voz/silêncio + mediana de 3 quadros SEGUIDOS (nunca
             mistura a nota de antes de uma pausa)

Métricas por trecho (quadros a cada 1/60 s, como o app a 60 fps):
  pontuação    % dos quadros dentro das NOTAS anotadas a ±50 cents da nota (oitava livre):
               o que o app daria de nota a esse cantor
  voz pega     % dos quadros cantados (pela anotação) em que o detector deu uma altura
  falso        % dos quadros SEM canto em que o detector inventou uma altura
  certo        % dos quadros cantados com altura a até ±50 cents da anotação
  oitava       % dos quadros cantados com erro de ~1 oitava (ou mais)
  ruído        desvio-padrão (cents) do erro nos quadros certos: o "tremido" que o detector
               põe por cima da voz
  saltos/s     saltos de >100 cents entre quadros seguidos que a anotação NÃO tem

Uso:
  python ferramentas/avaliar_voz_real.py                      # direto, os 40 trechos
  python ferramentas/avaliar_voz_real.py --entrada "lapela" --trechos 10
  python ferramentas/avaliar_voz_real.py --dados PASTA         # vocadito já extraído
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import os
import re
import sys
import urllib.request
import zipfile

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import avaliar_deteccao as ad      # noqa: E402  (chirp, tocar_gravar, detector, RESULTADOS)

URL = "https://zenodo.org/records/5578807/files/vocadito.zip?download=1"
MD5 = "dea40fd18f14d899643c4ba221b33a46"
DADOS = os.path.join(AQUI, "dados")
FRAME = 2048
METODOS = ["bruto", "app", "continua"]


# ------------------------------------------------------------------ dados
def baixar(destino: str) -> str:
    """Baixa e extrai o vocadito (se ainda não estiver lá). Devolve a pasta extraída."""
    pasta = os.path.join(destino, "vocadito")
    if glob.glob(os.path.join(pasta, "**", "*.wav"), recursive=True):
        return pasta
    os.makedirs(destino, exist_ok=True)
    zp = os.path.join(destino, "vocadito.zip")
    if not os.path.exists(zp):
        print(f"Baixando o vocadito (58 MB) de {URL} ...")
        tmp = zp + ".parcial"

        def prog(n, bs, total):
            if total > 0:
                print(f"   {min(100, 100 * n * bs / total):5.1f}%", end="\r", flush=True)
        urllib.request.urlretrieve(URL, tmp, prog)
        os.replace(tmp, zp)
        print()
    h = hashlib.md5(open(zp, "rb").read()).hexdigest()
    if h != MD5:
        sys.exit(f"O arquivo baixado não confere (md5 {h}). Apague {zp} e tente de novo.")
    with zipfile.ZipFile(zp) as z:
        z.extractall(pasta)
    return pasta


def trechos(pasta: str) -> list[tuple[str, str, str]]:
    """[(id, wav, csv de f0)] — acha os arquivos pelo nome, seja qual for a subpasta."""
    lixo = lambda c: "__MACOSX" in c or os.path.basename(c).startswith("._")
    wavs = sorted(w for w in glob.glob(os.path.join(pasta, "**", "*.wav"), recursive=True)
                  if not lixo(w))
    csvs = [c for c in glob.glob(os.path.join(pasta, "**", "*.csv"), recursive=True) if not lixo(c)]
    out = []
    for w in wavs:
        tid = os.path.splitext(os.path.basename(w))[0]
        f0 = [c for c in csvs if re.search(rf"(^|[^0-9]){re.escape(tid)}_f0\.csv$",
                                           os.path.basename(c), re.I)]
        if f0:
            out.append((tid, w, f0[0]))
    num = lambda t: int(re.findall(r"\d+", t[0])[-1]) if re.findall(r"\d+", t[0]) else 0
    return sorted(out, key=num)


def ler_audio(caminho: str) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(caminho, dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


def ler_f0(caminho: str) -> tuple[np.ndarray, np.ndarray]:
    d = np.genfromtxt(caminho, delimiter=",")
    d = d[~np.isnan(d).any(axis=1)]
    return d[:, 0], d[:, 1]


def nota_em(t: np.ndarray, f0_csv: str) -> np.ndarray:
    """Nota anotada (anotador 1) em cada instante, em MIDI (NaN fora das notas)."""
    caminho = re.sub(r"_f0\.csv$", "_notesA1.csv", f0_csv).replace("F0", "Notes")
    out = np.full(len(t), np.nan)
    if not os.path.exists(caminho):
        return out
    for ini, hzv, dur in np.atleast_2d(np.genfromtxt(caminho, delimiter=",")):
        if hzv > 0:
            out[(t >= ini) & (t < ini + dur)] = 69 + 12 * np.log2(hzv / 440)
    return out


def f0_em(t: np.ndarray, at: np.ndarray, af: np.ndarray) -> np.ndarray:
    """Anotação nos instantes t, em MIDI (NaN = sem canto). Só interpola entre vozeados."""
    i = np.clip(np.searchsorted(at, t), 1, len(at) - 1)
    a, b = af[i - 1], af[i]
    w = (t - at[i - 1]) / np.maximum(at[i] - at[i - 1], 1e-9)
    ok = (a > 0) & (b > 0) & (t >= at[0]) & (t <= at[-1])
    hzv = np.where(ok, a * (1 - w) + b * w, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        return 69 + 12 * np.log2(hzv / 440)


# ------------------------------------------------------------------ detecção
def detectar(x: np.ndarray, sr: int, det) -> tuple[np.ndarray, dict]:
    """Quadros a cada 1/60 s (como o app). Devolve (tempos dos centros, {método: midi|NaN})."""
    hop = int(round(sr / 60))
    starts = np.arange(0, max(1, len(x) - FRAME), hop)
    t = (starts + FRAME / 2) / sr
    bruto = np.full(len(starts), np.nan)
    conf = np.zeros(len(starts))
    for k, i in enumerate(starts):
        r = det.detect(x[i:i + FRAME])
        if r.hz:
            bruto[k], conf[k] = 69 + 12 * np.log2(r.hz / 440), r.confidence
    # app.py: m = midi se confiança > 0,5; mediana dos 3 últimos válidos numa janela de 5
    app = np.full(len(starts), np.nan)
    rec = []
    for k in range(len(starts)):
        m = bruto[k] if conf[k] > 0.5 else np.nan
        rec = (rec + [m])[-5:]
        val = [p for p in rec if not np.isnan(p)]
        if not np.isnan(m) and val:
            app[k] = float(np.median(val[-3:]))
    # candidata: histerese (entra > 0,6, sai < 0,4) + mediana de até 3 quadros SEGUIDOS
    cont = np.full(len(starts), np.nan)
    ligado, seq = False, []
    for k in range(len(starts)):
        c = conf[k] if not np.isnan(bruto[k]) else 0.0
        ligado = c > 0.6 if not ligado else c >= 0.4
        if not ligado:
            seq = []
            continue
        seq = (seq + [bruto[k]])[-3:]
        cont[k] = float(np.median(seq))
    return t, {"bruto": np.where(conf > 0.5, bruto, np.nan), "app": app, "continua": cont}


def metricas(ref: np.ndarray, est: np.ndarray, hop_s: float, nota=None) -> dict:
    cantado = ~np.isnan(ref)
    tem = ~np.isnan(est)
    n_c, n_s = max(1, cantado.sum()), max(1, (~cantado).sum())
    err = (est - ref) * 100
    ambos = cantado & tem
    certo = ambos & (np.abs(err) <= 50)
    oit = ambos & (np.abs(err) >= 600)
    # saltos espúrios: o detector pula >100 cents entre quadros seguidos e a anotação não
    d_est = np.abs(np.diff(est)) * 100
    d_ref = np.abs(np.diff(ref)) * 100
    seg = ~np.isnan(d_est) & ~np.isnan(d_ref)
    saltos = int(np.sum(seg & (d_est > 100) & (d_ref < 50)))
    # como o app pontua: quadros dentro das notas anotadas, oitava livre, ±50 cents
    if nota is not None and (~np.isnan(nota)).any():
        en = (est - nota) * 100
        en = (en + 600) % 1200 - 600
        na = ~np.isnan(nota)
        pont = 100 * np.sum(na & ~np.isnan(est) & (np.abs(en) <= 50)) / na.sum()
    else:
        pont = float("nan")
    return dict(
        pontuacao=pont,
        voz_pega=100 * ambos.sum() / n_c,
        falso=100 * (tem & ~cantado).sum() / n_s,
        certo=100 * certo.sum() / n_c,
        oitava=100 * oit.sum() / n_c,
        ruido=float(np.std(err[certo])) if certo.sum() > 2 else float("nan"),
        saltos_s=saltos / max(1e-9, cantado.sum() * hop_s),
    )


# ------------------------------------------------------------------ caixa → microfone
def pela_caixa(audios: list[np.ndarray], sr: int, entrada, saida, simular: bool):
    """Toca os trechos em sequência (com sinal de sincronia) e devolve cada trecho gravado,
    já alinhado pela latência medida."""
    sync = ad.chirp(sr)
    pausa = int(0.8 * sr)
    partes, inicios, pos = [np.zeros(int(2.0 * sr), np.float32)], [], int(2.0 * sr)
    partes[0][: len(sync)] = sync * 0.5
    for a in audios:
        a = a / max(1e-6, np.abs(a).max()) * 0.5
        inicios.append(pos)
        partes += [a.astype(np.float32), np.zeros(pausa, np.float32)]
        pos += len(a) + pausa
    x = np.concatenate(partes)
    rec = ad.simular(x, sr, np.random.default_rng(3)) if simular else \
        ad.tocar_gravar(x, sr, entrada, saida)
    janela = rec[: int(1.9 * sr)]
    n = 1 << (len(janela) + len(sync)).bit_length()
    cc = np.fft.irfft(np.fft.rfft(janela, n) * np.conj(np.fft.rfft(sync, n)), n)[: len(janela)]
    lat = int(np.argmax(np.abs(cc)))
    print(f"Latência de ida e volta: {1000 * lat / sr:.0f} ms")
    return rec, [rec[i + lat: i + lat + len(a)] for i, a in zip(inicios, audios)]


# ------------------------------------------------------------------ relatório
def grafico(casos, caminho):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    fig, eixos = plt.subplots(len(casos), 1, figsize=(12, 3.2 * len(casos)), squeeze=False)
    for ax, (tid, t, ref, est, m) in zip(eixos[:, 0], casos):
        ax.plot(t, ref, color="#222", lw=2.2, label="anotação (voz real)")
        ax.plot(t, est["bruto"], ".", ms=3, color="#bbb", label="YIN bruto")
        ax.plot(t, est["app"], color="#d8833b", lw=1.2, label="app hoje")
        ax.plot(t, est["continua"], color="#3b7dd8", lw=1.2, label="candidata")
        ok = ~np.isnan(ref)
        if ok.any():
            lo, hi = np.nanmin(ref) - 4, np.nanmax(ref) + 4
            ax.set_ylim(lo, hi)
            ax.set_xlim(t[ok].min() - 0.3, t[ok].max() + 0.3)
        ax.set_title(f"{tid} — app: {m['certo']:.0f}% certo, {m['saltos_s']:.1f} saltos/s, "
                     f"ruído ±{m['ruido']:.0f} cents", fontsize=10)
        ax.set_ylabel("MIDI")
    eixos[0, 0].legend(frameon=False, fontsize=8, ncol=4, loc="upper right")
    eixos[-1, 0].set_xlabel("s")
    fig.tight_layout(); fig.savefig(caminho, dpi=100)
    print(f"Gráfico dos piores trechos: {caminho}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", help="pasta com o vocadito extraído (padrão: baixa em ferramentas/dados)")
    ap.add_argument("--trechos", type=int, default=0, help="usar só os N primeiros (padrão: todos)")
    ap.add_argument("--entrada", help="microfone: toca pela caixa e grava (índice ou parte do nome)")
    ap.add_argument("--saida", help="caixa (padrão: a do sistema)")
    ap.add_argument("--simular", action="store_true", help="caixa e sala simuladas, sem áudio")
    ap.add_argument("--nome", default="voz_real", help="nome dos arquivos em ferramentas/resultados/")
    a = ap.parse_args()

    pasta = a.dados or baixar(DADOS)
    lista = trechos(pasta)
    if not lista:
        sys.exit(f"Não achei pares .wav + _f0.csv em {pasta}.")
    if a.trechos:
        lista = lista[: a.trechos]

    audios, srs = zip(*[ler_audio(w) for _, w, _ in lista])
    sr = srs[0]
    if any(s != sr for s in srs):
        sys.exit("Os trechos têm taxas de amostragem diferentes; não previsto.")
    disp = lambda d: int(d) if d and d.isdigit() and len(d) <= 3 else d
    if a.entrada or a.simular:
        modo = "caixa → microfone" + (" (simulado)" if a.simular else "")
        print(f"Tocando {len(lista)} trechos ({sum(len(x) for x in audios) / sr:.0f} s) pela caixa...")
        rec, audios = pela_caixa(list(audios), sr, disp(a.entrada), disp(a.saida), a.simular)
        import soundfile as sf
        os.makedirs(ad.RESULTADOS, exist_ok=True)
        sf.write(os.path.join(ad.RESULTADOS, f"{a.nome}.flac"), rec, sr)
        print(f"Gravação: {os.path.join(ad.RESULTADOS, a.nome)}.flac")
    else:
        modo = "direto (arquivo → detector)"

    det = ad.detector("voz", sr)
    hop_s = round(sr / 60) / sr
    linhas, casos, soma = [], [], {m: [] for m in METODOS}
    print(f"\nModo: {modo} · {len(lista)} trechos · tolerância ±50 cents\n")
    print(f"{'trecho':<14} {'voz pega':>8} {'falso':>6} {'certo':>6} {'oitava':>7} "
          f"{'ruído':>7} {'saltos/s':>8}   (suavização do app)")
    for (tid, _, fcsv), x in zip(lista, audios):
        t, est = detectar(x, sr, det)
        ref = f0_em(t, *ler_f0(fcsv))
        ms = {m: metricas(ref, est[m], hop_s, nota_em(t, fcsv)) for m in METODOS}
        for m in METODOS:
            soma[m].append((ms[m], np.sum(~np.isnan(ref))))
            linhas.append(dict(trecho=tid, metodo=m, **{k: round(v, 2) for k, v in ms[m].items()}))
        g = ms["app"]
        print(f"{tid:<14} {g['voz_pega']:7.0f}% {g['falso']:5.0f}% {g['certo']:5.0f}% "
              f"{g['oitava']:6.1f}% {g['ruido']:6.1f}¢ {g['saltos_s']:8.2f}")
        casos.append((tid, t, ref, est, g))

    print("\nTotal (ponderado pelos quadros cantados de cada trecho):")
    print(f"{'suavização':<11} {'pontuação':>9} {'voz pega':>8} {'falso':>6} {'certo':>6} "
          f"{'oitava':>7} {'ruído':>7} {'saltos/s':>8}")
    for m in METODOS:
        w = np.array([n for _, n in soma[m]], float)
        med = lambda k: float(np.nansum([d[k] * n for d, n in soma[m]]) /
                              np.sum(w[[not np.isnan(d[k]) for d, _ in soma[m]]]))
        print(f"{m:<11} {med('pontuacao'):8.1f}% {med('voz_pega'):7.1f}% {med('falso'):5.1f}% {med('certo'):5.1f}% "
              f"{med('oitava'):6.2f}% {med('ruido'):6.1f}¢ {med('saltos_s'):8.2f}")

    os.makedirs(ad.RESULTADOS, exist_ok=True)
    base = os.path.join(ad.RESULTADOS, a.nome)
    with open(f"{base}.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        wr.writeheader(); wr.writerows(linhas)
    print(f"\nTabela completa (os 3 métodos): {base}.csv")
    piores = sorted(casos, key=lambda c: c[4]["certo"])[:3]
    grafico(piores, f"{base}.png")
    print("\n'pontuação' = quadros das notas anotadas a ±50 cents da nota, oitava livre (o que o")
    print("app conta); 'certo' = a ±50 cents da curva real da voz (o detector acompanha a voz?).")
    print("Como ler: 'certo' baixo com 'ruído' e 'saltos' baixos = a voz é que varia (o detector")
    print("acompanha); 'saltos' e 'oitava' altos = o detector é que está errando.")


if __name__ == "__main__":
    main()
