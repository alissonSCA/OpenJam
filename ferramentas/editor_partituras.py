#!/usr/bin/env python3
"""Editor de partituras do professor (OpenJam).

Abre uma página no navegador para escrever os exercícios e músicas — voz, guitarra, baixo,
teclado e bateria — e grava em MusicXML (que o OpenJam, o MuseScore e o Guitar Pro abrem).
Com as faixas do Moises (zip ou pasta), a partitura fica DENTRO do pacote, já no tempo da
gravação (pelo metrônomo), e dá para importar a letra sincronizada (.lrc).

    python ferramentas/editor_partituras.py                    # começa uma música nova
    python ferramentas/editor_partituras.py musica.musicxml    # abre uma partitura
    python ferramentas/editor_partituras.py faixas.zip         # abre as faixas do Moises

Tudo roda no seu computador: o navegador só mostra a página (nada vai para a internet).
Veja ferramentas/editor_partituras/README.md.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from openjam import editor_partitura as E  # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editor_partituras")
STATIC = {"/": "index.html", "/index.html": "index.html", "/editor.js": "editor.js",
          "/editor.css": "editor.css"}
HOME = os.path.expanduser("~")

STATE: dict = {"stems": [], "inicial": None, "dir": None, "sem_janelas": False}


# ------------------------------------------------------------------ seletores do sistema
FILTERS = {
    "abrir": ("Partitura ou faixas", "*.musicxml *.xml *.mxl *.zip *.gp *.gp3 *.gp4 *.gp5 *.gpx "
                                     "*.mid *.midi"),
    "faixas": ("Faixas do Moises (zip)", "*.zip"),
    "letra": ("Letra sincronizada", "*.lrc *.yaml *.yml *.json"),
    "salvar": ("MusicXML", "*.musicxml"),
}

_TK = r"""
import sys, tkinter as tk
from tkinter import filedialog
mode, title, start, name, label, pats = sys.argv[1:7]
r = tk.Tk(); r.withdraw()
ft = [(label, pats), ("Todos", "*")]
if mode == "pasta":
    p = filedialog.askdirectory(title=title, initialdir=start)
elif mode == "salvar":
    p = filedialog.asksaveasfilename(title=title, initialdir=start, initialfile=name,
                                     defaultextension=".musicxml", filetypes=ft)
else:
    p = filedialog.askopenfilename(title=title, initialdir=start, filetypes=ft)
