<p align="center"><img src="docs/logo.png" alt="OpenJam" width="480"></p>

<p align="center"><b>Português</b> · <a href="README.en.md">English</a> · <a href="README.es.md">Español</a></p>

# OpenJam

Programa **open source em Python** para estudar música, no estilo Yousician: você toca ou canta e
vê na hora se acertou a nota e o tempo, com pontuação de 0 a 100.

![preview](exemplos/preview_voz2_14s.png)

| Instrumento | Como entra | Situação |
|---|---|---|
| **Canto** | microfone | completo: karaokê, várias vozes, faixas separadas, dueto |
| **Guitarra** | interface de áudio | notas soltas, tablatura, Guitar Pro, acordes (1ª versão) |
| **Baixo** | interface de áudio | em teste |
| **Teclado** e **Bateria** | MIDI (USB) ou teclado do computador | 1ª versão |

Também tem: exercícios por nível com acompanhamento, **contas de alunos** com recordes, avatar e
meta semanal, **atividades do professor** em `.zip` e ranking da **turma**.

**Para professores:** o [Modo Professor](docs/professor.md) reúne preparar músicas, criar atividades,
receber entregas, turma, equipamento e metrônomo/bases. Interface em **português, inglês e espanhol**.

## Instalar

Baixe o instalador do seu sistema em
[**Releases**](https://github.com/alissonSCA/OpenJam/releases/latest) (Windows `.exe`, macOS
`.dmg`, Linux `.deb` ou `.AppImage`) — não precisa de Python.

Ou pelo código (Python 3.10+):

```bash
git clone https://github.com/alissonSCA/OpenJam.git && cd OpenJam
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # Linux: sudo apt install libportaudio2
python -m openjam
```

**Use fones de ouvido** (com caixas de som o microfone capta o playback).

## Usar

`python -m openjam` abre o menu: escolha o instrumento (`← →`), a música (digite para buscar) e
aperte `ENTER`. `F1` alterna entre **Tocar** (músicas) e **Estudar** (exercícios e atividades).

```bash
python -m openjam --demo                         # demonstração
python -m openjam musica.gp5 --instrument guitar
python -m openjam --help                         # todas as opções (em inglês; os nomes antigos em português também valem)
```

O programa abre em **tela cheia**: `F11` alterna com a janela e `ESC` volta, ou fecha na primeira tela.

Abre UltraStar, MusicXML (MuseScore), MIDI, Guitar Pro, WAV/MP3 e pastas/zips de faixas separadas.

## Documentação

- [**Manual**](docs/manual.md) — teclas, formatos, faixas, letra, cada instrumento, arquitetura e testes
- [**Como preparar músicas** (PDF)](docs/preparar-musicas/OpenJam-Preparar-musicas-pt.pdf) — passo a passo ilustrado
- [**Modo Professor** e idiomas](docs/professor.md)
- [Atividades do professor](docs/atividades.md) — e o [guia para gerar atividades com IA](docs/guia-atividades-para-ia.md)
- [Estudar](docs/estudar.md) · [Turma](docs/turma.md) · [Avatar](docs/avatar.md)
- [Guitarra](docs/guitarra.md) · [Baixo](docs/baixo.md) · [Teclado e bateria](docs/teclado-bateria.md) · [Detecção](docs/deteccao.md)
- [Gerar os instaladores](packaging/README.md) · [Ferramentas](ferramentas/README.md)

Testes: `python -m pytest tests`

## Licença

MIT — veja `LICENSE`. Créditos de terceiros (Noto Emoji, DiceBear e seus estilos) no
[manual](docs/manual.md#créditos).
