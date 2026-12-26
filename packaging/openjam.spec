# -*- mode: python ; coding: utf-8 -*-
# Empacotamento do OpenJam com PyInstaller (Windows, macOS e Linux).
#
#   pip install -r requirements.txt pyinstaller pillow
#   pyinstaller --noconfirm packaging/openjam.spec
#
# Resultado: dist/OpenJam/ (pasta com o programa) e, no macOS, dist/OpenJam.app.
# Os instaladores (setup.exe, .dmg, AppImage) são montados a partir disso — ver
# packaging/README.md e .github/workflows/release.yml.
import ctypes.util
import os
import re
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(ROOT, "openjam", "assets", "icon.png")   # o PyInstaller converte (Pillow)

with open(os.path.join(ROOT, "openjam", "__init__.py"), encoding="utf-8") as f:
    VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', f.read()).group(1)

datas = [
    (os.path.join(ROOT, "openjam", "assets"), os.path.join("openjam", "assets")),
    # library.py procura a pasta exemplos/ ao lado do pacote openjam/
    (os.path.join(ROOT, "exemplos"), "exemplos"),
]
datas += collect_data_files("dicebear_styles")
datas += collect_data_files("dicebear")
datas += collect_data_files("certifi")

binaries = []
if sys.platform.startswith("linux"):
    # No Linux o sounddevice não traz a PortAudio: levamos a do sistema junto.
    name = ctypes.util.find_library("portaudio")
    if not name:
        raise SystemExit("PortAudio não encontrada: sudo apt install libportaudio2")
    for d in ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib/aarch64-linux-gnu",
              "/usr/lib/aarch64-linux-gnu", "/usr/lib64", "/usr/lib", "/lib"):
        p = os.path.join(d, name)
        if os.path.exists(p):
            binaries.append((p, "."))
            break
    else:
        raise SystemExit(f"Não achei o arquivo de {name}")

binaries += collect_dynamic_libs("onnxruntime")      # separar faixas

hiddenimports = collect_submodules("openjam") + [
    "tkinter", "tkinter.filedialog", "guitarpro", "yaml", "mido",
    "python_stretch", "python_stretch.Signalsmith", "certifi",
]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    runtime_hooks=[os.path.join(SPECPATH, "rthook_portaudio.py")],
    excludes=["librosa", "pytest", "matplotlib", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exes = [EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="OpenJam",
    console=False,                # janela do jogo, sem terminal
    icon=ICON,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)]
if sys.platform == "win32":
    # No Windows um programa "de janela" não escreve no terminal: o openjam-cli.exe
    # serve para os comandos de linha (--perfis, --turma, --nova-atividade...).
    exes.append(EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="openjam-cli",
        console=True,
        icon=ICON,
    ))

coll = COLLECT(*exes, a.binaries, a.datas, name="OpenJam")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="OpenJam.app",
        icon=ICON,
        bundle_identifier="io.github.alissonsca.openjam",
        version=VERSION,
        info_plist={
            "CFBundleName": "OpenJam",
            "CFBundleDisplayName": "OpenJam",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSMicrophoneUsageDescription":
                "O OpenJam ouve o microfone para mostrar a afinação da sua voz e do instrumento.",
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.music",
        },
    )