print(p or "")
"""


def pick(mode: str, kind: str, title: str, name: str = "") -> tuple[str | None, str]:
    """Janela de arquivos do sistema (zenity, kdialog ou tkinter). mode: abrir|salvar|pasta.
    Devolve (caminho ou None, erro)."""
    if STATE["sem_janelas"]:
        return None, "sem-janela"
    start = STATE["dir"] or HOME
    label, pats = FILTERS.get(kind, ("Arquivos", "*"))
    cmds = []
    if shutil.which("zenity"):
        c = ["zenity", "--file-selection", f"--title={title}"]
        if mode == "pasta":
            c += ["--directory", f"--filename={start.rstrip('/')}/"]
        elif mode == "salvar":
            c += ["--save", "--confirm-overwrite", f"--filename={os.path.join(start, name)}"]
        else:
            c += [f"--filename={start.rstrip('/')}/", f"--file-filter={label} | {pats}",
                  "--file-filter=Todos | *"]
        cmds.append(c)
    if shutil.which("kdialog"):
        if mode == "pasta":
            cmds.append(["kdialog", "--title", title, "--getexistingdirectory", start])
        elif mode == "salvar":
            cmds.append(["kdialog", "--title", title, "--getsavefilename",
                         os.path.join(start, name), f"{label} ({pats})"])
        else:
            cmds.append(["kdialog", "--title", title, "--getopenfilename", start,
                         f"{label} ({pats})"])
    cmds.append([sys.executable, "-c", _TK, mode, title, start, name, label, pats])
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        except (OSError, subprocess.TimeoutExpired):
            continue
        out = r.stdout.strip()
        if r.returncode == 0 and out:
            p = out.splitlines()[-1]
            STATE["dir"] = p if os.path.isdir(p) else os.path.dirname(p)
            if mode == "salvar" and not p.lower().endswith(".musicxml"):
                p += ".musicxml"
            return p, ""
        if cmd[0] != sys.executable and r.returncode in (0, 1):
            return None, ""                 # cancelou
        if cmd[0] == sys.executable and r.returncode == 0:
            return None, ""
    return None, "sem-janela"


def _path_or_pick(body: dict, mode: str, kind: str, title: str, name: str = ""):
    p = (body.get("caminho") or "").strip()
    if p:
        p = os.path.expanduser(p)
        if mode != "salvar" and not os.path.exists(p):
            raise FileNotFoundError(f"Não encontrei {p}")
        if mode == "salvar" and not p.lower().endswith(".musicxml"):
            p += ".musicxml"
        return p, ""
    return pick(mode, kind, title, name)


# ------------------------------------------------------------------------- ações
def _remember_stems(info: dict) -> None:
    STATE["stems"] = E.stem_paths(info["pacote"]) if info.get("tipo") == "pacote" else []


def api_abrir(body):
    p, err = _path_or_pick(body, "pasta" if body.get("pasta") else "abrir",
                           "faixas" if body.get("pasta") else "abrir",
                           "Abrir pasta de faixas" if body.get("pasta") else
                           "Abrir partitura ou faixas do Moises")
    if not p:
        return {"cancelado": True, "erro": err}
    info = E.open_any(p)
    _remember_stems(info)
    STATE["dir"] = os.path.dirname(os.path.abspath(p))
    return info


def api_inicial(_body):
    if STATE["inicial"]:
        info = E.open_any(STATE["inicial"])
        _remember_stems(info)
        return info
    return {"tipo": "novo", "projeto": E.new_project()}


def api_salvar(body):
    proj = body["projeto"]
    if body.get("pacote") and not body.get("como"):
        name = E.save_to_package(body["pacote"], proj, body.get("pontos"), body.get("partitura"))
        return {"pacote": body["pacote"], "partitura": name,
                "mensagem": f"Salvo dentro de {os.path.basename(body['pacote'])} ({name})"}
    caminho = None if body.get("como") else body.get("caminho")
    if not caminho:
        safe = "".join(c for c in (proj.get("titulo") or "musica") if c.isalnum() or c in " -_")
        caminho, err = _path_or_pick({"caminho": body.get("novo_caminho")}, "salvar", "salvar",
                                     "Salvar partitura", (safe.strip() or "musica") + ".musicxml")
        if not caminho:
            return {"cancelado": True, "erro": err}
    E.save_musicxml(proj, caminho)
    STATE["dir"] = os.path.dirname(os.path.abspath(caminho))
    return {"caminho": caminho, "mensagem": f"Salvo em {caminho}"}


def api_letra(body):
    p, err = _path_or_pick(body, "abrir", "letra", "Letra sincronizada (.lrc)")
    if not p:
        return {"cancelado": True, "erro": err}
    linhas, ajuste = E.read_lyrics(p, body.get("pacote"))
    return {"linhas": linhas, "arquivo": os.path.basename(p), "ajuste": ajuste}


def api_transcrever(body):
    return {"vozes": E.transcribe_voice(body["pacote"])}


def api_testar(body):
    """Salva e abre a música no OpenJam, já no instrumento e na trilha escolhidos."""
    from openjam.importers import load_song
    proj = body["projeto"]
    if body.get("pacote"):
        E.save_to_package(body["pacote"], proj, body.get("pontos"), body.get("partitura"))
        target = body["pacote"]
    elif body.get("caminho"):
        E.save_musicxml(proj, body["caminho"])
        target = body["caminho"]
    else:
        target = os.path.join(tempfile.mkdtemp(prefix="openjam_teste_"),
                              "".join(c for c in proj.get("titulo", "teste")
                                      if c.isalnum() or c in " -_").strip() + ".musicxml")
        E.save_musicxml(proj, target)
    tr = proj["trilhas"][int(body.get("trilha", 0))]
    song = load_song(target)
    idx = next((i for i, v in enumerate(song.voices)
                if v.instrument == tr["tipo"] and v.name.startswith(tr.get("nome", ""))), None)
    if idx is None:
        idx = next((i for i, v in enumerate(song.voices) if v.instrument == tr["tipo"]), 0)
    cmd = [sys.executable, "-m", "openjam", target, "--instrumento", tr["tipo"],
           "--voz", str(idx + 1)]
    env = dict(os.environ, PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if not body.get("simular"):
        subprocess.Popen(cmd, cwd=ROOT, env=env)
    return {"comando": " ".join(cmd), "salvo": target,
            "mensagem": f"Abrindo no OpenJam ({tr['tipo']}, trilha {idx + 1})…"}


API = {"/api/abrir": api_abrir, "/api/inicial": api_inicial, "/api/salvar": api_salvar,
       "/api/letra": api_letra, "/api/transcrever": api_transcrever, "/api/testar": api_testar}


# ------------------------------------------------------------------------- servidor
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):     # silencioso
        pass

    def _send(self, code: int, data: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in STATIC:
            fp = os.path.join(WEB, STATIC[path])
            ctype = mimetypes.guess_type(fp)[0] or "text/plain"
            self._send(200, open(fp, "rb").read(), ctype + "; charset=utf-8")
            return
        if path.startswith("/faixa/"):
            try:
                fp = STATE["stems"][int(unquote(path[7:]))]
            except (ValueError, IndexError):
                self._send(404, b"", "text/plain")
                return
            size = os.path.getsize(fp)
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(fp)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(fp, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 20)
            return
        self._send(404, b"nada aqui", "text/plain")

    def _local(self) -> bool:
        """Só a página do próprio editor: o cabeçalho X-OpenJam obriga o navegador a
        bloquear pedidos de outros sites, e o Host barra o truque do DNS."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return self.headers.get("X-OpenJam") == "1" and host in ("127.0.0.1", "localhost")

    def do_POST(self):
        path = urlparse(self.path).path
        if not self._local():
            self._send(403, b'{"erro": "proibido"}', "application/json")
            return
        fn = API.get(path)
        if fn is None:
            self._send(404, b"{}", "application/json")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            out = fn(body)
            code = 200
        except Exception as e:      # noqa: BLE001 — o erro vai para a página
            traceback.print_exc()
            out, code = {"erro": str(e) or e.__class__.__name__}, 200
        self._send(code, json.dumps(out, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")


def serve(port: int = 8765, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    for p in range(port, port + 30):
        try:
            return ThreadingHTTPServer((host, p), Handler)
        except OSError:
            continue
    raise OSError("nenhuma porta livre entre %d e %d" % (port, port + 29))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Editor de partituras do OpenJam (abre no navegador)")
    ap.add_argument("arquivo", nargs="?", help="partitura (.musicxml, .gp5, .mid) ou faixas (.zip/pasta)")
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--sem-navegador", action="store_true",
                    help="não abre o navegador sozinho (mostra só o endereço)")
    a = ap.parse_args(argv)
    if a.arquivo:
        STATE["inicial"] = os.path.abspath(os.path.expanduser(a.arquivo))
        STATE["dir"] = os.path.dirname(STATE["inicial"])
    srv = serve(a.porta)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Editor de partituras aberto em {url}  (Ctrl+C aqui para fechar)")
    if not a.sem_navegador:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nAté a próxima!")


if __name__ == "__main__":
    main()
