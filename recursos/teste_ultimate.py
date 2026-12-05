# -*- coding: utf-8 -*-
"""Teste do Ultimate (App Carreira) — confere se dá para ler e mudar a carreira com o jogo aberto, sem Sider.

Não mexe no save nem nos arquivos do jogo. Só:
  1. acha o processo do jogo;
  2. lista o que está carregado dentro dele (para ver se há algum Sider escondido);
  3. procura no executável as assinaturas que o app usava no PES 2021;
  4. acha o orçamento de transferências na memória;
  5. (se você quiser) soma € 1 milhão ao orçamento para você ver se muda na tela, e depois volta ao valor original.
Tudo o que ele vê vai para 'resultado_teste_ultimate.txt', na mesma pasta.
"""
import ctypes
import ctypes.wintypes as wt
import os
import re
import struct
import sys
import time

PASTA = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(PASTA, 'resultado_teste_ultimate.txt')
COTACAO = 4.3                 # R$ por € no PES 2021 (o Ultimate pode usar outra; o teste tenta as duas leituras)
SOMA_TESTE = 10_000           # € 1.000.000 em unidades de € 100

ASSINATURAS = {
    'orcamento (menu Negociações)': '8B 87 F4 CB 6E 01 89 45 C4 48 8D 55 C4 48 8D 4D D0',
    'energia em campo': 'F7 7D 18 48 83 C4 30',
    'fim do tempo (TEMPO_GOGOSZ)': 'F3 0F 58 C2 0F 2F D8 0F 93 C0 C3 F3 0F 10 05',
}

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)

PROCESS_ALL = 0x0010 | 0x0020 | 0x0008 | 0x0400 | 0x1000   # VM_READ | VM_WRITE | VM_OPERATION | QUERY_INFO | QUERY_LIMITED
MEM_COMMIT = 0x1000
LEITURA = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}            # READONLY, READWRITE, WRITECOPY, EXEC_READ, EXEC_RW, EXEC_WC
ESCRITA = {0x04, 0x08, 0x40, 0x80}


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_ulonglong), ('AllocationBase', ctypes.c_ulonglong),
                ('AllocationProtect', wt.DWORD), ('_a', wt.DWORD), ('RegionSize', ctypes.c_ulonglong),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD), ('_b', wt.DWORD)]


class PE32(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD), ('cntThreads', wt.DWORD),
                ('th32ParentProcessID', wt.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wt.DWORD),
                ('szExeFile', ctypes.c_wchar * 260)]


class PMC(ctypes.Structure):
    _fields_ = [('cb', wt.DWORD), ('PageFaultCount', wt.DWORD), ('PeakWorkingSetSize', ctypes.c_size_t),
                ('WorkingSetSize', ctypes.c_size_t), ('a', ctypes.c_size_t), ('b', ctypes.c_size_t),
                ('c', ctypes.c_size_t), ('d', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t),
                ('PeakPagefileUsage', ctypes.c_size_t)]


class MODINFO(ctypes.Structure):
    _fields_ = [('lpBaseOfDll', ctypes.c_void_p), ('SizeOfImage', wt.DWORD), ('EntryPoint', ctypes.c_void_p)]


k32.OpenProcess.restype = wt.HANDLE
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_ulonglong, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_ulonglong, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_ulonglong, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.POINTER(ctypes.c_size_t)]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD,
                                       ctypes.POINTER(wt.DWORD), wt.DWORD]
psapi.GetModuleFileNameExW.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_wchar_p, wt.DWORD]
psapi.GetModuleInformation.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD]

LINHAS = []


def diz(*a):
    t = ' '.join(str(x) for x in a)
    print(t)
    LINHAS.append(t)


def gravar_relatorio():
    try:
        with open(SAIDA, 'w', encoding='utf-8') as f:
            f.write('\n'.join(LINHAS) + '\n')
    except OSError as e:
        print('Não consegui gravar o relatório:', e)


def pergunta(txt, padrao=''):
    r = input(txt).strip()
    LINHAS.append(f'{txt}{r}')
    return r or padrao


def admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def processos():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    e = PE32()
    e.dwSize = ctypes.sizeof(PE32)
    out = []
    ok = k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out.append((e.th32ProcessID, e.szExeFile))
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def memoria_usada(pid):
    h = k32.OpenProcess(0x1000 | 0x0400, False, pid)
    if not h:
        return 0
    m = PMC()
    m.cb = ctypes.sizeof(PMC)
    v = m.WorkingSetSize if psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb) else 0
    k32.CloseHandle(h)
    return v


def escolher_jogo():
    procs = [(pid, nome, memoria_usada(pid)) for pid, nome in processos() if pid]
    palavras = ('pes', 'efootball', 'ultimate', 'gogosz', 'football', 'winning')
    provaveis = sorted((p for p in procs if any(w in p[1].lower() for w in palavras)), key=lambda p: -p[2])
    grandes = sorted((p for p in procs if p not in provaveis), key=lambda p: -p[2])[:6]
    lista = (provaveis + grandes)[:10]
    diz('\nProgramas abertos (os mais prováveis primeiro):')
    for i, (pid, nome, mem) in enumerate(lista, 1):
        diz(f'  {i}. {nome}  (processo {pid}, {mem / 2**30:.1f} GB de memória)')
    r = pergunta('\nNúmero do jogo [1]: ', '1')
    try:
        return lista[int(r) - 1]
    except (ValueError, IndexError):
        return lista[0]


