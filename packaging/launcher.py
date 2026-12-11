"""Ponto de entrada do OpenJam empacotado (PyInstaller).

O OpenJam às vezes chama `sys.executable -c CÓDIGO` (ex.: o seletor de arquivos em tkinter).
No app empacotado, `sys.executable` é o próprio OpenJam — então tratamos `-c` aqui.
"""
import sys


def _run_inline():
    code = sys.argv[2]
    sys.argv = ["-c"] + sys.argv[3:]
    exec(compile(code, "<string>", "exec"), {"__name__": "__main__"})


if __name__ == "__main__":
    # Terminal do Windows (cp1252/cp850): acentos e símbolos não podem derrubar o programa.
    for _s in (sys.stdout, sys.stderr):
        if _s is not None and hasattr(_s, "reconfigure"):
            try:
                _s.reconfigure(errors="replace")
            except Exception:
                pass
    if getattr(sys, "frozen", False) and len(sys.argv) >= 3 and sys.argv[1] == "-c":
        _run_inline()
    else:
        import multiprocessing
        multiprocessing.freeze_support()
        from openjam.__main__ import main
        sys.exit(main())
