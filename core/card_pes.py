"""4.47: card do auxiliar técnico por cima do PES durante a partida.

O overlay do Sider só desenha uma faixa inteira no alto ou embaixo da tela e só aparece apertando a tecla; por
isso o card é uma janelinha do próprio app (este arquivo roda num processo separado): sempre por cima, não pega
o foco do jogo e o clique atravessa. Funciona com o PES em modo janela sem borda (o app já deixa assim).

O app escreve data/card_pes.json: {"id", "titulo", "nome", "texto", "energia", "foto", "lado": "esq"|"dir",
"segundos"}. Cada id novo aparece uma vez, no canto do HUD do nosso time, por alguns segundos.

Uso: pythonw core/card_pes.py <pasta data> <pid do app>
"""
import json
import os
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

COR_FUNDO = (14, 22, 18)
COR_BORDA = (40, 60, 48)
COR_LIME = (155, 229, 100)
COR_TXT = (232, 240, 234)
COR_MUT = (160, 178, 166)
CHAVE = '#010203'            # cor que vira transparente (cantos arredondados)


def _fonte(nome, tam):
    from PIL import ImageFont
    neg = 'b' in nome.replace('.ttf', '')[-1:]
    nomes = [nome, 'arialbd.ttf' if neg else 'arial.ttf',
             'DejaVuSans-Bold.ttf' if neg else 'DejaVuSans.ttf']
    pastas = ['', os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'), '/usr/share/fonts/truetype/dejavu']
    for n in nomes:
        for p in pastas:
            try:
                return ImageFont.truetype(os.path.join(p, n) if p else n, tam)
            except Exception:
                pass
    return ImageFont.load_default()


def _cor_energia(e):
    return (230, 80, 70) if e <= 40 else (240, 170, 60) if e <= 60 else COR_LIME


def _caber(d, txt, fonte, larg):
    if d.textlength(txt, font=fonte) <= larg:
        return txt
    while txt and d.textlength(txt + '…', font=fonte) > larg:
        txt = txt[:-1]
    return txt.rstrip() + '…'


def _linhas(d, txt, fonte, larg, maxl):
    out, cur = [], ''
    for p in txt.split():
        t = (cur + ' ' + p).strip()
        if d.textlength(t, font=fonte) <= larg or not cur:
            cur = t
        else:
            out.append(cur)
            cur = p
    if cur:
        out.append(cur)
    if len(out) > maxl:
        out = out[:maxl]
        out[-1] = _caber(d, out[-1] + ' …', fonte, larg)
    return [_caber(d, x, fonte, larg) for x in out]


def desenhar(card, escala=1.0):
    """Imagem RGB do card (o fundo fora do retângulo arredondado fica na cor CHAVE)."""
    from PIL import Image, ImageDraw
    s = max(0.6, min(2.5, escala))
    W, H = int(440 * s), int(118 * s)
    im = Image.new('RGB', (W, H), (1, 2, 3))
    d = ImageDraw.Draw(im)
    r = int(14 * s)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=COR_FUNDO, outline=COR_BORDA, width=max(1, int(2 * s)))
    d.rounded_rectangle((0, 0, int(7 * s), H - 1), radius=r, fill=COR_LIME)
    d.rectangle((int(4 * s), 0, int(7 * s), H - 1), fill=COR_LIME)
    # foto
    fx, fy, fs = int(18 * s), int(15 * s), int(88 * s)
    foto = None
    try:
        if card.get('foto') and os.path.exists(card['foto']):
            foto = Image.open(card['foto']).convert('RGBA')
    except Exception:
        foto = None
    d.ellipse((fx, fy, fx + fs, fy + fs), fill=(30, 44, 36))
    if foto:
        foto.thumbnail((fs, fs))
        mask = Image.new('L', (fs, fs), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, fs - 1, fs - 1), fill=255)
        base = Image.new('RGBA', (fs, fs), (30, 44, 36, 255))
        base.alpha_composite(foto, ((fs - foto.width) // 2, (fs - foto.height) // 2))
        im.paste(base.convert('RGB'), (fx, fy), mask)
    else:                                   # sem foto: iniciais
        ini = ''.join(p[0] for p in (card.get('nome') or '?').split()[:2]).upper()
        fi = _fonte('segoeuib.ttf', int(30 * s))
        d.text((fx + fs / 2, fy + fs / 2), ini, font=fi, fill=COR_MUT, anchor='mm')
    # textos
    tx = fx + fs + int(16 * s)
    larg = W - tx - int(14 * s)
    d.text((tx, int(10 * s)), (card.get('titulo') or 'AUXILIAR TÉCNICO').upper(), font=_fonte('segoeuib.ttf', int(14 * s)), fill=COR_LIME)
    nome = card.get('nome') or ''
    fn = _fonte('segoeuib.ttf', int(22 * s))
    nome = _caber(d, nome, fn, larg)
    d.text((tx, int(27 * s)), nome, font=fn, fill=COR_TXT)
    ft = _fonte('segoeui.ttf', int(15 * s))
    for i, linha in enumerate(_linhas(d, card.get('texto') or '', ft, larg, 2)):
        d.text((tx, int((56 + 18 * i) * s)), linha, font=ft, fill=COR_MUT)
    e = card.get('energia')
    if isinstance(e, (int, float)):
        by, bh = int(99 * s), max(3, int(7 * s))
        d.rounded_rectangle((tx, by, tx + larg, by + bh), radius=bh // 2, fill=(36, 52, 42))
        d.rounded_rectangle((tx, by, tx + max(bh, int(larg * max(0, min(100, e)) / 100)), by + bh), radius=bh // 2,
                            fill=_cor_energia(e))
    return im


def _janela_pes():
    """(x, y, largura, altura) da janela do PES na tela, ou None."""
    try:
        from core import janela_pes
        ctypes, wintypes, u, k = janela_pes._api()
        h = janela_pes._janela(ctypes, wintypes, u, k)
        if not h or u.IsIconic(h):
            return None
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        return None


def posicao(jan, w, h, lado):
    """Canto do HUD do nosso time: acima da barrinha com o nome do jogador (embaixo, à esquerda para quem joga
    em casa e à direita para o visitante)."""
    x0, y0, W, H = jan
    mx = int(W * 0.035)
    x = x0 + mx if lado != 'dir' else x0 + W - mx - w
    y = y0 + int(H * 0.80) - h
    return x, y


def main(pasta_data, pid_pai):
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)       # coordenadas reais, igual à janela do PES
    except Exception:
        pass
    import tkinter as tk
    from PIL import ImageTk

    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    pai = k.OpenProcess(0x00100000, False, int(pid_pai))     # SYNCHRONIZE
    arq = os.path.join(pasta_data, 'card_pes.json')

    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=CHAVE)
    root.attributes('-alpha', 0.0)
    root.attributes('-topmost', True)
    try:
        root.attributes('-transparentcolor', CHAVE)
    except Exception:
        pass
    lab = tk.Label(root, bd=0, bg=CHAVE)
    lab.pack()
    root.geometry('10x10+-2000+-2000')
    root.update()
    u.GetParent.restype = ctypes.c_void_p
    hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
    u.GetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_long)
    ex = u.GetWindowLongW(ctypes.c_void_p(hwnd), -20)
    # camada + clique atravessa + não aparece na barra de tarefas + não pega o foco + sempre por cima
    u.SetWindowLongW(ctypes.c_void_p(hwnd), -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8)
    u.SetWindowPos.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint)

    estado = {'visto': None, 'img': None, 'fim': 0.0, 'alfa': 0.0}
    try:                                    # o que já estava no arquivo quando o card abriu não aparece de novo
        estado['visto'] = json.load(open(arq, encoding='utf-8')).get('id')
    except Exception:
        pass

    def mostrar(card):
        jan = _janela_pes()
        if not jan:
            return
        im = desenhar(card, jan[3] / 1080.0)
        estado['img'] = ImageTk.PhotoImage(im)
        lab.configure(image=estado['img'])
        x, y = posicao(jan, im.width, im.height, card.get('lado'))
        root.geometry(f'{im.width}x{im.height}+{x}+{y}')
        root.update_idletasks()
        u.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), x, y, im.width, im.height, 0x10 | 0x40)   # TOPMOST, sem ativar
        estado['fim'] = time.time() + float(card.get('segundos') or 7)

    def laco():
        if not pai or k.WaitForSingleObject(ctypes.c_void_p(pai), 0) != 0x102:     # o app fechou
            root.destroy()
            return
        agora = time.time()
        try:
            c = json.load(open(arq, encoding='utf-8'))
            if c.get('id') and c.get('id') != estado['visto']:
                estado['visto'] = c['id']
                if agora - float(c.get('criado') or agora) < 20:
                    mostrar(c)
        except Exception:
            pass
        alvo = 0.94 if agora < estado['fim'] else 0.0
        a = estado['alfa']
        if abs(a - alvo) > 0.01:
            a = a + (0.16 if alvo > a else -0.12)
            a = max(0.0, min(0.94, a))
            estado['alfa'] = a
            root.attributes('-alpha', a)
        root.after(50 if (a != alvo) else 300, laco)

    root.after(300, laco)
    root.mainloop()


def iniciar(pasta_data, log=None):
    """Abre o processo do card (só Windows). Devolve o Popen ou None."""
    if os.name != 'nt':
        return None
    import subprocess
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    if os.path.exists(w):
        exe = w
    try:
        return subprocess.Popen([exe, os.path.abspath(__file__), pasta_data, str(os.getpid())],
                                cwd=os.path.dirname(AQUI), creationflags=0x08000000)
    except Exception as e:
        if log:
            log('card do auxiliar: não abriu', e)
        return None


if __name__ == '__main__':
    if len(sys.argv) >= 3:
        main(sys.argv[1], sys.argv[2])