def modulos(h):
    arr = (ctypes.c_void_p * 1024)()
    need = wt.DWORD()
    if not psapi.EnumProcessModulesEx(h, arr, ctypes.sizeof(arr), ctypes.byref(need), 0x03):
        return []
    out = []
    for i in range(min(need.value // ctypes.sizeof(ctypes.c_void_p), 1024)):
        buf = ctypes.create_unicode_buffer(520)
        psapi.GetModuleFileNameExW(h, arr[i], buf, 520)
        info = MODINFO()
        psapi.GetModuleInformation(h, arr[i], ctypes.byref(info), ctypes.sizeof(info))
        out.append((buf.value, info.lpBaseOfDll or 0, info.SizeOfImage))
    return out


def ler(h, end, n):
    buf = ctypes.create_string_buffer(n)
    lidos = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, end, buf, n, ctypes.byref(lidos)):
        return None
    return buf.raw[:lidos.value]


def escrever(h, end, dados):
    escr = ctypes.c_size_t()
    return bool(k32.WriteProcessMemory(h, end, dados, len(dados), ctypes.byref(escr))) and escr.value == len(dados)


def regioes(h, so_escrita=False):
    end, mbi = 0, MBI()
    while k32.VirtualQueryEx(h, end, ctypes.byref(mbi), ctypes.sizeof(mbi)):
        prot = mbi.Protect & 0xFF
        if mbi.State == MEM_COMMIT and not (mbi.Protect & 0x100) and prot in (ESCRITA if so_escrita else LEITURA):
            yield mbi.BaseAddress, mbi.RegionSize, mbi.Type
        end = mbi.BaseAddress + mbi.RegionSize
        if end >= 0x7FFFFFFFFFFF:
            break


def pedacos(h, so_escrita=True, tam=64 * 2**20):
    for base, size, tipo in regioes(h, so_escrita):
        pos = 0
        while pos < size:
            n = min(tam, size - pos)
            b = ler(h, base + pos, n + 0x20 if pos + n < size else n)
            if b:
                yield base + pos, b
            pos += n


def assinaturas(h, exe):
    nome, base, tam = exe
    diz(f'\nExecutável: {nome}\n  começa em 0x{base:x}, tamanho {tam / 2**20:.1f} MB')
    achou = {}
    trechos = [(b, sz) for b, sz, _ in regioes(h, False) if base <= b < base + tam]
    for rotulo, hexa in ASSINATURAS.items():
        alvo = bytes.fromhex(hexa)
        pos = None
        for b0, sz in trechos:
            p = 0
            while p < sz and pos is None:
                n = min(32 * 2**20, sz - p)
                b = ler(h, b0 + p, n + (len(alvo) if p + n < sz else 0))
                if b:
                    i = b.find(alvo)
                    if i >= 0:
                        pos = b0 + p + i - base
                p += n
            if pos is not None:
                break
        achou[rotulo] = pos
        diz(f'  assinatura "{rotulo}": ' + (f'ACHADA em exe+0x{pos:x}' if pos is not None else 'não achada'))
    return achou


def ler_save(caminho):
    """Usa o próprio código do App Carreira (pasta de cima) para ler o orçamento no save, se o formato bater."""
    sys.path.insert(0, os.path.dirname(PASTA))
    from core import pescrypt, savedata
    data = pescrypt.decrypt(open(caminho, 'rb').read()).data
    fin = savedata.find_finance_block(bytes(data))
    if fin is None:
        raise ValueError('bloco de finanças não encontrado')
    orc = struct.unpack_from('<I', data, fin)[0]
    teto = struct.unpack_from('<I', data, fin + 0x14)[0]
    return orc, teto


def numero(txt):
    d = re.sub(r'[^\d]', '', txt or '')
    return int(d) if d else None


def candidatos(valor_tela):
    """Valor da tela -> unidades de € 100 possíveis (tela em € ou em R$ com a cotação do jogo)."""
    if not valor_tela:
        return set()
    c = set()
    for v in (valor_tela / 100, valor_tela / COTACAO / 100):
        for d in range(-3, 4):
            c.add(int(round(v)) + d)
    return {x for x in c if x > 0}


def procurar_orcamento(h, orc_c, teto_c):
    import numpy as np
    alvo = np.array(sorted(orc_c), dtype='<u4')
    teto_a = np.array(sorted(teto_c), dtype='<u4') if teto_c else None
    achados, vistos = [], set()
    t0 = time.time()
    lidos = 0
    for base, b in pedacos(h):
        lidos += len(b)
        n = len(b) // 4 * 4
        if n < 0x20:
            continue
        a = np.frombuffer(b[:n], dtype='<u4')
        idx = np.nonzero(np.isin(a[:-6], alvo))[0]
        for i in idx:
            if a[i + 4] != a[i]:          # cópia do orçamento 0x10 depois
                continue
            if teto_a is not None and a[i + 5] not in teto_a:
                continue
            end = base + int(i) * 4
            if end not in vistos:
                vistos.add(end)
                achados.append((end, int(a[i]), int(a[i + 5])))
    diz(f'  memória lida: {lidos / 2**30:.1f} GB em {time.time() - t0:.0f} s')
    return achados


def main():
    os.system('')
    diz('=== Teste do Ultimate · App Carreira ===')
    diz(time.strftime('%d/%m/%Y %H:%M'))
    if not admin():
        print('Pedindo permissão de administrador (o jogo roda como administrador)...')
        ctypes.windll.shell32.ShellExecuteW(None, 'runas', sys.executable, f'"{os.path.abspath(__file__)}"', PASTA, 1)
        return
    diz('Rodando como administrador: ok')
    pid, nome, mem = escolher_jogo()
    diz(f'\nJogo escolhido: {nome} (processo {pid})')
    h = k32.OpenProcess(PROCESS_ALL, False, pid)
    if not h:
        diz('Não consegui abrir o processo do jogo (erro', ctypes.get_last_error(), '). Fim.')
        return
    mods = modulos(h)
    if not mods:
        diz('Não consegui listar o que está carregado no jogo.')
    else:
        exe = mods[0]
        diz(f'\nArquivos carregados no jogo: {len(mods)}')
        suspeitos = [m for m in mods if re.search(r'sider|dinput8|lua|hook|kitserver|d3d11\.dll$|dxgi\.dll$|version\.dll$|winmm\.dll$',
                                                  os.path.basename(m[0]), re.I)]
        fora_windows = [m for m in mods if 'windows' not in m[0].lower()]
        diz('  fora da pasta do Windows (possíveis carregadores de mods):')
        for m in fora_windows[:60]:
            diz('   ', m[0])
        if suspeitos:
            diz('  nomes que lembram carregador de mods:', ', '.join(os.path.basename(m[0]) for m in suspeitos))
        assinaturas(h, exe)
    gravar_relatorio()

    diz('\n--- Orçamento de transferências ---')
    orc_c, teto_c = set(), set()
    caminho = pergunta('Arraste aqui o arquivo do save da carreira (ou só ENTER para digitar os valores): ').strip('"')
    if caminho and os.path.isfile(caminho):
        try:
            o, t = ler_save(caminho)
            diz(f'  lido do save: orçamento {o * 100:,} € e teto de salários {t * 100:,} €'.replace(',', '.'))
            orc_c, teto_c = {o}, {t}
        except Exception as e:
            diz('  não consegui ler esse save (o formato pode ter mudado):', repr(e)[:150])
    if not orc_c:
        v = numero(pergunta('Orçamento de TRANSFERÊNCIAS como aparece no jogo (só os números, ex.: 160187470): '))
        s = numero(pergunta('Orçamento de SALÁRIOS como aparece no jogo (ENTER se não souber): '))
        orc_c, teto_c = candidatos(v), candidatos(s)
    if not orc_c:
        diz('Sem valor para procurar. Fim.')
        gravar_relatorio()
        return
    diz('Procurando na memória (pode levar 1 ou 2 minutos)...')
    achados = procurar_orcamento(h, orc_c, teto_c)
    if not achados and teto_c:
        diz('  nada com o teto de salários; procurando só pelo orçamento...')
        achados = procurar_orcamento(h, orc_c, set())
    exe_base = mods[0][1] if mods else 0
    for end, o, t in achados[:20]:
        diz(f'  achado: 0x{end:x}  orçamento {o * 100:,} €  teto {t * 100:,} €'.replace(',', '.'))
    gravar_relatorio()
    if not achados:
        diz('\nNão achei o orçamento na memória. Mande o arquivo resultado_teste_ultimate.txt para o Claude.')
        gravar_relatorio()
        return
    if len(achados) > 6:
        diz('\nAchei lugares demais para testar a escrita com segurança. Mande o relatório para o Claude.')
        gravar_relatorio()
        return

    diz('\n--- Teste de escrita ---')
    diz('Vou somar € 1.000.000 ao orçamento só na memória (o save não muda).')
    diz('Antes, NÃO salve a carreira durante o teste.')
    if pergunta('Fazer o teste? (S/N) [S]: ', 'S').upper() != 'S':
        gravar_relatorio()
        return
    originais = []
    for end, o, t in achados:
        for e in (end, end + 0x10):
            antes = ler(h, e, 4)
            if antes and escrever(h, e, struct.pack('<I', struct.unpack('<I', antes)[0] + SOMA_TESTE)):
                originais.append((e, antes))
    diz(f'  escrevi em {len(originais)} lugares.')
    diz('Agora olhe o orçamento no jogo (se precisar, saia e entre de novo na tela de Finanças ou Negociações).')
    mudou = pergunta('O orçamento subiu € 1 milhão na tela? (S/N): ').upper()
    diz('  resultado na tela:', 'MUDOU' if mudou == 'S' else 'NÃO MUDOU')
    if pergunta('Voltar ao valor original agora? (S/N) [S]: ', 'S').upper() == 'S':
        ok = sum(escrever(h, e, antes) for e, antes in originais)
        diz(f'  voltei {ok} de {len(originais)} lugares ao valor original.')
    if exe_base:
        diz('  posição em relação ao executável:', ', '.join(f'exe{end - exe_base:+#x}' for end, _, _ in achados))
    gravar_relatorio()
    diz(f'\nPronto. O relatório ficou em: {SAIDA}')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        import traceback
        diz('ERRO:', repr(e))
        diz(traceback.format_exc())
        gravar_relatorio()
    input('\nENTER para fechar...')
