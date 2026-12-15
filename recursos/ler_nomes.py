# -*- coding: utf-8 -*-
"""Lê os NOMES dos jogadores da memória do PES (GOGOSZ Ultimate) — só leitura.

No Ultimate os nomes não ficam no save nem no EDIT: ficam no banco de dados do patch, que o jogo carrega na
memória. Este programa:
  1. lê do save os números (ids) dos jogadores do seu elenco;
  2. abre o PES2021.exe SÓ PARA LER (não escreve nada na memória, no save nem na pasta do jogo);
  3. procura esses ids na memória e, ao lado de cada um, o nome (mesmo formato de ficha do EDIT: 312 bytes,
     nome em +0x36);
  4. achando a tabela, lê TODOS os jogadores dela e grava em data\\nomes_memoria.json (o app usa na hora).
Tudo o que ele viu vai também para data\\nomes_diagnostico.txt (para o Claude analisar se algo não bater).

5.0.5: na mesma passada ele também procura, SÓ LENDO:
  5. a carreira carregada na memória: pedaços do save (já decifrado) servem de "impressão digital"; onde vários
     batem no mesmo lugar, ele copia aquele trecho da memória e compara com o save (o que mudou = o que o jogo
     e os scripts do patch, como o calendário do ScheduleGOGOSZ, alteraram e ainda não gravaram);
  6. o nome do seu clube (texto) e o que está em volta (tabelas de times);
  7. a ficha COMPLETA (312 bytes) de cada jogador achado, não só nome e atributos.
Isso vai para a pasta data\\memoria (arquivos .gz). Nada disso é usado pelo app ainda: é para o Claude estudar.

Use com o PES aberto e a carreira carregada (pode ficar no menu da Liga Master).
"""
import ctypes
import ctypes.wintypes as wt
import glob
import json
import os
import re
import struct
import sys
import time
from collections import Counter

PASTA_APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PASTA_APP)
DATA = os.path.join(PASTA_APP, 'data')
SAIDA = os.path.join(DATA, 'nomes_memoria.json')
DIAG = os.path.join(DATA, 'nomes_diagnostico.txt')
PASTA_MEM = os.path.join(DATA, 'memoria')
BLOCO = 64 * 2**20
SOBRA = 4096                  # blocos se sobrepõem um pouco para não perder o que cai na emenda
R = 312                       # ficha de jogador do PES 2021 (a mesma do EDIT)
NOME = 0x36
POSICOES = ['GL', 'ZAG', 'LE', 'LD', 'VOL', 'MEI', 'ME', 'MD', 'MEI', 'PE', 'PD', 'ATA', 'ATA']

LINHAS = []


def diz(*a):
    t = ' '.join(str(x) for x in a)
    print(t)
    LINHAS.append(t)


def gravar_diag():
    os.makedirs(DATA, exist_ok=True)
    with open(DIAG, 'w', encoding='utf-8') as f:
        f.write('\n'.join(LINHAS) + '\n')


# ---------------- ids do elenco, lidos do save ----------------
def ids_do_save():
    from core import savedata
    cfg = json.load(open(os.path.join(DATA, 'config.json'), encoding='utf-8'))
    cands = [p for p in glob.glob(os.path.join(cfg.get('pasta_saves', ''), '*', 'save', 'ML*'))
             if re.fullmatch(r'ML[0-9A-F]{8}', os.path.basename(p))]
    if not cands:
        raise SystemExit('Não achei o save. Confira a pasta dos saves no app (Sistema).')
    path = max(cands, key=os.path.getmtime)
    car = savedata.Career(path, cfg.get('time_id') or 137)
    d = bytes(car.sf.data)
    idx = savedata.team_index(d, car.team_id)
    ids = list(savedata.elenco(d, idx))
    diz(f'Save: {os.path.basename(path)} · {car.slot_name} · {car.date} · {len(ids)} jogadores no elenco')
    try:
        jr = [j['id'] if isinstance(j, dict) else j for j in (savedata.juniores(d) if hasattr(savedata, 'juniores') else [])]
    except Exception:
        jr = []
    return ids, jr, d, (car.clube or '')


# ---------------- memória do jogo (só leitura) ----------------
k32 = ctypes.WinDLL('kernel32', use_last_error=True) if os.name == 'nt' else None
LEITURA = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}
MEM_COMMIT = 0x1000
SO_LER = 0x0010 | 0x0400            # PROCESS_VM_READ | PROCESS_QUERY_INFORMATION (nada de escrita)


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_ulonglong), ('AllocationBase', ctypes.c_ulonglong),
                ('AllocationProtect', wt.DWORD), ('_a', wt.DWORD), ('RegionSize', ctypes.c_ulonglong),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD), ('_b', wt.DWORD)]


