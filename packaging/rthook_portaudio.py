# Hook de execução do PyInstaller: no Linux o `sounddevice` procura a PortAudio do sistema
# com ctypes.util.find_library. No app empacotado a biblioteca vai junto (libportaudio.so.2);
# aqui ensinamos o find_library a achá-la antes de procurar no sistema.
import ctypes.util
import glob
import os
import sys

_base = getattr(sys, "_MEIPASS", None)
if _base and sys.platform.startswith("linux"):
    _found = sorted(glob.glob(os.path.join(_base, "**", "libportaudio.so*"), recursive=True))
    if _found:
        _orig = ctypes.util.find_library

        def _find_library(name, _orig=_orig, _lib=_found[0]):
            if name == "portaudio":
                return _lib
            return _orig(name)

        ctypes.util.find_library = _find_library
