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
    depois = u.GetWindowLongPtrW(h, GWL_STYLE) & 0xFFFFFFFF
    if borda and depois == est:
        # o PES roda como administrador: o Windows não deixa um programa comum mexer na janela dele
        _ultimo.update(hora=time.time(), negado=True, motivo=motivo)
        return {'ok': False, 'motivo': 'negado', 'hwnd': h}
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
            if _ajudante_vivo():
                continue                         # a cópia com permissão de administrador cuida disso
            r = tirar_borda()
            if r.get('motivo') == 'negado':
                tentativas[h] = 3
                if log:
                    log('janela_pes: o PES roda como administrador; o app precisa de permissão para mexer na janela')
                continue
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


# ---------------------------------------------------------------- 4.34: ajudante com permissão de administrador
# O PES (com o Sider) roda como administrador e o Windows não deixa um programa comum mexer na janela dele.
# O app abre uma cópia pequena deste arquivo como administrador (o Windows pergunta uma vez); ela vigia a janela
# do PES e fecha sozinha quando o app fecha.
_STATUS = None


def _status_arq(pasta_data):
    return os.path.join(pasta_data, 'janela_admin.json')


def _ajudante_vivo():
    """Ajudante rodando E vigiando ESTE app. 4.42.1: depois de o app reiniciar (atualização ou ⏻), o ajudante do
    app anterior ainda escreve o arquivo por alguns segundos antes de fechar junto com ele; sem conferir de quem ele
    é, o app novo achava que já havia ajudante, não abria outro e a janela ficava com borda."""
    if not _STATUS:
        return False
    try:
        import json
        st = json.load(open(_STATUS, encoding='utf-8'))
        return time.time() - st.get('hora', 0) < 15 and int(st.get('pai') or 0) == os.getpid()
    except Exception:
        return False


def ajudante_estado():
    if not _STATUS:
        return {}
    try:
        import json
        st = json.load(open(_STATUS, encoding='utf-8'))
        st['vivo'] = time.time() - st.get('hora', 0) < 15 and int(st.get('pai') or 0) == os.getpid()
        return st
    except Exception:
        return {}


def iniciar_ajudante(pasta_data):
    """Abre o ajudante como administrador (o Windows mostra a pergunta de permissão)."""
    global _STATUS
    _STATUS = _status_arq(pasta_data)
    if os.name != 'nt':
        return False
    if _ajudante_vivo():
        return True
    import ctypes
    import sys
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    if os.path.exists(w):
        exe = w
    args = f'"{os.path.abspath(__file__)}" --ajudante {os.getpid()} "{pasta_data}"'
    r = ctypes.windll.shell32.ShellExecuteW(None, 'runas', exe, args, os.path.dirname(os.path.abspath(__file__)), 0)
    return r > 32


def preparar(pasta_data):
    global _STATUS
    _STATUS = _status_arq(pasta_data)


def _ajudante(pid_pai, pasta_data):
    import ctypes
    import json
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    pai = k.OpenProcess(0x00100000, False, int(pid_pai))       # SYNCHRONIZE
    arq = _status_arq(pasta_data)
    tentativas, ultimo = {}, None
    while True:
        if not pai or k.WaitForSingleObject(pai, 0) != 0x102:    # o app fechou
            break
        try:
            ctypes_, wintypes, u, kk = _api()
            _dpi(u)
            h = _janela(ctypes_, wintypes, u, kk)
            if h and tentativas.get(h, 0) < 3:
                r = tirar_borda()
                if r.get('feito'):
                    tentativas[h] = tentativas.get(h, 0) + 1
                    ultimo = {'acao': f"sem borda {r.get('monitor')}", 'antes': r.get('motivo'), 'vez': tentativas[h]}
                elif r.get('motivo') == 'negado':
                    tentativas[h] = 3
                    ultimo = {'acao': 'negado mesmo como administrador'}
            if not h:
                tentativas.clear()
        except Exception as e:
            ultimo = {'erro': str(e)}
        try:
            json.dump({'hora': time.time(), 'pai': int(pid_pai), **(ultimo or {})}, open(arq, 'w', encoding='utf-8'))
        except Exception:
            pass
        time.sleep(3)


if __name__ == '__main__':
    import sys
    if len(sys.argv) >= 4 and sys.argv[1] == '--ajudante':
        _ajudante(sys.argv[2], sys.argv[3])