class PE32(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD), ('cntThreads', wt.DWORD),
                ('th32ParentProcessID', wt.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wt.DWORD),
                ('szExeFile', ctypes.c_wchar * 260)]


def preparar_k32():
    k32.OpenProcess.restype = wt.HANDLE
    k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_ulonglong, ctypes.POINTER(MBI), ctypes.c_size_t]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_ulonglong, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE


def achar_pes():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    e = PE32()
    e.dwSize = ctypes.sizeof(PE32)
    ok = k32.Process32FirstW(snap, ctypes.byref(e))
    pid = None
    while ok:
        if e.szExeFile.lower() == 'pes2021.exe':
            pid = e.th32ProcessID
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return pid


def ler(h, end, n):
    buf = ctypes.create_string_buffer(n)
    lidos = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, end, buf, n, ctypes.byref(lidos)):
        return None
    return buf.raw[:lidos.value]


def regioes(h):
    end, mbi = 0, MBI()
    while k32.VirtualQueryEx(h, end, ctypes.byref(mbi), ctypes.sizeof(mbi)):
        if mbi.State == MEM_COMMIT and not (mbi.Protect & 0x100) and (mbi.Protect & 0xFF) in LEITURA:
            yield mbi.BaseAddress, mbi.RegionSize
        end = mbi.BaseAddress + mbi.RegionSize
        if end >= 0x7FFFFFFFFFFF:
            break


# ---------------- reconhecer uma ficha ----------------
def nome_em(b, o):
    if o < 0 or o + NOME + 0x3e > len(b):
        return None
    nm = b[o + NOME:o + NOME + 0x3e].split(b'\0')[0]
    if not 2 <= len(nm) <= 60:
        return None
    try:
        t = nm.decode('utf-8').strip()
    except UnicodeDecodeError:
        return None
    if not t[:1].isalpha() or any(ord(c) < 32 for c in t):
        return None
    return t


def ficha(b, o):
    pid = struct.unpack_from('<I', b, o)[0]
    nm = nome_em(b, o)
    if not nm or not 0 < pid < 2_000_000_000:
        return None
    pos = (int.from_bytes(b[o + 0x21:o + 0x23], 'little') >> 5) & 15
    return pid, {'nome': nm, 'altura': b[o + 0x0a], 'pos': POSICOES[pos] if pos < len(POSICOES) else '',
                 'ficha': b[o:o + NOME].hex(), '_raw': bytes(b[o:o + R])}


def varrer_tabela(b, o):
    """A partir de uma ficha boa, anda para trás e para frente de 312 em 312 bytes enquanto houver fichas."""
    out = {}
    for passo in (-R, R):
        p, falhas = o, 0
        while 0 <= p and p + R <= len(b) and falhas < 40:
            f = ficha(b, p)
            if f:
                out.setdefault(f[0], f[1])
                falhas = 0
            else:
                falhas += 1
            p += passo
    return out


def texto_perto(b, o, ate=0x140):
    """Primeiro texto (4+ letras) depois do id: onde o nome está, se o formato for outro."""
    m = re.search(rb'[A-Za-z\xc3][A-Za-z\xc0-\xff \.\'\-]{3,40}', b[o + 4:o + ate])
    return (m.start() + 4, m.group().decode('utf-8', 'replace')) if m else None


# ---------------- impressões digitais do save ----------------
def digitais(d, quantas=16, tam=32):
    """Pedaços de 32 bytes espalhados pelo save, com bytes bem variados (nada de trechos de zeros), para
    reconhecer a carreira se ela estiver copiada na memória."""
    out = []
    for k in range(1, quantas + 1):
        o = len(d) * k // (quantas + 1)
        fim = min(len(d) - tam, o + 8192)
        while o < fim:
            w = d[o:o + tam]
            if len(set(w)) >= 18:
                out.append((o, bytes(w)))
                break
            o += 16
    return out


def ler_faixa(h, end, n):
    """Lê n bytes a partir de end; pedaços que o Windows não deixa ler ficam zerados."""
    partes, ok = [], 0
    for p in range(0, n, 2**20):
        m = min(2**20, n - p)
        b = ler(h, end + p, m)
        if b and len(b) == m:
            ok += m
            partes.append(b)
        else:
            partes.append(b'\0' * m)
    return b''.join(partes), ok / max(1, n)


def gravar_gz(nome, dados):
    import gzip
    os.makedirs(PASTA_MEM, exist_ok=True)
    with gzip.open(os.path.join(PASTA_MEM, nome), 'wb', compresslevel=6) as f:
        f.write(dados)


