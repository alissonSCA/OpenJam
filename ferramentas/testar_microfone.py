#!/usr/bin/env python3
"""Testa um microfone e avalia a qualidade do áudio para uso no OpenJam.

Não depende do OpenJam: pode ser copiado e rodado sozinho.

Grava 3 trechos guiados e mostra um diagnóstico:
  1. SILÊNCIO (3 s)       -> ruído de fundo, zumbido de rede (50/60 Hz), noise gate
  2. FALA (6 s)           -> nível, relação sinal/ruído, picos/clipping, banda de frequência
  3. VOGAL "AAAA" (4 s)   -> estabilidade da altura (o que o afinador/pontuação vai ver)

Uso:
  python ferramentas/testar_microfone.py --listar                 # lista as entradas de áudio
  python ferramentas/testar_microfone.py --dispositivo "nome"     # testa (parte do nome ou número)
  python ferramentas/testar_microfone.py --arquivo gravacao.wav   # reanalisa uma gravação dele

Requer: pip install numpy sounddevice   (Linux: sudo apt install libportaudio2)
"""
from __future__ import annotations

import argparse
import math
import sys
import time
import os
import wave

import numpy as np

RESULTADOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resultados")

FASES = [("silencio", 3.0, "Fique em SILÊNCIO (não mexa no microfone)"),
         ("fala", 6.0, "FALE normalmente, como numa conversa (conte de 1 a 20, por exemplo)"),
         ("vogal", 4.0, "Cante um \"AAAA\" longo e confortável, numa nota só")]
NOTAS = ["Dó", "Dó#", "Ré", "Ré#", "Mi", "Fá", "Fá#", "Sol", "Sol#", "Lá", "Lá#", "Si"]


# ------------------------------------------------------------------ utilidades
def db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-10))


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) if len(x) else 0.0


def quadros(x: np.ndarray, sr: int, ms: float = 50.0) -> np.ndarray:
    n = int(sr * ms / 1000)
    k = len(x) // n
    return x[: k * n].reshape(k, n)


def ok(b: bool) -> str:
    return "✅" if b else "⚠️ "


def nome_nota(hz: float) -> str:
    m = 69 + 12 * math.log2(hz / 440)
    r = int(round(m))
    return f"{NOTAS[r % 12]}{r // 12 - 1} ({(m - r) * 100:+.0f} cents)"


# ------------------------------------------------------------------ YIN (altura)
def yin(x: np.ndarray, sr: int, fmin: float = 60, fmax: float = 1100, lim: float = 0.15):
    """Devolve (hz, confiança) ou (None, 0). Mesmo método do OpenJam (pitch.py)."""
    x = x.astype(np.float64) - x.mean()
    tmin, tmax = max(2, int(sr / fmax)), int(sr / fmin)
    w = len(x) - tmax
    if w <= tmax:
        return None, 0.0
    d = np.array([np.sum((x[:w] - x[t:t + w]) ** 2) for t in range(tmax + 1)])
    c = np.ones_like(d)
    c[1:] = d[1:] * np.arange(1, len(d)) / np.maximum(np.cumsum(d[1:]), 1e-12)
    abaixo = np.nonzero(c[tmin:] < lim)[0]
    if not len(abaixo):
        return None, 0.0
    t = abaixo[0] + tmin
    while t + 1 < len(c) and c[t + 1] < c[t]:
        t += 1
    a, b, cc = c[t - 1], c[t], c[t + 1] if t + 1 < len(c) else c[t]
    den = a - 2 * b + cc
    sh = 0.5 * (a - cc) / den if abs(den) > 1e-12 else 0.0
    return sr / (t + sh), float(1 - c[t])


