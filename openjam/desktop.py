"""Atalho do OpenJam no menu de aplicativos do Linux (com o ícone).

No Wayland (GNOME, KDE...), a dock/barra de tarefas ignora o ícone que a janela define e
procura um arquivo .desktop cujo nome combine com o identificador da janela ("openjam").
`python -m openjam --instalar-atalho` cria esse arquivo em ~/.local/share/applications
(só para o seu usuário); `--remover-atalho` desfaz.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

APP_ID = "openjam"


def _data_home() -> str:
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def desktop_path() -> str:
    return os.path.join(_data_home(), "applications", f"{APP_ID}.desktop")


def icon_path() -> str:
    return os.path.join(_data_home(), "icons", "hicolor", "512x512", "apps", f"{APP_ID}.png")


def teacher_desktop_path() -> str:
    return os.path.join(_data_home(), "applications", f"{APP_ID}-professor.desktop")


def install(extra_args: str = "") -> str:
    from .app import ICON_PATH
    os.makedirs(os.path.dirname(icon_path()), exist_ok=True)
    shutil.copyfile(ICON_PATH, icon_path())
    if getattr(sys, "frozen", False):
        # app empacotado: o próprio executável (ou o .AppImage, que monta numa pasta temporária)
        program = os.environ.get("APPIMAGE") or sys.executable
        repo = os.path.dirname(program)
        exec_line = f'"{program}"'
    else:
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        exec_line = f'"{sys.executable}" -m openjam'
    exec_line += f" {extra_args}" if extra_args else ""
    content = "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=OpenJam",
        "Comment=Estudo de música: canto com afinação em tempo real",
        f"Exec={exec_line}",
        f"Path={repo}",
        f"Icon={icon_path()}",
        "Terminal=false",
        "Categories=AudioVideo;Audio;Music;Education;",
        "Keywords=karaoke;canto;afinação;música;",
        f"StartupWMClass={APP_ID}",
        "",
    ])
    os.makedirs(os.path.dirname(desktop_path()), exist_ok=True)
    with open(desktop_path(), "w", encoding="utf-8") as f:
        f.write(content)
    os.chmod(desktop_path(), 0o755)
    from .i18n import tt                       # 2º atalho: o mesmo programa no Modo Professor
    teacher = (content.replace("Name=OpenJam", "Name=OpenJam " + tt("Professor"))
               .replace(f"Exec={exec_line}", f"Exec={exec_line} --professor"))
    with open(teacher_desktop_path(), "w", encoding="utf-8") as f:
        f.write(teacher)
    os.chmod(teacher_desktop_path(), 0o755)
    for cmd in (["update-desktop-database", os.path.dirname(desktop_path())],
                ["gtk-update-icon-cache", "-q", "-t", os.path.join(_data_home(), "icons", "hicolor")]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return desktop_path()


def uninstall() -> list[str]:
    gone = []
    for p in (desktop_path(), teacher_desktop_path(), icon_path()):
        if os.path.exists(p):
            os.remove(p); gone.append(p)
    return gone


def needs_shortcut() -> bool:
    """Linux com Wayland e sem o atalho: o ícone não vai aparecer na dock."""
    return (sys.platform.startswith("linux") and os.environ.get("XDG_SESSION_TYPE") == "wayland"
            and not os.path.exists(desktop_path()))