def comparar(save, mem):
    """Quanto da cópia na memória é igual ao save e onde estão as diferenças (trechos)."""
    import numpy as np
    a = np.frombuffer(save, np.uint8)
    b = np.frombuffer(mem[:len(save)], np.uint8)
    dif = np.flatnonzero(a != b)
    trechos = []
    if len(dif):
        ini = ant = int(dif[0])
        for x in dif[1:]:
            x = int(x)
            if x - ant > 32:
                trechos.append((ini, ant - ini + 1))
                ini = x
            ant = x
        trechos.append((ini, ant - ini + 1))
    return 1 - len(dif) / max(1, len(a)), trechos


PARADO = ('Leitura da memória DESLIGADA (5.0.6): em 15/12/2026 o PES fechou poucos segundos depois que este '
          'programa começou a ler a memória. O patch protege o jogo contra leitura de fora, então o app não faz mais '
          'isso. Nada foi alterado no jogo nem no save.')


def main():
    if '--forcar-leitura-memoria' not in sys.argv:
        diz(PARADO)
        return
    os.makedirs(DATA, exist_ok=True)
    diz('Leitura da memória do PES (nomes e dados da carreira) —', time.strftime('%d/%m/%Y %H:%M:%S'))
    ids, juniores, save, clube = ids_do_save()
    alvo = [i for i in ids if i][:16]
    diz('ids procurados:', alvo)
    if os.name != 'nt':
        raise SystemExit('Só funciona no Windows, com o PES aberto.')
    preparar_k32()
    pid = achar_pes()
    if not pid:
        diz('O PES2021.exe não está aberto. Abra o jogo, carregue a carreira e rode de novo.')
        return
    h = k32.OpenProcess(SO_LER, False, pid)
    if not h:
        diz('O Windows não deixou ler o jogo (erro', ctypes.get_last_error(), '). Tente com o botão direito >',
            '"Executar como administrador" no .bat.')
        return
    diz(f'PES aberto (processo {pid}). Procurando... (pode levar de 2 a 6 minutos; não feche o jogo)')
    padroes = {i: struct.pack('<I', i) for i in alvo}
    dig = digitais(save)
    textos = {}
    if clube:
        textos['utf8'] = clube.encode('utf-8')
        textos['utf16'] = clube.encode('utf-16-le')
    diz(f'Save: {len(save)} bytes · {len(dig)} impressões digitais · texto procurado: "{clube}"')
    achados = {}                 # pid -> ficha
    deltas = Counter()
    exemplos = []
    hits_dig = {}                # endereço -> deslocamento no save
    hits_txt = {}                # endereço -> (tipo, 2 KB em volta)
    lido_total, aviso = 0, 2**30
    t0 = time.time()
    for base, size in regioes(h):
        pos = 0
        while pos < size:
            ini = pos
            n = min(BLOCO, size - pos)
            pos += n
            b = ler(h, base + ini, min(n + SOBRA, size - ini))
            if not b:
                continue
            lido_total += n
            if lido_total >= aviso:
                print(f'  ... {lido_total / 2**30:.0f} GB lidos ({time.time() - t0:.0f} s)')
                aviso += 2**30
            end0 = base + ini
            for i, pad in padroes.items():
                s = 0
                while True:
                    o = b.find(pad, s)
                    if o < 0:
                        break
                    s = o + 1
                    if nome_em(b, o):
                        tab = varrer_tabela(b, o)
                        if len(tab) > len(achados) // 4 or i not in achados:
                            novos = {k: v for k, v in tab.items() if k not in achados}
                            if novos:
                                diz(f'  tabela em 0x{end0 + o:x}: +{len(novos)} fichas (id {i} = {tab.get(i, {}).get("nome")})')
                            achados.update(novos)
                    else:
                        tp = texto_perto(b, o)
                        if tp:
                            deltas[tp[0]] += 1
                            if len(exemplos) < 12:
                                exemplos.append((i, end0 + o, tp, b[max(0, o - 16):o + 0x100].hex()))
            for off, pad in dig:
                s = 0
                while len(hits_dig) < 400:
                    o = b.find(pad, s)
                    if o < 0:
                        break
                    s = o + 1
                    hits_dig[end0 + o] = off
            for tipo, pad in textos.items():
                s = 0
                while len(hits_txt) < 60:
                    o = b.find(pad, s)
                    if o < 0:
                        break
                    s = o + 1
                    if end0 + o not in hits_txt:
                        hits_txt[end0 + o] = (tipo, bytes(b[max(0, o - 1024):o + 1024]), min(o, 1024))
    diz(f'Memória lida: {lido_total / 2**30:.1f} GB em {time.time() - t0:.0f} s')

    # ---------- nomes (como antes) ----------
    meus = {i: achados[i]['nome'] for i in alvo if i in achados}
    diz(f'Do elenco: {len(meus)} de {len(alvo)} achados no formato de ficha (312 bytes).')
    for i, nm in meus.items():
        diz(f'  {i}: {nm}')
    diz(f'Total de fichas lidas: {len(achados)}')
    if not achados:
        diz('\nNão achei as fichas no formato conhecido. Pistas para o Claude:')
        diz('  distância id → primeiro texto (mais comuns):', deltas.most_common(10))
        for i, end, tp, hx in exemplos:
            diz(f'  id {i} em 0x{end:x}: texto "{tp[1]}" a +0x{tp[0]:x}')
            diz('   ', hx)
    else:
        brutos = b''.join(v.pop('_raw') for v in achados.values())
        with open(SAIDA, 'w', encoding='utf-8') as f:
            json.dump({'lido_em': time.strftime('%Y-%m-%d %H:%M:%S'), 'total': len(achados),
                       'jogadores': {str(k): v for k, v in achados.items()}}, f, ensure_ascii=False)
        gravar_gz('fichas_completas.bin.gz', brutos)
        diz(f'\nPronto: {len(achados)} jogadores gravados em data\\nomes_memoria.json.')
        diz('O app passa a mostrar os nomes na próxima leitura do save (ou reinicie o app no botão ⏻).')

    # ---------- a carreira na memória ----------
    try:
        diz('\nCarreira na memória:')
        votos = Counter(end - off for end, off in hits_dig.items())
        diz(f'  impressões digitais achadas: {len(hits_dig)} · lugares candidatos: {len(votos)}')
        copias = [(b0, v) for b0, v in votos.most_common(6) if v >= 2][:3]
        indice = {'save_bytes': len(save), 'copias': [], 'trechos': [], 'textos': []}
        gravar_gz('save_decifrado.bin.gz', save)
        for k, (b0, v) in enumerate(copias, 1):
            mem, okf = ler_faixa(h, b0, len(save))
            igual, dif = comparar(save, mem)
            gravar_gz(f'carreira_memoria_{k}.bin.gz', mem)
            diz(f'  cópia {k} em 0x{b0:x}: {v} impressões batem · {okf:.0%} legível · {igual:.1%} igual ao save · '
                f'{len(dif)} trechos diferentes')
            for o, n in sorted(dif, key=lambda t: -t[1])[:15]:
                diz(f'     diferença em +0x{o:x} ({n} bytes)')
            indice['copias'].append({'arquivo': f'carreira_memoria_{k}.bin.gz', 'endereco': b0, 'votos': v,
                                     'legivel': okf, 'igual': igual, 'diferencas': dif[:5000]})
        # impressões soltas (a carreira pode estar em pedaços): 64 KB em volta de cada uma
        bases = [b0 for b0, _ in copias]
        soltos = [(e, off) for e, off in sorted(hits_dig.items())
                  if not any(b0 <= e < b0 + len(save) for b0 in bases)][:40]
        pedacos = []
        for e, off in soltos:
            m = ler(h, e - 32768, 65536)
            if m:
                indice['trechos'].append({'endereco': e - 32768, 'save_off': off - 32768, 'pos': len(b''.join(pedacos)),
                                          'tam': len(m)})
                pedacos.append(m)
        if pedacos:
            gravar_gz('trechos_soltos.bin.gz', b''.join(pedacos))
            diz(f'  {len(pedacos)} pedaços soltos (64 KB cada) guardados')
        # o nome do clube e o que está em volta
        blocos = []
        for e, (tipo, m, rel) in sorted(hits_txt.items()):
            indice['textos'].append({'endereco': e, 'tipo': tipo, 'pos': sum(len(x) for x in blocos), 'rel': rel,
                                     'tam': len(m)})
            blocos.append(m)
        if blocos:
            gravar_gz('texto_clube.bin.gz', b''.join(blocos))
        diz(f'  "{clube}" na memória: {len(hits_txt)} vezes')
        with open(os.path.join(PASTA_MEM, 'indice.json'), 'w', encoding='utf-8') as f:
            json.dump(indice, f)
        diz('  Tudo em data\\memoria. Avise o Claude: ele lê essa pasta daí mesmo.')
    except Exception:
        import traceback
        diz(traceback.format_exc())
    k32.CloseHandle(h)


if __name__ == '__main__':
    try:
        main()
    except SystemExit as e:
        if e.code:
            diz(str(e.code))
    except Exception:
        import traceback
        diz(traceback.format_exc())
    finally:
        gravar_diag()
        if '--sem-pausa' not in sys.argv:
            input('\nAperte Enter para fechar.')