# ------------------------------------------------------------------ gravação
def gravar(dispositivo, taxa: int | None) -> tuple[np.ndarray, int, dict]:
    import sounddevice as sd

    info = sd.query_devices(dispositivo, "input")
    sr = int(taxa or info["default_samplerate"])
    canais = min(2, int(info["max_input_channels"]))
    print(f"\nDispositivo: {info['name']}")
    print(f"Entradas: {info['max_input_channels']} | taxa: {sr} Hz | gravando {canais} canal(is)")

    blocos, problemas = [], {"overflow": 0}

    def cb(indata, frames, t, status):
        if status.input_overflow:
            problemas["overflow"] += 1
        blocos.append(indata.copy())

    partes = []
    with sd.InputStream(device=dispositivo, samplerate=sr, channels=canais,
                        dtype="float32", blocksize=512, callback=cb) as st:
        problemas["latencia_ms"] = st.latency * 1000
        time.sleep(0.5)                      # descarta o começo (alguns receptores "estalam")
        for nome, dur, instrucao in FASES:
            print(f"\n▶ {instrucao}")
            for s in (3, 2, 1):
                print(f"   começa em {s}...", end="\r", flush=True)
                time.sleep(1)
            blocos.clear()
            print(f"   🔴 gravando {dur:.0f} s...      ", flush=True)
            t0 = time.time()
            while time.time() - t0 < dur:
                nivel = rms(blocos[-1]) if blocos else 0.0
                barra = "█" * int(max(0, db(nivel) + 60) / 2)
                print(f"   {db(nivel):6.1f} dBFS |{barra:<30}|", end="\r", flush=True)
                time.sleep(0.05)
            print(" " * 60, end="\r")
            x = np.concatenate(blocos) if blocos else np.zeros((0, canais), np.float32)
            partes.append(x[: int(dur * sr)])
    return np.concatenate(partes), sr, problemas


def salvar_wav(caminho: str, x: np.ndarray, sr: int) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(caminho, "wb") as f:
        f.setnchannels(x.shape[1]); f.setsampwidth(2); f.setframerate(sr)
        f.writeframes(pcm.tobytes())


def ler_wav(caminho: str) -> tuple[np.ndarray, int]:
    with wave.open(caminho, "rb") as f:
        sr, nc, sw = f.getframerate(), f.getnchannels(), f.getsampwidth()
        raw = f.readframes(f.getnframes())
    tipo = {1: np.uint8, 2: "<i2", 4: "<i4"}[sw]
    x = np.frombuffer(raw, tipo).astype(np.float32).reshape(-1, nc)
    if sw == 1:
        x = (x - 128) / 128
    else:
        x /= float(2 ** (8 * sw - 1))
    return x, sr


