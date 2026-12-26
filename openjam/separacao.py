"""Separar uma gravação em faixas (voz, bateria, baixo, guitarra, piano e o resto) no próprio computador.

Usa o Demucs v4 de seis faixas (`htdemucs_6s`, de Alexandre Défossez e colegas, Meta AI) pelo ONNX Runtime:
sem PyTorch, sem placa de vídeo, em Windows, macOS e Linux. O modelo NÃO vem com o OpenJam: é baixado na
primeira vez, depois que a pessoa lê o aviso de licença, e conferido pelo SHA-256.

O áudio é processado em trechos de 7,8 s que se sobrepõem 25 %, e cada faixa é gravada enquanto sai; a
música inteira nunca fica na memória.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import time
import zipfile

import numpy as np

from .i18n import tt

SR, SEG = 44100, 343980
NFFT, HOP, FRAMES = 4096, 1024, 336
SOURCES = ("Drums", "Bass", "Other", "Vocals", "Guitar", "Piano")       # na ordem do modelo
# Exportações dos mesmos pesos, com o espectro calculado aqui (as que o trazem dentro passam de 7 GB de
# memória). Se um endereço sair do ar, tenta o seguinte.
MODELS = [
    ("https://github.com/EarBee/models/releases/download/stem-model-1/htdemucs-6s.onnx",
     115952475, "d884b1c84c89a2eecd8c26ec7e606a8419fecb1cb97bf4b6b8639a696dc11e30"),
    ("https://github.com/clintcan/Purrlude/releases/download/models-1/htdemucs_6s.onnx",
     114559139, "7924dfb5d8e940cfb16100b634dfafb370e8036a71f968ec9193f4b482ed5b71"),
    ("https://github.com/joseMChavez/emetpro/releases/download/modelo-htdemucs-6s-1/htdemucs-6s-emetpro-1.onnx",
     115891509, "c33f3db4c6dd6612261c51e360d2c89f6ef18c1ce56d39f020da718038695a44"),
]
AUDIO_IN = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".aif", ".aiff")


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------- modelo
def models_dir() -> str:
    from .store import data_dir
    return os.path.join(data_dir(), "modelos")


def model_path() -> str | None:
    """O modelo já baixado (o nome do arquivo é o SHA-256; o conteúdo foi conferido ao baixar)."""
    for _url, size, sha in MODELS:
        p = os.path.join(models_dir(), sha[:16] + ".onnx")
        if os.path.exists(p) and os.path.getsize(p) == size:
            return p
    return None


def _ssl():
    import ssl
    ctx = ssl.create_default_context()
    try:                                   # no programa instalado, o Python pode não achar os certificados
        import certifi
        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    return ctx


def download_model(progress=lambda text, frac: None, cancelled=lambda: False, models=None) -> str:
    """Baixa e confere o modelo. Devolve o caminho."""
    import urllib.request
    os.makedirs(models_dir(), exist_ok=True)
    last: Exception | None = None
    for url, size, sha in models or MODELS:
        dest = os.path.join(models_dir(), sha[:16] + ".onnx")
        part = dest + ".part"
        try:
            h, got = hashlib.sha256(), 0
            req = urllib.request.Request(url, headers={"User-Agent": "OpenJam"})
            with urllib.request.urlopen(req, timeout=30, context=_ssl()) as r, open(part, "wb") as f:
                while chunk := r.read(1 << 18):
                    if cancelled():
                        raise Cancelled
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if got > size:
                        break
                    progress(tt("Baixando o separador: {0} de {1} MB", got // 10**6, size // 10**6), got / size)
            if got != size or h.hexdigest() != sha:
                raise ValueError(tt("o arquivo baixado veio diferente do esperado"))
            os.replace(part, dest)
            return dest
        except (OSError, ValueError) as e:
            last = e
        finally:
            if os.path.exists(part):
                os.remove(part)
    raise ValueError(tt("não consegui baixar o separador ({0}). Confira a internet e tente de novo", last))


# ----------------------------------------------------------------- espectro
_WIN = np.hanning(NFFT + 1)[:-1].astype(np.float32)
_PAD = HOP // 2 * 3


def spectrum(x: np.ndarray) -> np.ndarray:
    """(2, SEG) → (4, 2048, 336): parte real e imaginária de cada canal, como o Demucs espera."""
    x = np.pad(x, ((0, 0), (_PAD, _PAD + FRAMES * HOP - SEG)), mode="reflect")
    x = np.pad(x, ((0, 0), (NFFT // 2, NFFT // 2)), mode="reflect")
    fr = np.lib.stride_tricks.sliding_window_view(x, NFFT, axis=1)[:, ::HOP][:, 2:2 + FRAMES]
    z = np.fft.rfft(fr * _WIN, axis=-1)[..., :-1] / np.sqrt(NFFT)
    return np.stack([z.real, z.imag], 1).reshape(4, FRAMES, NFFT // 2).transpose(0, 2, 1).astype(np.float32)


def waveform(spec: np.ndarray) -> np.ndarray:
    """A volta: (4, 2048, 336) → (2, SEG)."""
    z = spec.reshape(2, 2, NFFT // 2, FRAMES)
    z = (z[:, 0] + 1j * z[:, 1]).transpose(0, 2, 1)
    z = np.pad(z, ((0, 0), (2, 2), (0, 1)))
    fr = np.fft.irfft(z * np.sqrt(NFFT), NFFT, axis=-1).astype(np.float32) * _WIN
    n = NFFT + HOP * (fr.shape[1] - 1)
    out, norm = np.zeros((2, n), np.float32), np.zeros(n, np.float32)
    for i in range(fr.shape[1]):
        out[:, i * HOP:i * HOP + NFFT] += fr[:, i]
        norm[i * HOP:i * HOP + NFFT] += _WIN ** 2
    a = NFFT // 2 + _PAD
    return out[:, a:a + SEG] / np.maximum(norm[a:a + SEG], 1e-8)


class Demucs:
    def __init__(self, path: str):
        try:
            import onnxruntime as ort
        except ImportError:
            raise ValueError(tt("falta a biblioteca do separador: pip install onnxruntime")) from None
        so = ort.SessionOptions()
        so.enable_cpu_mem_arena = False        # metade da memória, no mesmo tempo
        so.enable_mem_pattern = False
        so.log_severity_level = 3
        self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.sess.get_inputs()]

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """(2, SEG) → (faixas, 2, SEG)."""
        feed = {self.inputs[0]: x[None]}
        if len(self.inputs) > 1:
            feed[self.inputs[1]] = spectrum(x)[None]
        outs = self.sess.run(None, feed)
        spec = next(o for o in outs if o.ndim == 5)[0]
        wave = next(o for o in outs if o.ndim == 4)[0]
        return np.stack([w + waveform(s) for s, w in zip(spec, wave)])


# ---------------------------------------------------------------- separação
def _stereo(path: str) -> np.ndarray:
    """(2, n) a 44,1 kHz."""
    from .afinacao import varispeed
    from .importers.stems import read_audio_any
    try:
        x, sr = read_audio_any(path)
    except Exception as e:                    # noqa: BLE001 — cada biblioteca tem o seu erro
        raise ValueError(tt("não consegui ler {0}: converta para MP3 ou WAV", os.path.basename(path))) from e
    x = np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x[:, :2]
    if sr != SR:
        x = varispeed(x, sr / SR)
    return np.ascontiguousarray(x.T, np.float32)


def eta_text(secs: float) -> str:
    n = int(round(secs / 60))
    return tt("falta menos de 1 min") if n < 1 else tt("falta 1 min") if n == 1 else tt("faltam uns {0} min", n)


def separate(path: str, dest: str, progress=lambda text, frac: None, cancelled=lambda: False,
             model=None) -> list[str]:
    """Separa `path` e grava `dest`/<nome>-Vocals.ogg etc. Devolve os arquivos."""
    from .afinacao import open_ogg
    progress(tt("Lendo a gravação…"), 0.0)
    x = _stereo(path)
    n = x.shape[1]
    if n < SR:
        raise ValueError(tt("a gravação é curta demais para separar"))
    ref = x.mean(axis=0)
    mean, std = float(ref.mean()), float(ref.std()) or 1.0
    if model is None:
        progress(tt("Abrindo o separador…"), 0.0)
        model = Demucs(model_path() or download_model(progress, cancelled))
    step = int(SEG * 0.75)
    w = np.concatenate([np.arange(1, SEG // 2 + 1), np.arange(SEG - SEG // 2, 0, -1)]).astype(np.float32)
    w /= w.max()
    base = os.path.splitext(os.path.basename(path))[0]
    os.makedirs(dest, exist_ok=True)
    files = [os.path.join(dest, f"{base}-{s}.ogg") for s in SOURCES]
    outs = [open_ogg(f, SR, 2) for f in files]
    level = np.zeros(len(SOURCES))
    try:
        acc, norm = np.zeros((len(SOURCES), 2, SEG), np.float32), np.zeros(SEG, np.float32)
        starts = list(range(0, n, step))
        t0 = time.time()
        for i, a in enumerate(starts):
            if cancelled():
                raise Cancelled
            left = (time.time() - t0) / i * (len(starts) - i) if i else None
            progress(tt("Separando as faixas: {0}", eta_text(left)) if left is not None else
                     tt("Separando as faixas…"), i / len(starts))
            seg = x[:, a:a + SEG]
            m = seg.shape[1]
            lead = (SEG - m) // 2                      # o último trecho vai no meio da janela, como no original
            y = model(np.pad((seg - mean) / std, ((0, 0), (lead, SEG - m - lead))))[:, :, lead:lead + m] * std
            acc[:, :, :m] += y * w[:m]
            norm[:m] += w[:m]
            k = m if a + step >= n else step
            done = acc[:, :, :k] / norm[:k]
            level += (done ** 2).sum(axis=(1, 2))
            for f, d in zip(outs, done):
                f.write(d.T)
            acc[:, :, :-step], norm[:-step] = acc[:, :, step:].copy(), norm[step:].copy()
            acc[:, :, -step:], norm[-step:] = 0, 0
            if a + SEG >= n and a + step < n:          # o que falta já está todo calculado
                rest = n - a - step
                for f, d in zip(outs, acc[:, :, :rest] / np.maximum(norm[:rest], 1e-8)):
                    f.write(d.T)
                break
    except BaseException:
        for f, p in zip(outs, files):
            f.close()
            os.remove(p)
        raise
    for f in outs:
        f.close()
    return _drop_silent(files, level)


def _drop_silent(files: list[str], level: np.ndarray, floor: float = 0.004) -> list[str]:
    """Instrumento que a música não tem (piano, quase sempre): o pouco que saiu volta para "Other",
    e a faixa não vai para o pacote. A soma das faixas continua sendo a gravação."""
    import soundfile as sf
    from .afinacao import open_ogg
    other = SOURCES.index("Other")
    gone = [i for i in range(len(files)) if i != other and level[i] < floor * level.sum()]
    if not gone:
        return files
    tmp = files[other] + ".tmp"
    src = [sf.SoundFile(files[i]) for i in [other] + gone]
    with open_ogg(tmp, SR, 2) as out:
        while len(b := src[0].read(1 << 15, dtype="float32", always_2d=True)):
            for f in src[1:]:
                c = f.read(1 << 15, dtype="float32", always_2d=True)
                b[:len(c)] += c[:len(b)]
            out.write(b)
    for f in src:
        f.close()
    os.replace(tmp, files[other])
    for i in gone:
        os.remove(files[i])
    return [f for i, f in enumerate(files) if i not in gone]


def free_name(path: str) -> str:
    """`path`, ou o primeiro "nome (2).zip" que ainda não existe: nunca grava por cima."""
    base, ext = os.path.splitext(path)
    k, out = 2, path
    while os.path.exists(out):
        out, k = f"{base} ({k}){ext}", k + 1
    return out


def separate_to_zip(path: str, progress=lambda text, frac: None, cancelled=lambda: False, model=None) -> str:
    """Separa e põe as faixas num zip ao lado da gravação (que não é alterada)."""
    folder = os.path.dirname(os.path.abspath(path))
    if not os.access(folder, os.W_OK):
        folder = os.path.expanduser("~")
    tmp = tempfile.mkdtemp(prefix="openjam-separar-")
    try:
        files = separate(path, tmp, progress, cancelled, model)
        progress(tt("Guardando as faixas…"), 1.0)
        out = free_name(os.path.join(folder, os.path.splitext(os.path.basename(path))[0] + ".zip"))
        with zipfile.ZipFile(out + ".tmp", "w", zipfile.ZIP_STORED) as z:
            for f in files:
                z.write(f, os.path.basename(f))
        os.replace(out + ".tmp", out)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
