"""Lê e grava as informações da carreira (Master League) dentro do save decriptado."""
import os, re, struct, shutil, time, datetime as dt
import numpy as np
from . import pescrypt

UNIT = 100  # o jogo guarda valores em unidades de €100


def find_finance_block(data: bytes):
    """Procura o bloco de finanças do clube do usuário: orçamento, salário e as receitas da temporada
    (transmissão, patrocínio, sócios). Em carreira nova a segunda cópia do orçamento e o salário ainda estão zerados."""
    a = np.frombuffer(data[:len(data) // 4 * 4], '<i4')
    n = len(a) - 40
    i = np.arange(n)
    base = ((a[i] > 0) & (a[i] < 10 ** 8) & (a[i + 1] == 0) & (a[i + 2] == 0) & (a[i + 3] == 0)
            & (a[i + 4] >= 0) & (a[i + 4] < 10 ** 8) & (a[i + 5] >= 0) & (a[i + 6] == 0)
            & (a[i + 7] >= 0) & (a[i + 7] < 10 ** 7) & (a[i + 8] == 0) & (a[i + 9] == 0) & (a[i + 10] == 0)
            & (a[i + 11] >= 0) & (a[i + 12] >= 0) & (a[i + 13] >= 0) & (a[i + 14] == 0)
            & (((a[i + 11] > 0).astype(int) + (a[i + 12] > 0) + (a[i + 13] > 0)) >= 2) & (a[i + 5] > 0)
            & (a[i + 11] < 10 ** 7)
            & (a[i + 12] < 10 ** 7) & (a[i + 13] < 10 ** 7))
    hits = np.where(base)[0]
    if not len(hits):
        return None
    # prefere o bloco com o orçamento repetido (carreira em andamento); senão o primeiro
    # (depois de uma partida a segunda cópia pode diferir da primeira: receitas e despesas já lançadas)
    rep = [h for h in hits if a[h + 4] == a[h] and a[h + 7] > 0]
    andamento = [h for h in hits if a[h + 4] > 0 and a[h + 7] > 0]
    return int((rep or andamento or hits)[0]) * 4


# posições dentro do bloco de finanças (a partir do orçamento de transferências)
FIN = {
    'orc_transf': 0x00, 'orc_transf_2': 0x10, 'teto_salario': 0x14, 'orc_salario': 0x1c,
    'rec_transmissao': 0x2c, 'rec_patrocinio': 0x30, 'rec_socios': 0x34,
    'rec_bilheteria': 0x4c,
    # relatório de orçamento do último mês (bônus que o jogo soma no fim de cada mês)
    'bonus_bilheteria': 0x26c4, 'bonus_produtos': 0x26c8, 'bonus_favorito': 0x26d8,
}
BONUS = ('bonus_bilheteria', 'bonus_produtos', 'bonus_favorito')


def contratos_clube(data: bytes, pids):
    """Tabela de contratos do clube: {id: {'salario': euros/ano, 'rescisao': euros}}. Registros de 48 bytes
    (nº de registro, id, salário em €100, taxa de rescisão em €100, fim do contrato...), em ordem própria do
    jogo (recém-chegado entra no meio). Acha a tabela por três ids do clube seguidos a cada 48 bytes, em
    qualquer alinhamento, sem depender da ordem da lista recebida."""
    alvo = {p for p in pids if p}
    if len(alvo) < 3:
        return {}
    lista = np.array(sorted(alvo), dtype=np.uint32)
    melhor = {}
    for c in (0, 2, 1, 3):
        a = np.frombuffer(data, '<u4', (len(data) - c) // 4, c)
        m = np.isin(a, lista)
        vistos = set()
        for k in np.nonzero(m[:-24] & m[12:-12] & m[24:])[0].tolist():
            if k in vistos:
                continue
            while k >= 12 and m[k - 12]:
                k -= 12
            out = {}
            # segue pelo formato do registro (fim do contrato em +12), não só pelos ids do elenco: a tabela
            # tem no meio jogadores já contratados que ainda não chegaram, emprestados etc.
            while k + 3 < len(a) and (m[k] or (0 < a[k] < 2_000_000 and _data_cod(int(a[k + 3])))):
                vistos.add(k)
                if m[k]:
                    out.setdefault(int(a[k]), {'salario': int(a[k + 1]) * UNIT, 'rescisao': int(a[k + 2]) * UNIT,
                                               'fim': _data_cod(int(a[k + 3])), 'nreg': int(a[k - 1]) & 0xFFFF})
                k += 12
            if len(out) > len(melhor):     # a tabela de contratos é a sequência mais longa
                melhor = out
    return melhor


ENERGIA_PASSO = 12   # registro: id do jogador (u32), energia (u8, 255 = 100%), marca (u8), 0 (u16), número (u32)


def _energia_base(data: bytes, pids):
    """Início da tabela de energia (cansaço) dos jogadores do clube."""
    import numpy as np
    s = set(pids)
    if len(s) < 3:
        return None
    a = np.frombuffer(data[:len(data) // 4 * 4], '<u4') & 0x3fffffff
    m = np.isin(a, list(s))
    for i in np.nonzero(m[:-6] & m[3:-3] & m[6:])[0]:
        o = int(i) * 4
        if all(struct.unpack_from('<H', data, o + k * 12 + 6)[0] == 0 for k in range(3)):
            while o >= 12 and struct.unpack_from('<I', data, o - 12)[0] & 0x3fffffff in s:
                o -= 12
            return o
    return None


def energia(data: bytes, pids):
    """{id: (offset do byte, valor 0..255)} da energia dos jogadores do clube. 255 = barra ciano (100%)."""
    o = _energia_base(data, pids)
    out = {}
    s = set(pids)
    while o is not None and o + 12 <= len(data):
        pid = struct.unpack_from('<I', data, o)[0] & 0x3fffffff
        if pid not in s:
            break
        out[pid] = (o + 4, data[o + 4])
        o += 12
    return out


def salarios(data: bytes, pids):
    """Salário anual de cada jogador do elenco (euros)."""
    return {p: c['salario'] for p, c in contratos_clube(data, pids).items()}


def find_results(data: bytes, team_id: int):
    """Registros de partidas do clube: blocos de 40 bytes com torneio, mandante, visitante e gols."""
    out = []
    code_lo, code_hi = team_id << 14, (team_id + 1) << 14
    a = np.frombuffer(data[:len(data) // 4 * 4], '<u4')
    cand = np.where((a >= code_lo) & (a < code_hi))[0]
    seen = set()
    for w in cand:
        for side in (1, 2):  # o código do clube pode estar como mandante (+4) ou visitante (+8)
            start = (w - side) * 4
            if start < 0 or start in seen:
                continue
            tour, home, away = struct.unpack_from('<3I', data, start)
            if not (0 < tour < 70000):
                continue
            hid, aid = home >> 14, away >> 14
            if not (0 < hid < 20000 and 0 < aid < 20000) or hid == aid:
                continue
            if team_id not in (hid, aid):
                continue
            hg = struct.unpack_from('<I', data, start + 0x10)[0]
            ag = struct.unpack_from('<I', data, start + 0x1c)[0]
            if hg > 20 or ag > 20:
                continue
            # registros vizinhos também precisam parecer registros (40 bytes) – evita falsos positivos
            seen.add(start)
            out.append({'offset': start, 'torneio': tour, 'mandante': hid, 'visitante': aid,
                        'gols_mandante': hg, 'gols_visitante': ag})
    # mantém só as sequências de registros contíguos (passo de 40 bytes)
    offs = sorted(r['offset'] for r in out)
    good = set()
    for o in offs:
        if o + 40 in offs or o - 40 in offs:
            good.add(o)
    res = [r for r in sorted(out, key=lambda r: r['offset']) if r['offset'] in good]
    return res


DATE_RE = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{4})')


def team_index(data: bytes, team_id: int):
    """Número do clube na tabela de times da carreira (vem junto do id nos códigos id<<14 | número)."""
    a = np.frombuffer(data[:len(data) // 4 * 4], '<u4')
    sel = a[(a >> 14) == team_id] & 0x3fff
    sel = sel[sel > 0]
    if not len(sel):
        return None
    v, c = np.unique(sel, return_counts=True)
    return int(v[np.argmax(c)])


ELENCO_PASSO = 0x690


def _elenco_base(data: bytes):
    """Início da tabela de elencos: registros (id do jogador, número sequencial) de 8 bytes."""
    for o in range(0, min(len(data), 0x20000) - 64, 8):
        if (struct.unpack_from('<H', data, o + 4)[0] == 0 and struct.unpack_from('<H', data, o + 12)[0] == 1
                and struct.unpack_from('<H', data, o + 20)[0] == 2 and struct.unpack_from('<H', data, o + 28)[0] == 3
                and struct.unpack_from('<I', data, o + 8)[0] > 0):
            return o
    return None


def elenco(data: bytes, team_index: int):
    """Ids dos jogadores do clube (até 40 vagas por clube)."""
    base = _elenco_base(data)
    if base is None or team_index is None:
        return []
    o = base + team_index * ELENCO_PASSO
    out = []
    for j in range(1, 41):
        pid = struct.unpack_from('<I', data, o + 8 * j)[0] & 0x3fffffff
        # o número sequencial (idx) fica 0xFFFF em jogador recém-contratado: vale o id, não o número
        if pid:
            out.append(pid)
    return out


_NOMES = {}
FICHAS = {}          # id -> bytes de dados do jogador no EDIT (atributos, habilidades...)
# posição registrada do jogador (ordem do PES: GK, CB, LB, RB, DMF, CMF, LMF, RMF, AMF, LWF, RWF, SS, CF)
POSICOES = ['GL', 'ZAG', 'LE', 'LD', 'VOL', 'MEI', 'ME', 'MD', 'MEI', 'PE', 'PD', 'ATA', 'ATA']
ORDEM_POS = {p: i for i, p in enumerate(['GL', 'ZAG', 'LD', 'LE', 'VOL', 'MEI', 'MD', 'ME', 'PD', 'PE', 'ATA'])}


def nomes_jogadores(edit_path):
    """Nomes dos jogadores do arquivo EDIT do save (registros de 312 bytes: id no início, nome em +0x36)."""
    try:
        m = os.path.getmtime(edit_path)
    except OSError:
        return {}
    if _NOMES.get('chave') == (edit_path, m):
        return _NOMES['nomes']
    d = bytes(pescrypt.decrypt(open(edit_path, 'rb').read()).data)
    R = 312
    melhor = (0, 0)
    for ini in range(R):          # acha o alinhamento dos registros
        ok = 0
        for k in range(200, 260):
            o = ini + k * R
            nm = d[o + 0x36:o + 0x36 + 0x3e].split(b'\0')[0]
            if 2 <= len(nm) <= 60 and nm[:1].isalpha() and 0 < struct.unpack_from('<I', d, o)[0] < 2_000_000:
                ok += 1
        if ok > melhor[0]:
            melhor = (ok, ini)
    nomes = {}
    o = melhor[1]
    while o + R <= len(d):
        pid = struct.unpack_from('<I', d, o)[0]
        nm = d[o + 0x36:o + 0x36 + 0x3e].split(b'\0')[0]
        # nome pode começar com letra acentuada (Ángel, Óscar, Édson): confere o 1º caractere já decodificado
        if pid and nm and pid not in nomes and nm.decode('utf-8', 'ignore')[:1].isalpha():
            try:
                pos = (int.from_bytes(d[o + 0x21:o + 0x23], 'little') >> 5) & 15
                nomes[pid] = {'nome': nm.decode('utf-8').strip(), 'altura': d[o + 0x0a],
                              'pos': POSICOES[pos] if pos < len(POSICOES) else ''}
                FICHAS[pid] = d[o:o + 0x36]
            except UnicodeDecodeError:
                pass
        o += R
    _NOMES.update(chave=(edit_path, m), nomes=nomes)
    return nomes


def clube_do_texto(club_line):
    return club_line.split('/')[0].strip()


class Career:
    def __init__(self, path, team_id=None, resolver=None):
        self.path = path
        self.team_id = team_id
        self.mtime = os.path.getmtime(path)
        raw = open(path, 'rb').read()
        self.raw_size = len(raw)
        self.sf = pescrypt.decrypt(raw)
        d = bytes(self.sf.data)
        desc = '\n'.join(self.sf.subtitle)
        m = DATE_RE.search(desc)
        self.date = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
        self.slot_name = self.sf.subtitle[0] if self.sf.subtitle else ''
        lines = desc.split('\n')
        self.club_line = lines[1] if len(lines) > 1 else ''
        self.clube = clube_do_texto(self.club_line)
        if resolver:
            team_id = resolver(self.clube, d) or team_id
        self.team_id = team_id
        self.fin_off = find_finance_block(d)
        self.results = find_results(d, team_id)
        self.tabela = None
        try:      # classificação do campeonato de pontos corridos do clube (a maior tabela em que ele está)
            tabs = [t for t in classificacoes(d) if any(l['id'] == team_id for l in t)]
            if tabs:
                tab = max(tabs, key=lambda t: (len(t), max(l['j'] for l in t)))
                nm = nomes_clubes(d)
                self.tabela = [{**l, 'nome': nm.get(l['id'], f"Time {l['id']}")} for l in tab]
        except Exception:
            self.tabela = None

    def money(self):
        if self.fin_off is None:
            return {}
        out = {k: struct.unpack_from('<i', self.sf.data, self.fin_off + o)[0] * UNIT for k, o in FIN.items()}
        for k in BONUS:                # fora do bloco principal: só vale se parecer um bônus de verdade
            if not (0 <= out.get(k, -1) <= 10 ** 9):
                out[k] = None
        try:
            d = bytes(self.sf.data)
            ti = team_index(d, self.team_id)
            sal = salarios(d, elenco(d, ti)) if ti is not None else {}
            out['salario_anual'] = sum(sal.values()) if sal else None
        except Exception:
            out['salario_anual'] = None
        return out

    def definir_orcamento(self, euros: int):
        """Define o dinheiro de transferências do clube (as duas cópias, se a segunda já estiver em uso)."""
        u = int(round(euros / UNIT))
        o1, o2 = (self.fin_off + FIN[k] for k in ('orc_transf', 'orc_transf_2'))
        antes = struct.unpack_from('<i', self.sf.data, o1)[0]
        struct.pack_into('<i', self.sf.data, o1, u)
        if struct.unpack_from('<i', self.sf.data, o2)[0] == antes:
            struct.pack_into('<i', self.sf.data, o2, u)
        return antes * UNIT

    def redistribuir(self, euros: int):
        """Passa dinheiro do orçamento de transferências para o de salários (euros > 0) ou o contrário
        (euros < 0). No salário mexe no teto e no saldo que o jogo mostra."""
        u = int(round(euros / UNIT))
        d = self.sf.data
        g = lambda k: struct.unpack_from('<i', d, self.fin_off + FIN[k])[0]
        t1, t2, teto, sal = g('orc_transf'), g('orc_transf_2'), g('teto_salario'), g('orc_salario')
        if u > 0 and u > t1:
            raise ValueError('Não há tanto dinheiro de transferências.')
        if u < 0 and -u > max(sal, 0):
            raise ValueError('Não há tanto saldo de salários para devolver.')
        put = lambda k, v: struct.pack_into('<i', d, self.fin_off + FIN[k], v)
        put('orc_transf', t1 - u)
        if t2 == t1:
            put('orc_transf_2', t2 - u)
        put('teto_salario', max(0, teto + u))
        put('orc_salario', max(0, sal + u))
        return {k: g(k) * UNIT for k in ('orc_transf', 'teto_salario', 'orc_salario')}

    def debitar(self, euros: int):
        """Tira 'euros' do orçamento de transferências (obras de estrutura). Valor negativo devolve."""
        u = int(round(euros / UNIT))
        o1, o2 = (self.fin_off + FIN[k] for k in ('orc_transf', 'orc_transf_2'))
        t1, t2 = struct.unpack_from('<i', self.sf.data, o1)[0], struct.unpack_from('<i', self.sf.data, o2)[0]
        struct.pack_into('<i', self.sf.data, o1, t1 - u)
        if t2 == t1:
            struct.pack_into('<i', self.sf.data, o2, t2 - u)

    def definir_energia(self, valores, so_sobe=True):
        """valores: {id: 0..255}. Grava a energia dos jogadores. so_sobe: nunca deixa ninguém mais cansado
        (programa de recuperação); False grava o valor exato (volta de lesão sem ritmo)."""
        d = bytes(self.sf.data)
        ti = team_index(d, self.team_id)
        tab = energia(d, elenco(d, ti)) if ti is not None else {}
        antes = {}
        for pid, v in valores.items():
            if pid in tab:
                off, atual = tab[pid]
                novo = int(max(0, min(255, v)))
                if so_sobe:
                    novo = max(atual, novo)
                if novo != atual:
                    antes[pid] = atual
                    self.sf.data[off] = novo
        return antes

    def definir_energia_bruta(self, valores):
        """Volta valores antigos de energia (desfaz uma gravação que falhou)."""
        d = bytes(self.sf.data)
        tab = energia(d, elenco(d, team_index(d, self.team_id)))
        for pid, v in valores.items():
            if pid in tab:
                self.sf.data[tab[pid][0]] = int(v)

    def zerar_patrocinio(self):
        """Zera só a receita de patrocínio que veio com a carreira. O orçamento de transferências não é mexido."""
        o = self.fin_off + FIN['rec_patrocinio']
        v = struct.unpack_from('<i', self.sf.data, o)[0]
        if v > 0:
            struct.pack_into('<i', self.sf.data, o, 0)
            return v * UNIT
        return 0

    def desfazer_zerar(self, valor, orc_antes=None):
        struct.pack_into('<i', self.sf.data, self.fin_off + FIN['rec_patrocinio'], valor // UNIT)

    def credit_sponsor(self, euros: int):
        """Soma 'euros' na receita de patrocínio e no orçamento de transferências."""
        u = int(round(euros / UNIT))
        o1, o2 = (self.fin_off + FIN[k] for k in ('orc_transf', 'orc_transf_2'))
        chaves = ['orc_transf', 'rec_patrocinio']
        # a segunda cópia do orçamento só acompanha quando já é igual à primeira (em carreira nova ela é 0)
        if struct.unpack_from('<i', self.sf.data, o1)[0] == struct.unpack_from('<i', self.sf.data, o2)[0]:
            chaves.append('orc_transf_2')
        for key in chaves:
            o = self.fin_off + FIN[key]
            v = struct.unpack_from('<i', self.sf.data, o)[0]
            struct.pack_into('<i', self.sf.data, o, v + u)

    def write(self, backup_dir, log=print, motivo=''):
        """Grava com segurança: backup, confere que o arquivo não mudou, grava, relê e confere.
        TRAVA (definida pelo app) pode recusar a gravação, por exemplo com uma partida em andamento."""
        if TRAVA:
            barrado = TRAVA(self.path)
            if barrado:
                raise RuntimeError(barrado)
        if os.path.getmtime(self.path) != self.mtime:
            raise RuntimeError('O jogo gravou o save de novo enquanto o app trabalhava. Vou tentar de novo.')
        os.makedirs(backup_dir, exist_ok=True)
        # um backup por versão do save (não repete a cada tentativa)
        bk = os.path.join(backup_dir, f'ML_{int(self.mtime)}.bak')
        if not os.path.exists(bk):
            shutil.copy2(self.path, bk)
        anotar_backup(bk, self, motivo)
        limpar_backups(backup_dir)
        new = pescrypt.encrypt(self.sf)
        chk = pescrypt.decrypt(new)
        if bytes(chk.data) != bytes(self.sf.data):
            raise RuntimeError('Falha na conferência do save. Nada foi alterado.')
        pasta, nome = os.path.split(self.path)
        erros = []
        gravou = False
        # jeito 1: arquivo temporário que o OneDrive ignora (~*.tmp) e troca de uma vez
        tmp = os.path.join(pasta, '~' + nome + '.tmp')
        for _ in range(3):
            try:
                with open(tmp, 'wb') as f:
                    f.write(new)
                os.replace(tmp, self.path)
                gravou = True
                break
            except OSError as e:
                erros.append(f'troca: {e}')
                time.sleep(0.7)
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        # jeito 2: escreve por cima do próprio arquivo
        if not gravou:
            for _ in range(3):
                try:
                    with open(self.path, 'r+b') as f:
                        f.seek(0); f.write(new); f.truncate()
                    gravou = True
                    break
                except OSError as e:
                    erros.append(f'por cima: {e}')
                    time.sleep(0.7)
        if not gravou:
            log('falha ao gravar o save:', ' | '.join(erros))
            raise RuntimeError('O Windows não deixou gravar o save agora (' + erros[-1] + '). Vou tentar de novo em instantes.')
        # relê do disco e confere; se algo deu errado, volta o backup
        try:
            ok = bytes(pescrypt.decrypt(open(self.path, 'rb').read()).data) == bytes(self.sf.data)
        except Exception:
            ok = False
        if not ok:
            shutil.copyfile(bk, self.path)
            raise RuntimeError('A gravação do save não conferiu; o backup foi restaurado. Nada mudou.')
        self.mtime = os.path.getmtime(self.path)
        if AO_GRAVAR:
            try:
                AO_GRAVAR(self.path, motivo)
            except Exception:
                pass
        baks = sorted((f for f in os.listdir(backup_dir) if f.startswith('ML_') and f.endswith('.bak')),
                      key=lambda f: os.path.getmtime(os.path.join(backup_dir, f)))
        for f in baks[:-30]:
            try:
                os.remove(os.path.join(backup_dir, f))
            except OSError:
                pass
        return bk


# ---------------- tabelas de classificação ----------------
def nomes_clubes(data: bytes):
    """Nome de cada clube da carreira: registros (código do clube + nome em UTF-8)."""
    out = {}
    for m in re.finditer(rb'([\x00-\xff]{4})([A-Z0-9\xc3][A-Z0-9\xc3\x80-\xbf \-\.\'/&]{2,47})\x00', data[:0x400000]):
        code = struct.unpack('<I', m.group(1))[0]
        tid, idx = code >> 14, code & 0x3fff
        if 0 < tid < 200000 and idx < 0x3fff and tid not in out:
            try:
                out[tid] = m.group(2).decode('utf-8')
            except UnicodeDecodeError:
                pass
    return out


# ---------------------------------------------------------------- negócios de transferência
# Clube no save: (id do clube << 14) | código, às vezes com marcas nos 2 bits de cima; 0xFFFFFFFF = sem clube.
def _clube_cod(x):
    return None if x == 0xFFFFFFFF else (x & 0x3FFFFFFF) >> 14


def _data_cod(x):
    """Data no save: ano u16, mês u8, dia u8 ('ea 07 08 1f' = 2026-08-31). None se não for data."""
    y, m, d = x & 0xFFFF, (x >> 16) & 0xFF, x >> 24
    return f'{y}-{m:02d}-{d:02d}' if 2000 <= y <= 2060 and 1 <= m <= 12 and 1 <= d <= 31 else None


ETAPA_NEGOCIO = {2: 'negociando', 4: 'acertado', 5: 'concluido'}


def negociacoes(data: bytes, team_id=None):
    """Negócios do clube do usuário (tabela de registros de 60 bytes, conferida em 22/11 com Maxi Gómez,
    Ángel Correa, Lucas Ramon e a venda do Figueiredo):
      +2 vaga (u16, 0xFFFF = vazia) | +6 clube de destino | +10 etapa (2 negociando, 4 acertado e esperando
      a janela, 5 concluído) | +14 data em que o jogador muda de clube | +20 8 bytes 0xFF | +30 clube de origem |
      +34 nº de registro | +38 id do jogador | +42 valor em €100 | +46 valor (cópia) | +50 ff ff 00 00 ff ff.
    O jogo desconta o dinheiro no dia em que o negócio é fechado (etapa 4) e o jogador só chega na janela;
    depois da janela o registro costuma sumir, por isso o app guarda o valor enquanto ele aparece."""
    out = []
    for m in re.finditer(rb'\xff{8}[\x00-\xff]{22}\xff\xff\x00\x00\xff\xff', data):
        r = m.start() - 20
        if r < 0 or struct.unpack_from('<H', data, r + 2)[0] == 0xFFFF:
            continue
        para = _clube_cod(struct.unpack_from('<I', data, r + 6)[0])
        de, nreg, pid, valor = struct.unpack_from('<4I', data, r + 30)
        de = _clube_cod(de)
        etapa = data[r + 10]
        if not (0 < pid < 2_000_000) or valor > 50_000_000 or etapa not in ETAPA_NEGOCIO:
            continue
        if team_id is not None and team_id not in (para, de):
            continue
        out.append({'id': pid, 'para': para, 'de': de, 'valor': valor * UNIT, 'etapa': ETAPA_NEGOCIO[etapa],
                    'data': _data_cod(struct.unpack_from('<I', data, r + 14)[0])})
    return out


# ---------------------------------------------------------------- 4.29: negócio escrito pelo app (EXPERIMENTAL)
def _negocio_tabela(data):
    """Registros da tabela de negócios do clube (60 B): (início de cada registro, registros válidos).
    Achada a partir de um negócio de verdade; vai para trás e para frente enquanto o formato bate."""
    validos = []
    for m in re.finditer(rb'\xff{8}[\x00-\xff]{22}\xff\xff\x00\x00\xff\xff', data):
        r = m.start() - 20
        if r < 0 or struct.unpack_from('<H', data, r + 2)[0] == 0xFFFF:
            continue
        pid, valor = struct.unpack_from('<I', data, r + 38)[0], struct.unpack_from('<I', data, r + 42)[0]
        if 0 < pid < 2_000_000 and valor <= 50_000_000 and data[r + 10] in ETAPA_NEGOCIO:
            validos.append(r)
    if not validos:
        return [], []
    forma = lambda r: 0 <= r and r + 60 <= len(data) and data[r + 50:r + 56] == b'\xff\xff\x00\x00\xff\xff' \
        and data[r + 20:r + 28] == b'\xff' * 8
    r0 = validos[0]
    ini = r0
    while forma(ini - 60):
        ini -= 60
    fim = r0
    while forma(fim + 60):
        fim += 60
    tab = list(range(ini, fim + 60, 60))
    return tab, [r for r in validos if ini <= r <= fim]


def clubes_crus(data):
    """{id do clube: valor cru do save ((id << 14) | código)} pelas fichas do bloco comprimido (+0x5C de cada
    jogador; fichas de 0x9C B em sequência). Cada clube tem um código fixo."""
    import collections
    _, peds = _bloco_pedacos(data)
    blob = b''.join(p['raw'] for p in peds)
    ini = None
    for k in range(0, min(len(blob) - 0x80, 0x9C * 400)):
        # acha um id de ficha válido (mesmo teste de _registro_jogador) para alinhar o passo de 0x9C
        if blob[k + 0x68:k + 0x6C] == b'\xff\xff\x00\x00' and 2000 <= struct.unpack_from('<H', blob, k + 0x60)[0] < 2100 \
                and blob[k + 0x9C + 0x68:k + 0x9C + 0x6C] == b'\xff\xff\x00\x00':
            ini = k
            break
    if ini is None:
        return {}
    c = collections.defaultdict(collections.Counter)
    for o in range(ini % 0x9C, len(blob) - 0x9C, 0x9C):
        raw = struct.unpack_from('<I', blob, o + 0x5C)[0]
        if raw != 0xFFFFFFFF:
            c[(raw & 0x3FFFFFFF) >> 14][raw & 0x3FFFFFFF] += 1
    return {t: v.most_common(1)[0][0] for t, v in c.items()}


def nreg_e_clube(data, pids):
    """{id: (nº de registro, clube cru u32)} pela ficha do bloco comprimido (todos os jogadores da carreira)."""
    _, peds = _bloco_pedacos(data)
    blob = b''.join(p['raw'] for p in peds)
    out = {}
    for pid in pids:
        i = _registro_jogador(blob, pid)
        if i is None:
            continue
        a = i - LESAO_DIAS
        out[pid] = (struct.unpack_from('<I', blob, a - 4)[0] & 0xFFFF, struct.unpack_from('<I', blob, a + 0x5C)[0])
    return out


def preparar_negocio_ids(data: bytearray, pid, de_tid, para_tid, valor_euros, quando, venda):
    """Igual a preparar_negocio, achando sozinho o nº de registro e os códigos dos clubes."""
    nc = nreg_e_clube(bytes(data), [pid])
    if pid not in nc:
        raise ValueError('não achei a ficha do jogador no save')
    nreg, _ = nc[pid]
    crus = clubes_crus(bytes(data))
    cru = lambda t: 0xFFFFFFFF if t is None else crus.get(int(t))
    de_c, para_c = cru(de_tid), cru(para_tid)
    if de_c is None or para_c is None:
        raise ValueError('não achei o código de um dos clubes no save (o clube ainda não negociou nesta carreira)')
    return preparar_negocio(data, pid, nreg, de_c, para_c, valor_euros, quando, venda)


def preparar_negocio(data: bytearray, pid, nreg, de_cru, para_cru, valor_euros, quando, venda):
    """Escreve um negócio 'acertado, esperando a janela' (etapa 4) numa vaga livre da tabela, copiando os campos
    desconhecidos de um negócio de verdade do mesmo tipo (compra ou venda). O jogo faz a troca de clube na data.
    de_cru/para_cru: clube como está no save ((id << 14) | código; 0xFFFFFFFF = sem clube).
    Devolve [(posição, bytes antigos)] para desfazer. EXPERIMENTAL: só no espaço de teste até confirmar."""
    tab, validos = _negocio_tabela(bytes(data))
    if not validos:
        raise ValueError('ainda não há nenhum negócio feito pelo jogo neste save para servir de modelo '
                         '(faça uma compra ou venda pelo jogo uma vez)')
    meu = lambda r: struct.unpack_from('<I', data, r + (30 if venda else 6))[0]
    modelo = next((r for r in validos if (data[r + 18] == 1) == bool(venda)), validos[0])
    for r in validos:
        if struct.unpack_from('<I', data, r + 38)[0] == pid and data[r + 10] in (2, 4):
            raise ValueError('esse jogador já tem um negócio em andamento no jogo')
    livre = next((r for r in tab if struct.unpack_from('<H', data, r + 2)[0] == 0xFFFF), None)
    if livre is None:
        raise ValueError('a tabela de negócios do jogo está cheia')
    vagas = [struct.unpack_from('<H', data, r + 2)[0] for r in validos]
    rec = bytearray(data[modelo:modelo + 60])
    struct.pack_into('<H', rec, 2, (max(vagas) + 1) & 0x7FFF)
    struct.pack_into('<I', rec, 6, para_cru)
    rec[10] = 4
    struct.pack_into('<HBB', rec, 14, quando.year, quando.month, quando.day)
    rec[18] = 1 if venda else 0
    struct.pack_into('<IIII', rec, 30, de_cru, nreg, pid, int(round(valor_euros / UNIT)))
    struct.pack_into('<I', rec, 46, int(round(valor_euros / UNIT)))
    antigo = bytes(data[livre:livre + 60])
    data[livre:livre + 60] = rec
    return [(livre, antigo)]


_HIST_OFS = []


def _hist_offsets(data):
    historico_transferencias(data)
    return list(_HIST_OFS)


def historico_transferencias(data: bytes):
    """Histórico geral de transferências da carreira (todos os clubes, as ~100 mais recentes), registros de
    36 bytes: nº de registro | id do jogador | clube de destino | clube de origem (0xFFFFFFFF = sem clube) |
    tipo | valor em €100 | data | marca (0/1) | 4 bytes. Achado pela sequência de datas a cada 36 bytes."""
    import numpy as np
    melhor = []
    for c in (0, 2):
        n = (len(data) - c) // 4
        a = np.frombuffer(data, '<u4', n, c)
        y, mes, dia = a & 0xFFFF, (a >> 16) & 0xFF, a >> 24
        dt_ok = (y >= 2000) & (y <= 2060) & (mes >= 1) & (mes <= 12) & (dia >= 1) & (dia <= 31)
        k = np.arange(n - 9)
        v = dt_ok[k + 6] & (a[k + 4] < 16) & (a[k + 7] <= 1) & (a[k + 1] > 0)
        boas = np.nonzero(v[:-27] & v[9:-18] & v[18:-9] & v[27:])[0]
        if not len(boas):
            continue
        # a maior sequência de registros seguidos
        vs = set(boas.tolist())
        for ini in boas:
            ini = int(ini)
            if ini - 9 in vs:
                continue
            fim = ini
            while fim < len(v) and v[fim]:
                fim += 9
            if (fim - ini) // 9 > len(melhor):
                melhor = [(c, i) for i in range(ini, fim, 9)]
    out = []
    _HIST_OFS[:] = [c + i * 4 for c, i in melhor]
    for c, i in melhor:
        o = c + i * 4
        _n, pid, para, de, _t, valor, dt_, _m = struct.unpack_from('<8I', data, o)
        out.append({'id': pid & 0x3FFFFFFF, 'para': _clube_cod(para), 'de': _clube_cod(de),
                    'valor': valor * UNIT, 'data': _data_cod(dt_)})
    return out


# ---------------------------------------------------------------- afastados e mensagens do jogo (02/12/2026)
_AF_VAZIA = b'\xff\xff\x00\x00\x00\x00\x00\x00\xff\xff\x00\x00\xff\xff\x00\x00\x00\x00\x00\x00'
_AF_FIM = b'\xff\xff\xff\xff\x02\x00\x00\x00' * 4
MOTIVO_AFASTADO = {1: 'lesao', 4: 'suspensao'}


def _afastados_ini(data):
    """Início da lista de afastados (10 vagas de 20 B) ou None."""
    for m in re.finditer(re.escape(_AF_VAZIA), data):
        for k in range(10):
            ini = m.start() - 20 * k
            # a lista termina exatamente onde começa a sequência ff ff ff ff 02 00 00 00 (que é longa)
            if ini < 0 or data[ini + 200:ini + 232] != _AF_FIM or data[ini + 192:ini + 200] == _AF_FIM[:8]:
                continue
            return ini
    return None


def afastados(data: bytes):
    """Lista de afastados do clube do usuário (10 vagas de 20 B, logo antes de 4 × 'ff ff ff ff 02 00 00 00'):
    nº | id | data em que aconteceu | competição (17 Série A, 79 Série B...) | motivo (1 lesão, 4 expulsão).
    Conferido com Ramón Sosa (lesão em 17/01/2027) e com 4 expulsões nas súmulas de outras carreiras."""
    ini = _afastados_ini(data)
    out = []
    if ini is None:
        return out
    for j in range(10):
        v = data[ini + 20 * j:ini + 20 * j + 20]
        if v == _AF_VAZIA:
            continue
        _n, pid, dt_, comp, mot = struct.unpack('<5I', v)
        if 0 < pid < 2_000_000 and _data_cod(dt_):
            out.append({'id': pid, 'data': _data_cod(dt_), 'competicao': comp & 0x3FF,
                        'motivo': MOTIVO_AFASTADO.get(mot, f'codigo {mot}')})
    return out


TIPO_MENSAGEM = {0x11: 'lesao', 0x14: 'recuperado', 0x1B: 'proposta', 0x5A: 'funcao', 0x21: 'saida', 0x23: 'chegada', 0x24: 'chegada'}


def _caixa_registros(data: bytes):
    """Posições dos registros ocupados da caixa de mensagens (a sequência mais longa de registros de 80 B)."""
    melhor = []
    for c in (0, 2):
        a = np.frombuffer(data, '<u4', (len(data) - c) // 4, c)
        y, mes, dia = a & 0xFFFF, (a >> 16) & 0xFF, a >> 24
        dt_ok = (y >= 2000) & (y <= 2060) & (mes >= 1) & (mes <= 12) & (dia >= 1) & (dia <= 31)
        k = np.arange(len(a) - 20)
        # +0x20 é ff ff ff ff nas mensagens de jogador e o código do técnico (f5 ff ff ff) nas do clube/técnico
        v = dt_ok[k + 1] & (a[k + 8] >= 0xFFFFFFF0) & (a[k] < 0x1000) & (a[k + 10] < 2_000_000)
        boas = set(np.nonzero(v)[0].tolist())
        for ini in sorted(boas):
            if ini - 20 in boas:
                continue
            fim = ini
            while fim in boas:
                fim += 20
            if (fim - ini) // 20 > len(melhor):
                melhor = [c + i * 4 for i in range(ini, fim, 20)]
    return melhor


CAIXA_VAGAS = 128
CAIXA_CONTADOR = 0x5700      # u8 depois do início da caixa: próxima vaga que o jogo vai usar (volta a 0 depois da 127)


def _caixa(data: bytes):
    """(início da caixa, posição do contador, valor do contador, vagas ocupadas na ordem do jogo, da mais antiga para
    a mais nova). A caixa é circular: o jogo escreve na vaga do contador, soma 1 e, cheia, passa por cima da mais
    antiga. Mensagens fora da conta do contador o jogo ignora e apaga (teste de 03/12/2026)."""
    regs = _caixa_registros(data)
    if not regs:
        return None
    base = regs[0]
    pos = base + CAIXA_CONTADOR
    if pos + 4 > len(data) or data[pos - 4:pos] != b'\xff' * 4 or data[pos] >= CAIXA_VAGAS:
        return base, None, None, regs
    cont = data[pos]
    if len(regs) < CAIXA_VAGAS:
        validas = [o for o in regs if (o - base) // 80 < cont]
    else:
        validas = regs[cont:] + regs[:cont]
    return base, pos, cont, validas


def mensagens_jogo(data: bytes):
    """Caixa de mensagens do Master League (registros de 80 B, 128 vagas, circular; contador em CAIXA_CONTADOR):
    +0 tipo | +4 data | +0x10 1 = não lida | +0x18 clube (proposta) | +0x20 ff ff ff ff | +0x24 nº | +0x28 id do jogador |
    +0x44 código (lesão: diagnóstico) | +0x48 data de volta (lesão). Tipos conferidos com as telas do jogo:
    0x11 lesão (médico), 0x14 recuperado, 0x1B proposta de outro clube, 0x5A troca de função (assistente)."""
    cx = _caixa(data)
    if not cx:
        return []
    out = []
    for o in cx[3]:
        w = struct.unpack_from('<20I', data, o)
        if not w[10]:
            continue
        out.append({'tipo': TIPO_MENSAGEM.get(w[0], f'{w[0]:x}'), 'data': _data_cod(w[1]), 'clube': _clube_cod(w[6]),
                    'id': w[10], 'codigo': w[17] & 0xFFFF, 'ate': _data_cod(w[18])})
    return out


def lesoes_jogo(data: bytes, hoje=None, pids=None, team_id=None):
    """Lesionados e suspensos do clube no jogo AGORA. A lista de afastados é histórico da temporada (o jogo não
    tira o jogador quando ele volta); quem diz se a lesão continua é a mensagem do médico (data de volta) e a
    mensagem de recuperado (0x14). hoje = 'AAAA-MM-DD' para calcular os dias que faltam."""
    import datetime as _dt
    msgs = mensagens_jogo(data)
    out = []
    for a in afastados(data):
        x = dict(a)
        if a['motivo'] == 'lesao':
            m = [m for m in msgs if m['tipo'] == 'lesao' and m['id'] == a['id'] and (m['data'] or '') >= a['data']]
            if not m:
                continue                      # sem a mensagem do médico o jogo não conta a lesão
            m = max(m, key=lambda z: z['data'] or '')
            x['volta'] = m['ate']
            x['diagnostico'] = m['codigo']
            if any(r['tipo'] == 'recuperado' and r['id'] == a['id'] and (r['data'] or '') >= (m['data'] or '')
                   for r in msgs):
                continue
            if hoje and x['volta'] and x['volta'] <= hoje:
                continue
        elif hoje and a['data'] and (_dt.date.fromisoformat(hoje) - _dt.date.fromisoformat(a['data'])).days > 14:
            continue                          # suspensão antiga (histórico)
        if x.get('volta') and hoje:
            x['dias'] = max(0, (_dt.date.fromisoformat(x['volta']) - _dt.date.fromisoformat(hoje)).days)
        out.append(x)
    # quem decide é o contador de dias da ficha do jogador (bloco comprimido): sem ele o jogo escala normalmente
    les = [x['id'] for x in out if x['motivo'] == 'lesao']
    if les:
        dias = dias_lesao_jogo(data, les)
        out = [x for x in out if x['motivo'] != 'lesao' or x['id'] not in dias or dias[x['id']] > 0]
        for x in out:
            if x['id'] in dias:
                x['dias'] = dias[x['id']]
    # lesão posta com o jogo aberto (só o contador de dias, sem lista nem mensagem): o jogo também respeita
    if pids:
        ja = {x['id'] for x in out}
        for pid, n in dias_lesao_jogo(data, [p for p in pids if p not in ja], team_id).items():
            if n > 0:
                x = {'id': pid, 'motivo': 'lesao', 'dias': n, 'data': None, 'diagnostico': None}
                if hoje:
                    x['volta'] = (_dt.date.fromisoformat(hoje) + _dt.timedelta(days=n)).isoformat()
                out.append(x)
    return out


def _cod_data(iso):
    y, m, d = (int(x) for x in iso.split('-'))
    return y | (m << 16) | (d << 24)


# mensagem do médico como o jogo grava (lesão do Sosa, 21/01/2027): tipo, data, não lida, nº, id, código, volta
_MSG_LESAO = bytes.fromhex(
    '11000000' '00000000' '00000000' 'ff000000' '01000000' '00000000' 'ffffffff' 'ffff0000' 'ffffffff' '00000000'
    '00000000' 'ffff0000' '00000000' 'ffff0000' '00000000' 'ffffffff' 'ffffff7f' '0200ffff' '00000000' 'ffffff00')


def preparar_lesao(data: bytearray, pid, nreg, dia, volta, competicao=17, codigo=2):
    """Escreve no save (em memória) uma lesão do jogo, como o PES faz: vaga na lista de afastados (motivo 1) e a
    mensagem do médico (tipo 0x11) com a data de volta, na vaga do contador da caixa (e soma 1 no contador).
    codigo 2 = entorse de tornozelo (único conferido).
    Devolve a lista de (posição, bytes antigos) para desfazer. Não muda o tamanho do arquivo."""
    d = bytes(data)
    ini = _afastados_ini(d)
    if ini is None:
        raise ValueError('Não achei a lista de afastados no save.')
    vagas = [ini + 20 * j for j in range(10)]
    ocupada = next((v for v in vagas if struct.unpack_from('<I', d, v + 4)[0] == pid), None)
    vaga = ocupada if ocupada is not None else next((v for v in vagas if d[v:v + 20] == _AF_VAZIA), None)
    if vaga is None:
        raise ValueError('A lista de afastados do jogo está cheia (10 jogadores).')
    cx = _caixa(d)
    if not cx or cx[1] is None:
        raise ValueError('Não achei a caixa de mensagens do jogo no save.')
    base, pos, cont, validas = cx
    # já existe a mensagem do médico desta lesão (mesmo jogador, recebida a partir do dia): só acerta a volta
    for o in reversed(validas):
        tipo, dt_ = struct.unpack_from('<II', d, o)
        if tipo == 0x11 and struct.unpack_from('<I', d, o + 0x28)[0] == pid and (_data_cod(dt_) or '') >= dia:
            desfazer = [(vaga, d[vaga:vaga + 20]), (o + 0x44, d[o + 0x44:o + 0x4C])]
            struct.pack_into('<5I', data, vaga, nreg, pid, _cod_data(dia), competicao, 1)
            struct.pack_into('<H', data, o + 0x44, codigo & 0xFFFF)
            struct.pack_into('<I', data, o + 0x48, _cod_data(volta))
            return desfazer
    livre = base + 80 * cont
    desfazer = [(vaga, d[vaga:vaga + 20]), (livre, d[livre:livre + 80]), (pos, d[pos:pos + 1])]
    struct.pack_into('<5I', data, vaga, nreg, pid, _cod_data(dia), competicao, 1)
    msg = bytearray(_MSG_LESAO)
    struct.pack_into('<I', msg, 0x04, _cod_data(dia))
    struct.pack_into('<I', msg, 0x24, nreg)
    struct.pack_into('<I', msg, 0x28, pid)
    struct.pack_into('<H', msg, 0x44, codigo & 0xFFFF)
    struct.pack_into('<I', msg, 0x48, _cod_data(volta))
    data[livre:livre + 80] = msg
    data[pos] = (cont + 1) % CAIXA_VAGAS
    return desfazer


def preparar_teste_codigos(data: bytearray, pid, nreg, dia, volta, codigos):
    """Só para descobrir os nomes das lesões: uma mensagem do médico por código, para o mesmo jogador."""
    cx = _caixa(bytes(data))
    if not cx or cx[1] is None:
        raise ValueError('Não achei a caixa de mensagens do jogo no save.')
    base, pos, cont, _ = cx
    for c in codigos:
        livre = base + 80 * cont
        msg = bytearray(_MSG_LESAO)
        struct.pack_into('<I', msg, 0x04, _cod_data(dia))
        struct.pack_into('<I', msg, 0x24, nreg)
        struct.pack_into('<I', msg, 0x28, pid)
        struct.pack_into('<H', msg, 0x44, c & 0xFFFF)
        struct.pack_into('<I', msg, 0x48, _cod_data(volta))
        data[livre:livre + 80] = msg
        cont = (cont + 1) % CAIXA_VAGAS
    data[pos] = cont


# ---------------- bloco comprimido dos jogadores (dias de lesão) ----------------
# Achado em 03/12/2026: o save guarda um bloco comprimido (zlib) com a ficha de carreira dos jogadores de cada clube
# (registros de 0x9C B, com o código do clube no começo). Os DIAS QUE FALTAM da lesão ficam em id + 0x70 (u8):
# Sosa 0 em 17/01, 6 em 21/01, 3 em 24/01, 0 em 30/01. Sem esse número o jogo não deixa o jogador indisponível,
# mesmo com a lista de afastados e a mensagem do médico.
# Estrutura: marca 20 11 09 12 00 00 00 00 | total descomprimido BE | soma dos comprimidos BE | pedaços:
# [descomprimido BE][comprimido BE][posição do próximo pedaço a partir da marca, BE; 0 no último] + zlib.
_BLOCO_MARCA = bytes.fromhex('2011091200000000')
LESAO_DIAS = 0x70


def _bloco_pedacos(data):
    import zlib
    m = data.find(_BLOCO_MARCA, 0x800000)
    if m < 0:
        return None, []
    base = m + 8
    total, = struct.unpack_from('>I', data, base)
    o = base + 8
    out = []
    while True:
        u, c, prox = struct.unpack_from('>III', data, o)
        ini = o + 12
        raw = zlib.decompress(data[ini:ini + c])
        if len(raw) != u:
            raise ValueError('bloco comprimido do save com tamanho inesperado')
        out.append({'ini': ini, 'comp': c, 'raw': raw})
        if not prox:
            break
        o = m + prox
    if sum(len(p['raw']) for p in out) != total:
        raise ValueError('bloco comprimido do save incompleto')
    return base, out


def _deflate_exato(raw, alvo):
    """zlib (78 da) com exatamente 'alvo' bytes: comprime o começo e guarda o fim sem compressão (bloco 'stored'),
    com blocos vazios para acertar o último byte. Assim o save não muda de tamanho nem de posições."""
    import zlib
    adl = struct.pack('>I', zlib.adler32(raw) & 0xFFFFFFFF)
    for nivel in (9, 6, 8, 7, 5, 4, 3, 2, 1):
        z = zlib.compress(raw, nivel)
        if len(z) == alvo and z[:2] == b'\x78\xda':
            return z
        for k in range(0, 60000):
            c = zlib.compressobj(nivel, zlib.DEFLATED, 15)
            corpo = c.compress(raw[:len(raw) - k]) + c.flush(zlib.Z_FULL_FLUSH)
            if corpo[:2] != b'\x78\xda':
                break
            fim = raw[len(raw) - k:]
            tam = len(corpo) + 5 + k + 4
            if tam > alvo:
                break
            falta = alvo - tam
            if falta % 5 == 0:
                vazio = b'\x00\x00\x00\xff\xff' * (falta // 5)
                final = b'\x01' + struct.pack('<HH', k, k ^ 0xFFFF) + fim
                z = corpo + vazio + final + adl
                if zlib.decompress(z) == raw:
                    return z
    raise ValueError('não consegui regravar o bloco do save do mesmo tamanho')


def _registro_jogador(raw, pid, team_id=None, nreg=None):
    """Posição dos dias de lesão do jogador no bloco. Registro: nº | id | posições | … | +0x5C clube (ff ff ff ff
    em quem chegou na temporada) | +0x60 fim do contrato | +0x64 chegada | +0x68 ff ff 00 00 | … | +0x70 dias."""
    b = struct.pack('<I', pid)
    i = raw.find(b)
    while i != -1:
        if i >= 4 and i + 0x78 <= len(raw):
            clube = struct.unpack_from('<I', raw, i + 0x5C)[0]
            ok = (team_id is None or clube == 0xFFFFFFFF or (clube >> 14) == team_id) and \
                 (nreg is None or struct.unpack_from('<I', raw, i - 4)[0] & 0xFFFF == nreg)
            ano = struct.unpack_from('<H', raw, i + 0x60)[0]
            if ok and 2000 <= ano < 2100 and raw[i + 0x68:i + 0x6C] == b'\xff\xff\x00\x00':
                return i + LESAO_DIAS
        i = raw.find(b, i + 1)
    return None


SETA_OFF = 0x74     # u16 a partir do id: bits 0-6 = ?, bits 7-9 = SETA DE CONDIÇÃO (0 ↓, 1 ↘, 2 →, 3 ↗, 4 ↑)


def _bloco_ler(data, pids, team_id=None):
    """{pid: posição dos dias de lesão no bloco} e o bloco descomprimido inteiro."""
    _, peds = _bloco_pedacos(data)
    blob = b''.join(p['raw'] for p in peds)
    out = {}
    for pid in pids:
        i = _registro_jogador(blob, pid, team_id)
        if i is None and team_id is not None:       # chegou de outro clube: o registro ainda traz o clube antigo
            i = _registro_jogador(blob, pid)
        if i is not None:
            out[pid] = i
    return out, blob


def dias_lesao_jogo(data, pids, team_id=None):
    """Dias de lesão que o próprio jogo conta para cada jogador (0 = disponível)."""
    try:
        pos, blob = _bloco_ler(data, pids, team_id)
    except Exception:
        return {}
    return {pid: blob[i] for pid, i in pos.items()}


def setas_jogo(data, pids, team_id=None):
    """Seta de condição de cada jogador no jogo: 0 ↓ péssima, 1 ↘, 2 → normal, 3 ↗, 4 ↑ ótima.
    Conferido com o plano de jogo em 03/12/2026 (30 de 30 jogadores)."""
    try:
        pos, blob = _bloco_ler(data, pids, team_id)
    except Exception:
        return {}
    off = SETA_OFF - LESAO_DIAS
    return {pid: (struct.unpack_from('<H', blob, i + off)[0] >> 7) & 7 for pid, i in pos.items()}


def _bloco_editar(data: bytearray, mudancas, team_id=None):
    """Aplica mudanças nas fichas do bloco comprimido. mudancas = {pid: função(bytearray_do_bloco, pos_dias)}.
    Recomprime cada pedaço alterado uma vez, do MESMO tamanho. Devolve o desfazer."""
    base, peds = _bloco_pedacos(bytes(data))
    if base is None:
        raise ValueError('Não achei o bloco dos jogadores no save.')
    blob = bytearray(b''.join(p['raw'] for p in peds))
    for pid, fn in mudancas.items():
        nreg = None
        if isinstance(pid, tuple):
            pid, nreg = pid
        i = _registro_jogador(bytes(blob), pid, team_id, nreg)
        if i is None:
            i = _registro_jogador(bytes(blob), pid, None, nreg)
        if i is None:
            raise ValueError('Não achei a ficha do jogador no bloco do save.')
        fn(blob, i)
    desfazer, ini = [], 0
    for p in peds:
        novo = bytes(blob[ini:ini + len(p['raw'])])
        ini += len(p['raw'])
        if novo == p['raw']:
            continue
        z = _deflate_exato(novo, p['comp'])
        desfazer.append((p['ini'], bytes(data[p['ini']:p['ini'] + p['comp']])))
        data[p['ini']:p['ini'] + p['comp']] = z
    return desfazer


def preparar_dias_lesao(data: bytearray, pid, dias, team_id=None, nreg=None):
    """Grava os dias de lesão do jogador no bloco comprimido. Devolve o desfazer."""
    def fn(blob, i):
        blob[i] = max(0, min(255, int(dias)))
    return _bloco_editar(data, {(pid, nreg): fn}, team_id)


def preparar_setas(data: bytearray, setas, team_id=None):
    """Grava a seta de condição (0..4) de vários jogadores: {pid: seta}. Devolve o desfazer."""
    off = SETA_OFF - LESAO_DIAS

    def faz(v):
        def fn(blob, i):
            w = struct.unpack_from('<H', blob, i + off)[0]
            struct.pack_into('<H', blob, i + off, (w & ~(7 << 7)) | ((max(0, min(4, int(v))) & 7) << 7))
        return fn
    return _bloco_editar(data, {pid: faz(v) for pid, v in setas.items()}, team_id)


# 4.42: listas do jogador na ficha do bloco comprimido, u8 em id+0x76: bit 0 = lista de transferências, bit 1 = lista de
# empréstimos (bit 2 = outra opção do menu do jogador). Achado em 03/12 comparando o save antes/depois de listar o
# Khellven pelo menu do PES (só esse byte mudou só nele) e conferido com a memória do jogo: 516 de 518 e 1484 de 1484.
LISTA_OFF = 0x76
LISTA_TRANSF, LISTA_EMPREST = 1, 2


def listas_jogo(data, pids, team_id=None):
    """{pid: byte das listas} do save (bit 0 transferências, bit 1 empréstimos)."""
    try:
        pos, blob = _bloco_ler(data, pids, team_id)
    except Exception:
        return {}
    off = LISTA_OFF - LESAO_DIAS
    return {pid: blob[i + off] for pid, i in pos.items()}


def preparar_listas(data: bytearray, mudancas, team_id=None):
    """Liga/desliga bits das listas: {pid: (bit, ligado)}. Devolve o desfazer."""
    off = LISTA_OFF - LESAO_DIAS

    def faz(bit, on):
        def fn(blob, i):
            blob[i + off] = (blob[i + off] | bit) if on else (blob[i + off] & ~bit & 0xFF)
        return fn
    return _bloco_editar(data, {pid: faz(b, on) for pid, (b, on) in mudancas.items()}, team_id)


TRAVA = None          # função(caminho) -> motivo para não gravar agora, ou None (o app define)
AO_GRAVAR = None      # função(caminho, motivo) chamada depois de uma gravação conferida (o app avisa na tela, 4.48)


def anotar_backup(bk, car, motivo):
    """Ficha da cópia de segurança: de qual save ela é (arquivo, carreira, data do jogo) e por que o app gravou."""
    import json
    ficha = bk + '.json'
    try:
        info = json.load(open(ficha, encoding='utf-8')) if os.path.exists(ficha) else {}
    except (OSError, ValueError):
        info = {}
    if not info:
        info = {'arquivo': os.path.basename(car.path), 'caminho': car.path, 'carreira': car.slot_name,
                'clube': car.club_line.split('/')[0].strip(), 'data_jogo': car.date.isoformat() if car.date else None,
                'copiado_em': time.strftime('%Y-%m-%d %H:%M:%S'), 'motivos': []}
    if motivo and motivo not in info['motivos']:
        info['motivos'].append(motivo)
    try:
        json.dump(info, open(ficha, 'w', encoding='utf-8'), ensure_ascii=False)
    except OSError:
        pass


def listar_backups(backup_dir):
    """Cópias de segurança do save, da mais nova para a mais antiga, com a ficha de cada uma."""
    import glob, json
    out = []
    for bk in sorted(glob.glob(os.path.join(backup_dir, 'ML_*.bak')), key=os.path.getmtime, reverse=True):
        try:
            info = json.load(open(bk + '.json', encoding='utf-8'))
        except (OSError, ValueError):
            info = {}
        if not info:          # cópia antiga, sem ficha: lê o cabeçalho uma vez e guarda
            try:
                sf = pescrypt.decrypt(open(bk, 'rb').read())
                desc = '\n'.join(sf.subtitle)
                m = DATE_RE.search(desc)
                linhas = desc.split('\n')
                info = {'arquivo': None, 'caminho': None, 'carreira': sf.subtitle[0] if sf.subtitle else '',
                        'clube': linhas[1].split('/')[0].strip() if len(linhas) > 1 else '',
                        'data_jogo': f'{int(m.group(3)):04d}-{int(m.group(2)):02d}-{int(m.group(1)):02d}' if m else None,
                        'copiado_em': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(bk))), 'motivos': []}
                json.dump(info, open(bk + '.json', 'w', encoding='utf-8'), ensure_ascii=False)
            except Exception:
                continue
        out.append({'id': os.path.basename(bk), 'tamanho': os.path.getsize(bk), **info})
    return out


def restaurar_backup(backup_dir, bk_id, destino, log=print):
    """Volta o save para uma cópia de segurança. Antes guarda o save atual (dá para desfazer o desfazer)."""
    if not re.fullmatch(r'ML_\d+\.bak', bk_id or ''):
        raise ValueError('Cópia inválida.')
    bk = os.path.join(backup_dir, bk_id)
    if not os.path.exists(bk):
        raise ValueError('Essa cópia não existe mais.')
    pescrypt.decrypt(open(bk, 'rb').read())          # confere que a cópia abre
    atual = os.path.join(backup_dir, f'ML_{int(os.path.getmtime(destino))}.bak')
    if not os.path.exists(atual):
        shutil.copy2(destino, atual)
        try:
            sf = pescrypt.decrypt(open(destino, 'rb').read())
            desc = '\n'.join(sf.subtitle)
            m = DATE_RE.search(desc)
            car = Career.__new__(Career)
            car.path, car.slot_name = destino, sf.subtitle[0] if sf.subtitle else ''
            car.club_line = desc.split('\n')[1] if '\n' in desc else ''
            car.date = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
            anotar_backup(atual, car, 'antes de restaurar outra cópia')
        except Exception:
            pass
    shutil.copyfile(bk, destino)
    log('save restaurado da cópia', bk_id, '->', destino)
    return atual


def limpar_backups(backup_dir, manter=15):
    """Guarda só as cópias de segurança mais recentes do save (cada uma tem uns 21 MB)."""
    import glob
    bks = sorted(glob.glob(os.path.join(backup_dir, 'ML_*.bak')), key=os.path.getmtime, reverse=True)
    for velho in bks[manter:]:
        for f in (velho, velho + '.json'):
            try:
                os.remove(f)
            except OSError:
                pass


def classificacoes(data: bytes):
    """Tabelas de classificação dos campeonatos de pontos corridos/grupos guardadas no save.
    Registro de 20 bytes: código do clube, posição, e 3 palavras com os números empacotados
    (pontos, vitórias, derrotas, empates, gols pró/contra, jogos)."""
    a = np.frombuffer(data[:len(data) // 4 * 4], '<u4')
    tabelas = []
    # começo de tabela: posição 1 em +4 e a do registro seguinte (20 bytes depois) entre 1 e 2
    ini = np.where(a == 1)[0]
    vistos = set()
    for i in ini:
        o = i * 4 - 4
        if o < 0 or o in vistos:
            continue
        linhas = []
        k = o
        ultima = 0
        while k + 20 <= len(data):
            code, pos, w0, w1, w2 = struct.unpack_from('<5I', data, k)
            tid = code >> 14
            if code == 0xffffffff or not (0 < tid < 200000) or not (ultima <= pos <= max(1, len(linhas) + 1)) or pos == 0:
                break
            j = w1 >> 24
            pts = w0 & 0xff
            v, der, emp = (w0 >> 8) & 0x3f, (w0 >> 14) & 0x3f, (w0 >> 20) & 0x3f
            gp, gc = w1 & 0xfff, (w1 >> 12) & 0xfff
            if j > 60 or v + der + emp != j or pts != 3 * v + emp:
                break
            linhas.append({'id': tid, 'pos': pos, 'pts': pts, 'j': j, 'v': v, 'e': emp, 'd': der,
                           'gp': gp, 'gc': gc, 'sg': gp - gc})
            ultima = pos
            k += 20
        if len(linhas) >= 4:
            tabelas.append(linhas)
            vistos.update(range(o, k, 20))
    return tabelas


# ---------------- moral (arquivo "Dados do time" que o jogo grava ao salvar o elenco) ----------------
def dados_usert(path, ids):
    """Do arquivo "Dados do time" (USERT): moral e fim de contrato de cada jogador.
    Bloco do jogador: começa com o id repetido duas vezes; +264 u16 ano, u8 mês, u8 dia do fim do contrato;
    +279 moral (3 bits: 4 = seta para cima ... 0 = seta para baixo)."""
    from . import pescrypt
    d = bytes(pescrypt.decrypt(open(path, 'rb').read()).data)
    out = {}
    # os blocos dos jogadores ficam numa tabela de 0x17C bytes; só alguns repetem o id duas vezes no começo
    # (até a 4.7.0 o app só achava esses). Acha o início da tabela e pega cada jogador pelo alinhamento.
    PASSO = 0x17C
    occ = {}
    for pid in ids:
        lst, i = [], d.find(struct.pack('<I', pid))
        while i != -1:
            lst.append(i)
            i = d.find(struct.pack('<I', pid), i + 1)
        occ[pid] = lst
    todos = {o for l in occ.values() for o in l}
    base = None
    if todos:
        cont = {}
        for o in todos:
            r = o % PASSO
            cont[r] = cont.get(r, 0) + 1
        base = max(cont, key=cont.get)
    for pid in ids:
        cand = [o for o in occ.get(pid, []) if base is not None and o % PASSO == base]
        o = cand[0] if cand else d.find(struct.pack('<II', pid, pid))
        if o < 0 or o + 280 > len(d):
            continue
        j = {'moral': d[o + 279] & 7}
        ano, mes, dia = struct.unpack_from('<HBB', d, o + 264)
        if 2000 <= ano <= 2100 and 1 <= mes <= 12 and 1 <= dia <= 31:
            j['contrato_ate'] = f'{ano:04d}-{mes:02d}-{dia:02d}'
        out[pid] = j
    return out


# ---------------------------------------------------------------- propostas de emprego ao técnico (jogo)
# Achado em 20/11/2026 comparando saves antes e depois de chegar a 2ª proposta (Coritiba, depois Universidad
# Católica): lista de u32 a FIN - 0x7C6D4 .. FIN - 0x7C6A4 (12 vagas). Cada vaga: (id do clube << 14) | código
# (6 e 332 nos exemplos; significado ainda não conhecido), 0xFFFFFFFF = vazia.
OFERTAS_TEC_INI = -0x7C6D8
OFERTAS_TEC_VAGAS = 14


def ofertas_tecnico(data: bytes, fin_off, clubes=None):
    """Clubes que fizeram proposta ao técnico no jogo: [{'time_id', 'codigo', 'vaga'}]."""
    if fin_off is None:
        return []
    ini = fin_off + OFERTAS_TEC_INI
    out = []
    for k in range(OFERTAS_TEC_VAGAS):
        o = ini + 4 * k
        if o < 0 or o + 4 > len(data):
            continue
        v = struct.unpack_from('<I', data, o)[0]
        if v == 0xFFFFFFFF or v == 0:
            continue
        tid, cod = v >> 14, v & 0x3FFF
        if clubes is not None and tid not in clubes:
            continue
        out.append({'time_id': tid, 'codigo': cod, 'vaga': k})
    return out


def tempo_jogo(data: bytes, pids):
    """Contador de tempo de jogo do próprio PES (tabela de 24 B: 0 | nº | id | valor u16 | 0xE198 u16 | ...).
    Cada partida do clube: -1 para quem joga, +1 para quem fica de fora; quem chega começa em 30.
    Valor alto = muito tempo sem jogar (é o que deixa o jogador insatisfeito no jogo). {id: valor}"""
    cont = contratos_clube(data, pids)
    out = {}
    for pid, c in cont.items():
        pat = struct.pack('<II', c['nreg'], pid)
        i = data.find(pat)
        while i != -1:
            if data[i + 10:i + 12] == b'\x98\xe1' and data[i - 4:i] == b'\x00\x00\x00\x00':
                out[pid] = struct.unpack_from('<H', data, i + 8)[0]
                break
            i = data.find(pat, i + 1)
    return out


def preparar_contrato(data: bytearray, pid, fim, salario=None, team_id=None, nreg=None):
    """Renovação: grava o fim do contrato ('AAAA-MM-DD') e o salário (euros/ano) na tabela de contratos (48 B) e o fim
    na ficha do bloco comprimido (+0x60). Devolve o desfazer."""
    d = bytes(data)
    c = contratos_clube(d, [pid] + [p for p in elenco(d, team_index(d, team_id))] if team_id else [pid]).get(pid)
    if not c:
        raise ValueError('Contrato do jogador não encontrado no save.')
    pat = struct.pack('<IIII', pid, c['salario'] // UNIT, c['rescisao'] // UNIT, _cod_data(c['fim']))
    i = d.find(pat)
    if i < 0 or d.find(pat, i + 1) >= 0:
        raise ValueError('Registro de contrato não achado (ou repetido) no save.')
    desfazer = [(i, d[i:i + 16])]
    if salario:
        struct.pack_into('<I', data, i + 4, int(round(salario / UNIT)))
    struct.pack_into('<I', data, i + 12, _cod_data(fim))
    novo_fim = _cod_data(fim)

    def fn(blob, k):
        struct.pack_into('<I', blob, k - LESAO_DIAS + 0x60, novo_fim)
    try:
        desfazer += _bloco_editar(data, {(pid, nreg): fn}, team_id)
    except Exception:
        data[i:i + 16] = desfazer[0][1]
        raise
    return desfazer
