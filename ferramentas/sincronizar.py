#!/usr/bin/env python3
"""Atalho para a ferramenta de sincronia, que agora faz parte do OpenJam (`openjam/sync_tool.py`)
e também abre pelo Modo Professor → Preparar música.

    python ferramentas/sincronizar.py [musica.zip musica.gp5 letra.lrc] [--auto]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openjam import sync_tool  # noqa: E402

if __name__ == "__main__":
    sys.exit(sync_tool.main())
sys.modules[__name__] = sync_tool          # `import sincronizar` continua funcionando
