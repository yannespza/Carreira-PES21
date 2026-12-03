"""Deixa a janela do PES sem borda, do tamanho do monitor (tela cheia "falsa").

Com o PES em modo Janela (Settings.exe), clicar no app em outro monitor não minimiza o jogo.
O Windows põe a borda e a barra de título na janela; aqui tiramos e esticamos a janela para o monitor
em que ela está. Só funciona no Windows; em outro sistema tudo devolve 'windows': False.
"""
import os
import time

NOMES = ('pes2021.exe',)
_cache_nome = {}
_ultimo = {'hora': 0, 'acao': None, 'erro': None}

WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_POPUP = 0x80000000
WS_EX_BORDAS = 0x00000001 | 0x00000200 | 0x00020000 | 0x00000100   # dlgmodal, client, static, window edge
GWL_STYLE = -16
GWL_EXSTYLE = -20


def _api():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
    u.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    u.MonitorFromWindow.restype = wintypes.HANDLE
    u.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    for f in ('IsWindowVisible', 'IsIconic'):
        getattr(u, f).argtypes = (wintypes.HWND,)
    u.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.c_void_p)
    u.GetWindowRect.argtypes = (wintypes.HWND, ctypes.c_void_p)
    u.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_wchar_p, ctypes.c_void_p)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return ctypes, wintypes, u, k


def _nome_processo(k, ctypes, wintypes, pid):
    if pid in _cache_nome:
        return _cache_nome[pid]
    nome = ''
    h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                nome = os.path.basename(buf.value).lower()
        finally:
            k.CloseHandle(h)
    if len(_cache_nome) > 500:
        _cache_nome.clear()
    _cache_nome[pid] = nome
    return nome


def _janela(ctypes, wintypes, u, k):
    """A maior janela visível do PES2021.exe (a do jogo, não a do console do Sider)."""
    achadas = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if _nome_processo(k, ctypes, wintypes, pid.value) in NOMES:
                r = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                achadas.append(((r.right - r.left) * (r.bottom - r.top), hwnd))
        except Exception:
            pass
        return True

    u.EnumWindows(proto(cb), 0)
    if not achadas:
        return None
    return max(achadas, key=lambda x: x[0])[1]


def _monitor(ctypes, wintypes, u, hwnd):
    class MONITORINFO(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    hm = u.MonitorFromWindow(hwnd, 2)                # MONITOR_DEFAULTTONEAREST
    if not hm or not u.GetMonitorInfoW(hm, ctypes.byref(mi)):
        return None
    r = mi.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top, bool(mi.dwFlags & 1)


def _dpi(u):
    """Coordenadas reais do monitor mesmo com o Windows em 125%/150% (só nesta thread)."""
    try:
        import ctypes
        u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        u.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # PER_MONITOR_AWARE_V2
    except Exception:
        pass


def estado():
    """Como está a janela do PES agora (para a aba Sistema)."""
    if os.name != 'nt':
        return {'windows': False}
    try:
        ctypes, wintypes, u, k = _api()
        _dpi(u)
        h = _janela(ctypes, wintypes, u, k)
        if not h:
            return {'windows': True, 'aberto': False, 'ultimo': dict(_ultimo)}
        est = u.GetWindowLongPtrW(h, GWL_STYLE) & 0xFFFFFFFF
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        mon = _monitor(ctypes, wintypes, u, h)
        borda = bool(est & WS_CAPTION) or bool(est & WS_THICKFRAME)
        cheio = bool(mon) and (r.left, r.top, r.right - r.left, r.bottom - r.top) == mon[:4]
        return {'windows': True, 'aberto': True, 'minimizado': bool(u.IsIconic(h)), 'borda': borda,
                'ocupa_monitor': cheio, 'tamanho': f'{r.right - r.left}x{r.bottom - r.top}',
                'monitor': f'{mon[2]}x{mon[3]}' if mon else None, 'principal': bool(mon and mon[4]),
                'ultimo': dict(_ultimo)}
    except Exception as e:
        return {'windows': True, 'erro': str(e)}


def tirar_borda():
    """Tira a borda da janela do PES e estica para o monitor dela. Devolve o que fez."""
    if os.name != 'nt':
        return {'ok': False, 'motivo': 'só no Windows'}
    ctypes, wintypes, u, k = _api()
    _dpi(u)
    h = _janela(ctypes, wintypes, u, k)
    if not h:
        return {'ok': False, 'motivo': 'PES fechado'}
    if u.IsIconic(h):
        return {'ok': False, 'motivo': 'minimizado',
                'dica': 'O PES está minimizado: ele está em tela cheia. Troque para Janela no Settings.exe.'}
    est = u.GetWindowLongPtrW(h, GWL_STYLE) & 0xFFFFFFFF
    exe = u.GetWindowLongPtrW(h, GWL_EXSTYLE) & 0xFFFFFFFF
    mon = _monitor(ctypes, wintypes, u, h)
    if not mon:
        return {'ok': False, 'motivo': 'monitor não encontrado'}
    r = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    borda = bool(est & (WS_CAPTION | WS_THICKFRAME))
    antes = (r.left, r.top, r.right - r.left, r.bottom - r.top)
    if not borda and antes == mon[:4]:
        return {'ok': True, 'feito': False, 'hwnd': h}
    motivo = ('borda ' if borda else '') + f'janela {antes[2]}x{antes[3]} em {antes[0]},{antes[1]}'
    novo = (est & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)) | WS_POPUP
    u.SetWindowLongPtrW(h, GWL_STYLE, novo)
    u.SetWindowLongPtrW(h, GWL_EXSTYLE, exe & ~WS_EX_BORDAS)
    # SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOOWNERZORDER | SWP_SHOWWINDOW
    u.SetWindowPos(h, None, mon[0], mon[1], mon[2], mon[3], 0x0020 | 0x0004 | 0x0200 | 0x0040)
    _ultimo.update(hora=time.time(), acao=f'sem borda {mon[2]}x{mon[3]}', erro=None, motivo=motivo)
    return {'ok': True, 'feito': True, 'monitor': f'{mon[2]}x{mon[3]}', 'motivo': motivo, 'hwnd': h}


def vigiar(cfg, log=None, intervalo=3.0):
    """Laço de fundo: com cfg['pes_sem_borda'] ligado, tira a borda quando o PES abre (uma janela nova).
    Se o jogo desfaz logo em seguida, tenta no máximo 3 vezes por janela e para: brigar com o jogo a cada
    3 segundos (como na 4.32.0) faz a tela piscar e pode travar o jogo."""
    if os.name != 'nt':
        return
    erros = 0
    tentativas = {}
    while True:
        time.sleep(intervalo)
        if not cfg.get('pes_sem_borda'):
            tentativas.clear()
            continue
        try:
            ctypes, wintypes, u, k = _api()
            h = _janela(ctypes, wintypes, u, k)
            if not h:
                tentativas.clear()
                _ultimo.pop('desistiu', None)
                continue
            if tentativas.get(h, 0) >= 3:
                continue
            r = tirar_borda()
            if r.get('feito'):
                tentativas[h] = tentativas.get(h, 0) + 1
                if log:
                    log('Janela do PES sem borda', r.get('monitor'), '| antes:', r.get('motivo'), '| vez', tentativas[h])
                if tentativas[h] >= 3:
                    _ultimo['desistiu'] = r.get('motivo')
                    if log:
                        log('janela_pes: o jogo desfaz a mudança; parei de insistir nesta janela')
            erros = 0
        except Exception as e:
            erros += 1
            _ultimo.update(erro=str(e))
            if erros in (1, 20) and log:
                log('janela_pes:', e)
