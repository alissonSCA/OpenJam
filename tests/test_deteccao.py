"""Leitura de notas numa sala simulada (ferramentas/avaliar_deteccao.py --simular).

Toca notas com afinação conhecida (±40 cents fora do semitom) por uma "sala" com atraso de
35 ms, alto-falante sem graves, eco e ruído, e passa pelo mesmo detector e suavização do app.
Serve de rede de segurança: se uma mudança no detector, nos limiares ou na suavização piorar
a leitura, estes testes falham. As medições com microfone de verdade ficam em docs/deteccao.md.
"""
import importlib.util
from pathlib import Path

import pytest

_CAMINHO = Path(__file__).resolve().parents[1] / "ferramentas" / "avaliar_deteccao.py"
_spec = importlib.util.spec_from_file_location("avaliar_deteccao", _CAMINHO)
ad = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ad)


CASOS = [
    # timbre, detector, de, ate
    ("voz", "voz", "A2", "A5"),
    ("fraca", "voz", "A2", "A5"),       # fundamental 15 dB abaixo do 2º harmônico
    ("pluck", "guitarra", "E2", "E5"),  # corda pinçada que decai
]


@pytest.mark.parametrize("timbre,tipo,de,ate", CASOS)
def test_leitura_na_sala_simulada(timbre, tipo, de, ate):
    _, lat, linhas = ad.executar(timbre, tipo, de, ate, passo=3, simulado=True)
    assert abs(lat - 0.035) < 0.003, f"latência medida {lat * 1000:.1f} ms (simulada: 35 ms)"
    for l in linhas:
        assert l["afinado"] >= 95, l
        assert l["oitava"] == 0, l
        assert l["erro_p90"] is not None and l["erro_p90"] < 10, l
        assert l["reconhece_ms"] is not None and l["reconhece_ms"] <= 60, l


def test_vibrato_cabe_no_intermediario():
    """Quadro a quadro, um vibrato de ±40 cents passa em ±50 cents e não em ±30. É por isso
    que o Scorer da voz faz a média do desvio (ver test_openjam: vibrato e escorregão)."""
    _, _, linhas = ad.executar("vibrato", "voz", "A2", "A5", passo=6, simulado=True)
    assert all(l["afinado"] >= 95 for l in linhas)
    _, _, linhas = ad.executar("vibrato", "voz", "A2", "A5", passo=6, tolerancia=30,
                               simulado=True)
    assert all(l["afinado"] < 95 for l in linhas)
