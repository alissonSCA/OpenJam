"""Gravação de uma sessão de canto para análise depois (--gravar-sessao).

Enquanto a pessoa canta, guarda:
  voz.flac       o áudio bruto do microfone do cantor 1, do começo ao fim
  blocos.csv     para cada bloco que chegou do microfone: total de amostras até ali e o
                 relógio da música naquele instante (liga o áudio ao tempo da música)
  quadros.csv    cada quadro que o app analisou: relógio, quantas amostras já tinham chegado
                 (o app olhou as últimas 2048), altura e confiança do YIN, altura mostrada,
                 desvio em cents e a nota-alvo
  sessao.json    música, voz, notas-alvo, latência, tolerância, nível, eventos (recomeçar,
                 pular) e o resultado mostrado no fim

`ferramentas/comparar_sessao.py PASTA` reanalisa a gravação e compara o que o app viu em
tempo real, o que estava de fato na voz e as notas da música.
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import threading
import time
from typing import Optional

import numpy as np

COLUNAS = ["t", "ts", "amostras", "hz", "confianca", "rms", "mostrada", "cents", "alvo"]


def _git_rev() -> str:
    try:
        aqui = os.path.dirname(os.path.abspath(__file__))
        return subprocess.run(["git", "-C", aqui, "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        return ""


class SessionRecorder:
    """Grava a entrada do cantor 1 e o que o app fez com ela, quadro a quadro."""

    def __init__(self, pasta_base: str, sr: int):
        self.base = pasta_base
        self.sr = sr
        self.lock = threading.Lock()
        self.chunks: list[np.ndarray] = []
        self.blocos: list[tuple[int, float]] = []   # (amostras até o fim do bloco, relógio)
        self.total = 0
        self.quadros: list[tuple] = []
        self.eventos: list[dict] = []
        self.inicio = time.strftime("%Y-%m-%d %H:%M:%S")
        self._fonte = None        # FileInput: o sinal inteiro (tempo t ↔ amostra t·sr)
        self._ring = None         # MicInput: o buffer circular do canal gravado
        self.app = None
        self.pasta: Optional[str] = None

    # ------------------------------------------------------------ ligação
    def attach(self, app) -> None:
        """Começa a gravar o microfone do cantor 1 do app."""
        self.app = app
        app.recorder = self
        inp = app.singers[0].inp
        mic = getattr(inp, "mic", None)
        if mic is not None:                         # MicChannel de uma interface
            self._tap(mic, inp.c)
        elif hasattr(inp, "rings"):                 # MicInput
            self._tap(inp, inp.channels[0])
        elif hasattr(inp, "sig"):                   # FileInput (--simular, testes)
            self._fonte = inp.sig
        else:
            raise RuntimeError("Entrada de áudio desconhecida para gravar a sessão.")

    def _tap(self, mic, canal: int) -> None:
        self._ring = mic.rings[canal]
        clock = self.app.clock

        def tap(x: np.ndarray) -> None:             # roda na thread de áudio
            t = clock.now()
            with self.lock:
                self.chunks.append(x.copy())
                self.total += len(x)
                self.blocos.append((self.total, t))
        mic.taps[canal] = tap

    # ------------------------------------------------------------ durante a música
    def read(self, inp, n: int, t: float) -> tuple[np.ndarray, int]:
        """O mesmo que inp.latest(n, t), mais quantas amostras já tinham chegado — o que
        permite reproduzir depois exatamente o trecho que o app analisou."""
        if self._ring is not None:
            x, total = self._ring.latest_counted(n)
            return x, total
        return inp.latest(n, t), int((t or 0.0) * self.sr)

    def on_frame(self, t, ts, amostras, r, mostrada, cents, alvo) -> None:
        self.quadros.append((t, ts, amostras, r.hz or 0.0, r.confidence, r.rms,
                             mostrada, cents, alvo))

    def event(self, nome: str, t: float) -> None:
        self.eventos.append({"evento": nome, "t": round(float(t), 4),
                             "quadro": len(self.quadros)})

    # ------------------------------------------------------------ fim
    def save(self) -> Optional[str]:
        """Grava os arquivos numa pasta nova dentro de `pasta_base`. Devolve o caminho."""
        app = self.app
        if app is None or not self.quadros:
            return None
        import soundfile as sf
        titulo = re.sub(r"[^\w\- ]+", "", app.song.title or "musica").strip()[:40] or "musica"
        nome = time.strftime("%Y-%m-%d_%H%M%S") + "_" + titulo.replace(" ", "_")
        pasta, k = os.path.join(self.base, nome), 2
        while os.path.exists(pasta):                    # duas sessões no mesmo segundo
            pasta, k = os.path.join(self.base, f"{nome}_{k}"), k + 1
        os.makedirs(pasta)
        if self._fonte is not None:
            audio = np.asarray(self._fonte, np.float32)
            blocos = [(len(audio), len(audio) / self.sr)]
        else:
            with self.lock:
                audio = np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)
                blocos = list(self.blocos)
        sf.write(os.path.join(pasta, "voz.flac"), audio, self.sr)
        with open(os.path.join(pasta, "blocos.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["amostras", "relogio"])
            w.writerows((n, f"{t:.5f}") for n, t in blocos)
        with open(os.path.join(pasta, "quadros.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLUNAS)
            for q in self.quadros:
                w.writerow(["" if v is None else (f"{v:.5f}" if isinstance(v, float) else v)
                            for v in q])
        sg = app.singers[0]
        voz = app.song.voices[sg.voice_idx]
        sc = sg.scorers[sg.voice_idx]
        try:
            nota, prec = app.result()
        except Exception:
            nota, prec = None, None
        meta = {
            "musica": app.song.title, "artista": getattr(app.song, "artist", ""),
            "arquivo": app.song.source_path or "",
            "voz": sg.voice_idx, "nome_voz": voz.name, "instrumento": app.instrument,
            "notas": [[n.start, n.end, n.midi, bool(n.golden), bool(n.scored)]
                      for n in voz.notes],
            "latencia": app.latency, "tolerancia": app.tolerance,
            "nivel": getattr(app.level, "name", None) if app.level is not None else None,
            "oitava_livre": app.octave_free, "transposicao": app.transpose,
            "folga_ataque": getattr(sc, "attack_grace", 0.0),
            "janela_media": getattr(sc, "window", 0.0),
            "taxa": self.sr, "inicio": self.inicio, "fim": time.strftime("%Y-%m-%d %H:%M:%S"),
            "versao": _git_rev(), "eventos": self.eventos,
            "resultado": {"nota": nota, "precisao": prec, "terminou": bool(app.finished)},
        }
        with open(os.path.join(pasta, "sessao.json"), "w") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        self.pasta = pasta
        print(f"Sessão gravada em {pasta}\n  compare com: python ferramentas/comparar_sessao.py "
              f"\"{pasta}\"")
        return pasta
