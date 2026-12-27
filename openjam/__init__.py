"""OpenJam — estudo de música open source."""
import os as _os

# Identificador da janela (Wayland: app_id; X11: WM_CLASS). É por ele que o GNOME/KDE acham
# o atalho openjam.desktop — e o ícone. Precisa estar definido antes do pygame.init().
_os.environ.setdefault("SDL_VIDEO_WAYLAND_WMCLASS", "openjam")
_os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "openjam")
__version__ = "0.10.0"