# ------------------------------------------------------------------ análise
def analisar(x: np.ndarray, sr: int, problemas: dict) -> None:
    lim = np.cumsum([0] + [int(d * sr) for _, d, _ in FASES])
    print("\n" + "=" * 64 + "\n DIAGNÓSTICO\n" + "=" * 64)

    # --- canais
    if x.shape[1] == 2:
        a, b = x[:, 0], x[:, 1]
        ra, rb = rms(a), rms(b)
        if np.allclose(a, b, atol=1e-4):
            print("Canais: estéreo, mas os dois são iguais (mono duplicado) — normal. Use o canal 1.")
        elif min(ra, rb) < max(ra, rb) * 0.05:
            vivo = 1 if ra > rb else 2
            print(f"Canais: só o canal {vivo} tem som. No OpenJam use --canais {vivo}.")
        else:
            print("Canais: os dois têm sinais diferentes (2 transmissores?). Analisando o canal 1.")
        x = x[:, 0] if ra >= rb else x[:, 1]
    else:
        x = x[:, 0]
        print("Canais: mono.")

    sil, fala, vogal = (x[lim[i]:lim[i + 1]] for i in range(3))
    print(f"Taxa de amostragem: {sr} Hz")
    if "latencia_ms" in problemas:
        print(f"Latência de entrada informada pelo driver: {problemas['latencia_ms']:.0f} ms")

    # --- ruído de fundo
    q = quadros(sil, sr)
    ruido = db(float(np.median(np.sqrt(np.mean(q.astype(np.float64) ** 2, axis=1))))) if len(q) else -120
    print(f"\n[Silêncio]")
    if ruido < -90:
        print(f"  ⚠️  Ruído de fundo {ruido:.0f} dBFS: praticamente silêncio digital.")
        print("      O receptor provavelmente tem NOISE GATE / redução de ruído ligada. Isso pode")
        print("      cortar notas suaves e o começo/fim das frases. Se houver opção de desligar")
        print("      (botão 'NR' ou 'Noise Cancel' no transmissor), teste desligado também.")
    else:
        bom = ruido < -60
        print(f"  {ok(bom)} Ruído de fundo: {ruido:.0f} dBFS "
              f"({'ótimo' if ruido < -70 else 'bom' if bom else 'alto — sala barulhenta, ganho alto ou interferência'})")

    # zumbido de rede elétrica
    if len(sil) > sr and ruido > -90:
        espec = np.abs(np.fft.rfft(sil * np.hanning(len(sil))))
        fr = np.fft.rfftfreq(len(sil), 1 / sr)
        def pico(f):
            i = int(round(f * len(sil) / sr))
            viz = np.r_[espec[i - 20:i - 3], espec[i + 4:i + 20]]
            return db(espec[i - 1:i + 2].max()) - db(float(np.median(viz)))
        hum = {f0: max(pico(f0 * k) for k in (1, 2, 3)) for f0 in (50, 60)}
        f0, h = max(hum.items(), key=lambda kv: kv[1])
        print(f"  {ok(h < 15)} Zumbido de rede ({f0} Hz): "
              f"{'não detectado' if h < 15 else f'{h:.0f} dB acima do ruído — afaste de fontes/cabos de energia'}")

    # --- fala
    print(f"\n[Fala]")
    qf = quadros(fala, sr)
    nv = np.sqrt(np.mean(qf.astype(np.float64) ** 2, axis=1))
    ativo = nv[nv > 10 ** ((ruido + 15) / 20)] if ruido > -90 else nv[nv > 1e-4]
    if len(ativo) < 5:
        fala_db = db(float(np.percentile(nv, 90)))
        print(f"  ❌ A voz não se destacou do ruído: fala {fala_db:.0f} dBFS × silêncio {ruido:.0f} dBFS"
              f" (diferença de {fala_db - ruido:.0f} dB; precisa de 15+).")
        if fala_db - ruido < 5:
            print("     Fala e silêncio soam iguais: o som NÃO está vindo do transmissor.")
            print("     Confira: transmissor ligado, pareado (luz fixa), sem mute, bateria.")
        else:
            print("     Há alguma voz, mas fraca: aproxime o microfone ou aumente o ganho.")
        return
    voz = db(float(np.percentile(ativo, 90)))
    pico_db = db(float(np.abs(fala).max()))
    clip = int(np.sum(np.abs(x) >= 0.999))
    print(f"  {ok(-30 <= voz <= -8)} Nível da voz: {voz:.0f} dBFS "
          + ("(bom: entre -30 e -8)" if -30 <= voz <= -8 else
             "(baixo — aumente o ganho de entrada)" if voz < -30 else "(alto — reduza o ganho)"))
    print(f"  {ok(pico_db < -1)} Pico: {pico_db:.1f} dBFS")
    if clip:
        print(f"  ⚠️  {clip} amostras saturadas (clipping) — reduza o ganho de entrada")
    if ruido > -90:
        snr = voz - ruido
        print(f"  {ok(snr >= 30)} Sinal/ruído: {snr:.0f} dB "
              f"({'ótimo' if snr >= 40 else 'bom' if snr >= 30 else 'regular' if snr >= 20 else 'ruim'})")
    dc = float(np.mean(fala))
    if abs(dc) > 0.01:
        print(f"  ⚠️  Deslocamento DC {dc:+.3f} (não atrapalha o OpenJam, mas indica receptor ruim)")

    # banda: até onde vai a energia da voz
    espec = np.abs(np.fft.rfft(fala * np.hanning(len(fala)))) ** 2
    fr = np.fft.rfftfreq(len(fala), 1 / sr)
    topo = fr[np.nonzero(10 * np.log10(espec + 1e-30) > 10 * np.log10(espec.max()) - 70)[0][-1]]
    print(f"  {ok(topo > 10000)} Banda útil: até ~{topo / 1000:.1f} kHz "
          + ("(ótimo)" if topo > 14000 else "(boa)" if topo > 10000 else
             "(limitada — som de 'telefone'; pode ser compressão do transmissor)"))

    # buracos (dropouts): ≥5 ms de zeros exatos logo depois de voz forte (um noise gate fecha
    # devagar, depois de a voz cair; um pacote perdido do sem-fio corta no meio do som)
    z = (fala == 0).astype(np.int8)
    bordas = np.diff(np.r_[0, z, 0])
    ini, fim = np.nonzero(bordas == 1)[0], np.nonzero(bordas == -1)[0]
    antes = int(sr * 0.01)
    buracos = sum(1 for i, f in zip(ini, fim)
                  if f - i > sr * 0.005 and i > antes and rms(fala[i - antes:i]) > 0.03)
    ov = problemas.get("overflow", 0)
    print(f"  {ok(buracos == 0 and ov == 0)} Falhas de transmissão: "
          + (f"{buracos} buracos de silêncio digital" if buracos else "nenhum buraco")
          + (f", {ov} estouros de buffer" if ov else ""))

    # --- vogal: altura
    print(f"\n[Vogal sustentada]")
    n, hop = 2048, 512
    alturas = []
    for i in range(0, len(vogal) - n, hop):
        fr_ = vogal[i:i + n]
        if rms(fr_) < 0.005:
            continue
        hz, conf = yin(fr_, sr)
        if hz and conf > 0.5:
            alturas.append(hz)
    total = max(1, (len(vogal) - n) // hop)
    if len(alturas) < 5:
        print("  ❌ Não consegui detectar a altura. Cante mais perto/mais forte ou aumente o ganho.")
        return
    m = 1200 * np.log2(np.array(alturas) / np.median(alturas))
    estavel = m[np.abs(m) < 300]            # ignora saltos de oitava para medir a oscilação
    oitava = int(np.sum(np.abs(m) > 600))
    print(f"  Nota cantada: {nome_nota(float(np.median(alturas)))}")
    print(f"  {ok(len(alturas) / total > 0.7)} Quadros com altura detectada: {100 * len(alturas) / total:.0f}%")
    print(f"  Oscilação da afinação: ±{np.std(estavel):.0f} cents "
          "(isso é sobretudo a sua voz; vibrato normal fica entre ±20 e ±60)")
    print(f"  {ok(oitava == 0)} Erros de oitava: {oitava}"
          + ("" if oitava == 0 else " — eco/compressão podem confundir o detector"))

    print("\n" + "=" * 64)
    print("Dica: compare com outro microfone (ex.: o do notebook) rodando o script de novo.")
    print("No OpenJam: python -m openjam --dispositivos  e depois  --dispositivo \"parte do nome\"")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listar", action="store_true", help="lista as entradas de áudio")
    ap.add_argument("--dispositivo", help="número ou parte do nome da entrada")
    ap.add_argument("--taxa", type=int, help="taxa de amostragem (padrão: a do dispositivo)")
    ap.add_argument("--salvar", default=os.path.join(RESULTADOS, "teste_mic.wav"),
                    help="onde salvar a gravação (padrão: ferramentas/resultados/teste_mic.wav)")
    ap.add_argument("--arquivo", help="analisa um WAV gravado antes por este script")
    a = ap.parse_args()

    if a.arquivo:
        x, sr = ler_wav(a.arquivo)
        analisar(x, sr, {})
        return

    import sounddevice as sd
    if a.listar or a.dispositivo is None:
        print("Entradas de áudio (use o número ou parte do nome com --dispositivo):\n")
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                marca = " <- padrão" if i == sd.default.device[0] else ""
                print(f"  {i:3d}  {d['name']}  ({d['max_input_channels']} in, "
                      f"{int(d['default_samplerate'])} Hz){marca}")
        print("\nNo Linux prefira o nome 'alsa_input.usb-...' (PipeWire/PulseAudio).")
        if a.dispositivo is None and not a.listar:
            print("\nSem --dispositivo: vou testar a entrada PADRÃO do sistema.")
        else:
            return

    disp = int(a.dispositivo) if a.dispositivo and a.dispositivo.isdigit() and len(a.dispositivo) <= 3 else a.dispositivo
    try:
        x, sr, prob = gravar(disp, a.taxa)
    except Exception as e:
        sys.exit(f"\n❌ Não consegui abrir o microfone: {e}\n   Rode com --listar e escolha outro.")
    os.makedirs(os.path.dirname(os.path.abspath(a.salvar)), exist_ok=True)
    salvar_wav(a.salvar, x, sr)
    print(f"\nGravação salva em {a.salvar} (ouça para conferir de ouvido)")
    analisar(x, sr, prob)


if __name__ == "__main__":
    main()
