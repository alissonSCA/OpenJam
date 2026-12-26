<p align="center"><img src="docs/logo.png" alt="OpenJam" width="480"></p>

<p align="center"><a href="README.md">Português</a> · <a href="README.en.md">English</a> · <b>Español</b></p>

# OpenJam

Programa **open source en Python** para estudiar música, al estilo de Yousician: tocas o cantas y
ves al instante si acertaste la nota y el tiempo, con un puntaje de 0 a 100.

![preview](exemplos/preview_voz2_14s.png)

| Instrumento | Entrada | Estado |
|---|---|---|
| **Canto** | micrófono | completo: karaoke, varias voces, pistas separadas, dueto |
| **Guitarra** | interfaz de audio | notas sueltas, tablatura, Guitar Pro, acordes (1ª versión) |
| **Bajo** | interfaz de audio | en prueba |
| **Teclado** y **Batería** | MIDI (USB) o el teclado de la computadora | 1ª versión |

También tiene ejercicios por nivel con acompañamiento, **cuentas de alumnos** con récords, avatar y
meta semanal, **actividades del profesor** en `.zip` y el ranking del **grupo**.

**Para profesores:** el [Modo Profesor](docs/professor.md) reúne preparar canciones, crear
actividades, recibir entregas, el grupo, el equipo, y un metrónomo con bases. La interfaz está en
**portugués, inglés y español**.

## Instalar

Descarga el instalador de tu sistema en
[**Releases**](https://github.com/alissonSCA/OpenJam/releases/latest) (Windows `.exe`, macOS
`.dmg`, Linux `.deb` o `.AppImage`). No hace falta Python.

O desde el código (Python 3.10+):

```bash
git clone https://github.com/alissonSCA/OpenJam.git && cd OpenJam
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # Linux: sudo apt install libportaudio2
python -m openjam
```

**Usa audífonos** (con altavoces, el micrófono capta el acompañamiento).

## Usar

`python -m openjam` abre el menú: elige el instrumento (`← →`) y la canción (escribe para buscar), y
presiona `ENTER`. `F1` alterna entre **Tocar** (canciones) y **Estudiar** (ejercicios y actividades).

El programa sigue el idioma del sistema; cámbialo en **PT / EN / ES**, en la pantalla de alumnos
(`F9`). Se abre en **pantalla completa**: `F11` cambia a ventana, y `ESC` vuelve atrás, o cierra el
programa en la primera pantalla.

```bash
python -m openjam --demo                         # demostración
python -m openjam cancion.gp5 --instrument guitar
python -m openjam --help                         # todas las opciones (en inglés)
```

Abre UltraStar, MusicXML (MuseScore), MIDI, Guitar Pro, WAV/MP3 y carpetas/zips de pistas separadas.

## Documentación

Por ahora, la documentación detallada está en portugués:

- [**Manual**](docs/manual.md): teclas, formatos, pistas, letra, cada instrumento, arquitectura y pruebas
- [**Cómo preparar canciones** (PDF)](docs/preparar-musicas/OpenJam-Preparar-canciones-es.pdf): paso a paso ilustrado
- [**Modo Profesor** e idiomas](docs/professor.md)
- [Actividades del profesor](docs/atividades.md), y la [guía para generar actividades con IA](docs/guia-atividades-para-ia.md)
- [Estudiar](docs/estudar.md) · [Grupo](docs/turma.md) · [Avatar](docs/avatar.md)
- [Guitarra](docs/guitarra.md) · [Bajo](docs/baixo.md) · [Teclado y batería](docs/teclado-bateria.md) · [Detección](docs/deteccao.md)
- [Generar los instaladores](packaging/README.md) · [Herramientas](ferramentas/README.md)

Pruebas: `python -m pytest tests`

## Licencia

MIT, ver `LICENSE`. Los créditos de terceros (Noto Emoji, DiceBear y sus estilos) están en el
[manual](docs/manual.md#créditos).
