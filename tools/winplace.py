"""Abrir una página de Firefox en un monitor concreto (solo Windows; Fase 8).

Mejor esfuerzo: si no hay ese monitor, no es Windows o Firefox no abre una ventana nueva a tiempo, la página
se abre igual (donde Firefox quiera) y simplemente no se mueve. Nunca lanza errores hacia JARVIS.

Monitor 1 = el principal; 2, 3... = los demás de izquierda a derecha.
"""
import sys
import time

FIREFOX_CLASS = "MozillaWindowClass"
Rect = tuple  # (izquierda, arriba, derecha, abajo) del área de trabajo (sin barra de tareas)


def pick_monitor(monitors: list, n) -> Rect | None:
    """El monitor número `n` (1 = principal) o None si no existe."""
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(monitors):
        return None
    return monitors[n - 1]


def open_on_monitor(url: str, monitor, opener, *, get_monitors=None, list_windows=None, mover=None,
                    sleep=time.sleep, timeout: float = 8.0, poll: float = 0.25) -> bool:
    """Abre `url` con `opener` y mueve la ventana nueva al monitor `monitor`. Devuelve True si la movió."""
    try:
        get_monitors = get_monitors or win_monitors
        list_windows, mover = list_windows or win_firefox_windows, mover or win_move
        rect = pick_monitor(get_monitors(), monitor)
        before = list_windows() if rect else set()
    except Exception:
        rect, before = None, set()
    opener(url)
    if rect is None:
        return False
    try:
        waited = 0.0
        while waited <= timeout:
            sleep(poll)
            waited += poll
            new = list_windows() - before
            if new:
                sleep(0.3)                       # deja que Firefox termine de dibujar la ventana
                mover(max(new), rect)            # la más reciente
                return True
    except Exception:
        pass
    return False


# ------------------------------------------------------------------ Windows (ctypes, sin dependencias)
def win_monitors() -> list[Rect]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.windll.user32
    found: list[tuple[bool, Rect]] = []
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                wintypes.LPARAM)

    def cb(hmon, hdc, lprect, lparam):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            w = info.rcWork
            found.append((bool(info.dwFlags & 1), (w.left, w.top, w.right, w.bottom)))
        return True

    with _per_monitor_dpi():
        user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    found.sort(key=lambda m: (not m[0], m[1][0]))      # principal primero, luego por posición
    return [r for _, r in found]


def win_firefox_windows() -> set[int]:
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    out: set[int] = set()
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value == FIREFOX_CLASS:
                out.add(int(hwnd))
        return True

    user32.EnumWindows(proc_t(cb), 0)
    return out


def win_move(hwnd: int, rect: Rect) -> None:
    """Lleva la ventana al monitor y la maximiza ahí."""
    import ctypes
    user32 = ctypes.windll.user32
    left, top, right, bottom = rect
    with _per_monitor_dpi():
        user32.ShowWindow(hwnd, 9)                                        # SW_RESTORE
        user32.SetWindowPos(hwnd, 0, left + 40, top + 40, max(400, right - left - 80), max(300, bottom - top - 80),
                            0x0004 | 0x0010)                              # sin cambiar el orden Z ni activar
        user32.ShowWindow(hwnd, 3)                                        # SW_MAXIMIZE (en ese monitor)


class _per_monitor_dpi:
    """Coordenadas reales de cada monitor (con escalado de pantalla, Windows las "virtualiza" si no)."""

    def __enter__(self):
        self.old = None
        try:
            import ctypes
            self.old = ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2
        except Exception:
            pass

    def __exit__(self, *exc):
        try:
            if self.old:
                import ctypes
                ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.old))
        except Exception:
            pass
