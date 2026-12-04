"""Negócios do Master League escritos como o PES grava um negócio acertado (4.37).

Formato aprendido do app Boardroom (github.com/gvoze32/boardroom, que decodificou saves gravados a cada etapa de
negociações feitas no jogo). O app 4.29 escrevia só a oferta de 60 B; o jogo então dava o negócio como concluído
sem mudar o jogador de clube e a carreira deixava de salvar. Um negócio acertado tem, ao mesmo tempo:

  contrato novo (só compra)  tabela de contratos, linha de 48 B com estado 4 (chega na data de início)
  oferta                     tabela + 1140×48 (0xD5C0), 60 B
  acertados                  tabela + 0x47720, 6 B (oferta, índice do contrato, 0xFFFF)
  chegadas pendentes         0xC81870, 12 B (só compra)
  negócios da temporada      0xC803E0, 52 B (valor com sinal; tipo 1 compra, 2 empréstimo)
  histórico da negociação    tabela + 0x58740, blocos de 100 B (3 por vaga)
  notícia                    0xBE3360, 56 B (0x6E acerto, 0x6F empréstimo saindo)

No dia da chegada o próprio jogo muda o jogador de clube, completa o contrato e limpa as listas.
Tudo é conferido antes; qualquer coisa fora do esperado cancela sem escrever nada.
"""
import struct

RECORD = 48
HEADER_MAGIC = 0x74574
OFFERS_OFFSET = 1140 * RECORD
OFFER_RECORD = 60
MAX_OFFERS = 400
AGREED_OFFSET = 0x47720
AGREED_ENTRY = 6
MAX_AGREED = 100
PENDING = 0xC81870
PENDING_ENTRY = 12
MAX_PENDING = 64
SEASON = 0xC803E0
DEAL_ENTRY = 52
MAX_DEALS = 100
TIMELINE_OFFSET = 0x58740
TIMELINE_BLOCK = 100
TIMELINE_SLOT = 3 * TIMELINE_BLOCK
TIMELINE_ROUND = 12
TIMELINE_ROUNDS = 8
MAX_TIMELINE = 64
NEWS = 0xBE3360
NEWS_ROW = 56
MAX_NEWS = 200
NEWS_EVENT = 0x1B
NEWS_AGREED = 0x6E
NEWS_LOAN_OUT = 0x6F
NONE16 = 0xFFFF

CLUBS = 0x50
CLUB_RECORD = 0x690
ROSTER = 0x14C
COUNT = 0x426

BLANK_CONTRACT = [0xFFFF, 0xFFFFFFFF, 0, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFF, 0xFFFF, 0, 0, 0, 0xFFFF]
BLANK_OFFER = [0xFFFF, 0xFFFFFFFF, 0, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFF, 0, 0, 0, 0xFFFF, 0xFFFF, 0]
BLANK_NEWS = [0xFF, 0xFFFF, 0, 0xFFFF, 0, 0xFFFF, 0, 0xFFFFFFFF, 0xFFFF, 0xFFFFFFFF, 0, 0xFFFF, 0xFFFF, 0xFFFF]


class Recusado(ValueError):
    pass


# ------------------------------------------------------------------ datas
def pack(d):
    """date → u32 ano | mês<<16 | dia<<24"""
    return d.year | d.month << 16 | d.day << 24


def unpack(w):
    import datetime
    try:
        return datetime.date(w & 0xFFFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF)
    except ValueError:
        return None


def em_janela(d):
    return d.month in (1, 7, 8)


def fim_janela(d):
    import datetime
    if d.month == 1:
        return datetime.date(d.year, 1, 31)
    if 2 <= d.month <= 8:
        return datetime.date(d.year, 8, 31)
    return datetime.date(d.year + 1, 1, 31)


def chegada(hoje, esperar_janela=True):
    import datetime
    amanha = hoje + datetime.timedelta(days=1)
    if not esperar_janela or em_janela(amanha):
        return amanha
    return datetime.date(amanha.year, 7, 1) if amanha.month < 7 else datetime.date(amanha.year + 1, 1, 1)


# ------------------------------------------------------------------ leitura
def _w(data, off, n):
    if off < 0 or off + 4 * n > len(data):
        return None
    return list(struct.unpack_from('<%dI' % n, data, off))


def _h(data, off, n):
    if off < 0 or off + 2 * n > len(data):
        return None
    return list(struct.unpack_from('<%dH' % n, data, off))


def _enc(words):
    return struct.pack('<%dI' % len(words), *[w & 0xFFFFFFFF for w in words])


def club_ref(data, idx):
    return struct.unpack_from('<I', data, CLUBS + idx * CLUB_RECORD)[0]


def indice_do_clube(data, tid, n_clubes=800):
    """Índice na tabela de clubes do save do clube de id `tid` (referência = id << 14 | índice)."""
    for i in range(n_clubes):
        if CLUBS + (i + 1) * CLUB_RECORD > len(data):
            break
        ref = club_ref(data, i)
        if ref != 0xFFFFFFFF and ref >> 14 == tid and ref & 0x3FFF == i:
            return i
    return None


def elenco_clube(data, idx):
    """[(id interno, id do jogador)] do elenco do clube (pares em +0x14C, contagem em +0x426)."""
    base = CLUBS + idx * CLUB_RECORD
    if base + CLUB_RECORD > len(data):
        return []
    n = min(struct.unpack_from('<H', data, base + COUNT)[0] & 0x7F, 40)
    return [tuple(struct.unpack_from('<II', data, base + ROSTER + 8 * j)) for j in range(n)]


def clube_do_jogador(data, pid, n_clubes=800, tid=None):
    """(índice do clube, (id interno, id)) de quem tem o jogador no elenco; None se ninguém ou mais de um.
    Jogador convocado aparece também no elenco da seleção (teste de 03/12: Niclas Eliasson no Internacional e na
    Suécia): com `tid` (id do clube que o app conhece), vale o elenco desse clube."""
    achados = []
    for i in range(n_clubes):
        if CLUBS + (i + 1) * CLUB_RECORD > len(data):
            break
        for par in elenco_clube(data, i):
            if par[1] == pid:
                achados.append((i, par))
    if tid is not None and len(achados) > 1:
        doclube = [a for a in achados if (club_ref(data, a[0]) & 0x3FFFFFFF) >> 14 == tid]
        if len(doclube) == 1:
            return doclube[0]
    return achados[0] if len(achados) == 1 else None


def _is_record(w):
    if not w:
        return False
    fim = unpack(w[11])
    idx = w[0] & 0xFFFF
    return (w[8] != 0 and 0 < w[9] < 10_000_000 and fim is not None and 2000 <= fim.year <= 2150
            and w[6] & 0xFFFF == 0xFFFF and (idx <= 2000 or idx == NONE16))


def _is_blank(w):
    return bool(w) and w[0] & 0xFFFF == NONE16 and w[7] & 0xFFFF == 0xFFFF and w[8] == 0 and w[9] == 0 \
        and w[6] & 0xFFFF == 0xFFFF


class Tabela:
    """Tabela de contratos do clube gerenciado (achada pelos pares (id interno, id) do elenco)."""

    def __init__(self, data, meu_idx):
        self.data = data
        elenco = elenco_clube(data, meu_idx)
        if len(elenco) < 12:
            raise Recusado('elenco pequeno demais para achar os contratos com segurança')
        grupos = {}
        for iid, pid in elenco:
            pat = struct.pack('<II', iid, pid)
            i = data.find(pat)
            while i != -1:
                off = i - 28
                w = _w(data, off, 12)
                if _is_record(w) and (w[1] & 0x3FFF) == meu_idx:
                    grupos.setdefault(off % RECORD, []).append((off, pid))
                i = data.find(pat, i + 1)
        if not grupos:
            raise Recusado('não achei os contratos do clube')
        ranked = sorted(grupos.values(), key=lambda v: -len({p for _, p in v}))
        ancoras = ranked[0]
        vistos = {p for _, p in ancoras}
        if len(vistos) < max(10, (len(elenco) + 1) // 2):
            raise Recusado(f'só {len(vistos)} de {len(elenco)} jogadores têm contrato reconhecido')
        pos = [o for o, _ in ancoras]
        lo = min(pos)
        first = lo
        while _is_record(_w(data, first - RECORD, 12)):
            first -= RECORD
        slots, trailing, blanks = 0, 0, 0
        for i in range(400):
            w = _w(data, first + i * RECORD, 12)
            if _is_record(w):
                if trailing:
                    raise Recusado('a lista de contratos tem uma linha vazia no meio')
            elif _is_blank(w):
                trailing += 1
                blanks += 1
            else:
                break
            slots = i + 1
            if trailing >= 12:
                break
        if not blanks:
            raise Recusado('a lista de contratos está cheia')
        refs = {}
        for off, _ in ancoras:
            r = _w(data, off, 12)[1]
            refs[r] = refs.get(r, 0) + 1
        self.first, self.slots = first, slots
        self.team_ref = max(refs.items(), key=lambda kv: kv[1])[0]
        cab = _w(data, first - RECORD, 12)
        if not cab or cab[8] != HEADER_MAGIC or cab[9:12] != [0, 0, 0]:
            raise Recusado('o cabeçalho da tabela de contratos não é o esperado')

    def linhas(self):
        out = []
        for i in range(self.slots):
            w = _w(self.data, self.first + i * RECORD, 12)
            if not _is_record(w):
                break
            out.append(w)
        return out


def _primeiro_livre(maximo, estado):
    for i in range(maximo):
        e = estado(i)
        if e == 'livre':
            return i
        if e != 'usado':
            return None
    return None


class Listas:
    """As listas de negócio do save (ofertas, acertados, chegadas, temporada, histórico, notícias)."""

    def __init__(self, data, tab: Tabela):
        self.data, self.tab = data, tab
        f = tab.first
        self.ofertas = f + OFFERS_OFFSET

        def oferta(i):
            w = _w(data, self.ofertas + i * OFFER_RECORD, 15)
            if w is None:
                return None
            if w[0] & 0xFFFF == 0xFFFF and w[1] == 0xFFFFFFFF and w[7] == 0xFFFFFFFF and w[9] == 0 and w[10] == 0 \
                    and w[12] & 0xFFFF == 0xFFFF:
                return 'livre'
            if w[0] & 0xFFFF < 2000 and w[1] != 0xFFFFFFFF and w[7] != 0xFFFFFFFF and w[9] != 0:
                return 'usado'
            return None
        self.n_ofertas = _primeiro_livre(MAX_OFFERS, oferta)

        def acertado(i):
            h = _h(data, f + AGREED_OFFSET + i * AGREED_ENTRY, 3)
            if h is None:
                return None
            if h[0] == NONE16 and h[1] == NONE16:
                return 'livre'
            if h[0] < 2000 and (h[1] < 2000 or h[1] == NONE16):
                return 'usado'
            return None
        self.acertado_livre = _primeiro_livre(MAX_AGREED, acertado)

        def pendente(i):
            w = _w(data, PENDING + i * PENDING_ENTRY, 3)
            if w is None:
                return None
            if w == [0xFFFF, 0, 0]:
                return 'livre'
            if w[1] and w[2]:
                return 'usado'
            return None
        self.pendente_livre = _primeiro_livre(MAX_PENDING, pendente)

        def temporada(i):
            w = _w(data, SEASON + i * DEAL_ENTRY, 13)
            if w is None:
                return None
            if w[0] == 0xFFFF and not any(w[1:12]) and w[12] == 0xFFFF:
                return 'livre'
            if w[1] and not any(w[2:8]) and w[12] == 0xFFFF:
                return 'usado'
            return None
        self.temporada_livre = _primeiro_livre(MAX_DEALS, temporada)

        def bloco(b):
            h = _h(data, b, 2)
            if h is None:
                return None
            ok = True
            for r in range(TIMELINE_ROUNDS):
                x = _h(data, b + 4 + r * TIMELINE_ROUND, 6)
                if x is None or not (x[0] == NONE16 or (x[0] < 2000 and 2000 <= x[2] <= 2150 and 2000 <= x[4] <= 2150)):
                    ok = False
                    break
            if not ok or h[1] != 0xFFFF:
                return None
            if h[0] == 0xFF00:
                return 'livre'
            if h[0] & 0xFF == 0 and h[0] >> 8 < 0x10:
                return 'usado'
            return None
        hist = f + TIMELINE_OFFSET

        def vaga(i):
            s = hist + i * TIMELINE_SLOT
            a, b, c = bloco(s), bloco(s + TIMELINE_BLOCK), bloco(s + 2 * TIMELINE_BLOCK)
            if None in (a, b, c):
                return None
            return 'livre' if a == 'livre' and b == 'livre' else 'usado'
        v = _primeiro_livre(MAX_TIMELINE, vaga)
        self.historico_livre = None if v is None else hist + v * TIMELINE_SLOT
        self.noticia_livre, self.eventos = None, []
        for i in range(MAX_NEWS):
            w = _w(data, NEWS + i * NEWS_ROW, 14)
            if w is None:
                break
            if w == BLANK_NEWS:
                self.noticia_livre = i
                break
            d = unpack(w[13]) if w[0] & 0xFF != 0xFF else None
            if d is None:
                self.noticia_livre = 'erro'
                break
            if w[0] == NEWS_EVENT:
                self.eventos.append((i, d))
        faltam = [n for n, v in (('ofertas', self.n_ofertas), ('acertados', self.acertado_livre),
                                 ('chegadas', self.pendente_livre), ('temporada', self.temporada_livre),
                                 ('histórico', self.historico_livre)) if v is None]
        if self.noticia_livre == 'erro':
            faltam.append('notícias')
        if faltam:
            raise Recusado('as listas de negócio deste save não batem com o formato conhecido: ' + ', '.join(faltam))

    def linha_noticia(self, hoje):
        if isinstance(self.noticia_livre, int):
            return NEWS + self.noticia_livre * NEWS_ROW
        velhos = [(d, i) for i, d in self.eventos if (hoje - d).days >= 60]
        if not velhos:
            raise Recusado('a lista de notícias do jogo está cheia; avance alguns dias no jogo')
        return NEWS + min(velhos)[1] * NEWS_ROW

    def ofertas_atuais(self):
        return [_w(self.data, self.ofertas + i * OFFER_RECORD, 15) for i in range(self.n_ofertas)]

    def tem_oferta(self, iid, pid):
        return any(w[8] == iid and w[9] == pid for w in self.ofertas_atuais())

    @staticmethod
    def historico(numero, rodadas):
        b = struct.pack('<HH', 0, NONE16)
        for rodada, de, ate in rodadas:
            b += struct.pack('<6H', numero, rodada, de.year, de.day << 8 | de.month, ate.year, ate.day << 8 | ate.month)
        return b


def _numeros_usados(tab, listas):
    usados = {w[0] & 0xFFFF for w in tab.linhas()}
    usados |= {w[0] & 0xFFFF for w in listas.ofertas_atuais()}
    return usados


def _livre(usados, ini=0):
    n = ini
    while n in usados:
        n += 1
    return n


# ------------------------------------------------------------------ negócios
def compra(data, meu_idx, pid, valor_euros, salario_euros, fim, hoje, esperar_janela=True, rescisao_euros=0, de_tid=None):
    """Remendos [(posição, bytes)] de uma compra acertada: o jogador chega em `chegada` (amanhã, ou a abertura da
    janela). O dinheiro NÃO é descontado aqui (o app desconta junto, no mesmo save)."""
    achado = clube_do_jogador(data, pid, tid=de_tid)
    if not achado:
        raise Recusado('jogador não está em exatamente um elenco (sem clube, seleção ou repetido)')
    vend_idx, (iid, _) = achado
    if vend_idx == meu_idx:
        raise Recusado('o jogador já é do seu clube')
    if len(elenco_clube(data, meu_idx)) >= 40:
        raise Recusado('seu elenco já tem 40 jogadores')
    tab = Tabela(data, meu_idx)
    listas = Listas(data, tab)
    if any(w[7] == iid and w[8] == pid for w in tab.linhas()):
        raise Recusado('o jogador já está numa negociação ou com contrato no jogo')
    if listas.tem_oferta(iid, pid):
        raise Recusado('o jogador já tem uma oferta no jogo')
    usados = _numeros_usados(tab, listas)
    oferta_id = _livre(usados)
    indice = _livre(usados, oferta_id + 1)
    if indice >= 2000:
        raise Recusado('sem número de contrato livre')
    salario, valor, rescisao = int(round(salario_euros / 100)), int(round(valor_euros / 100)), int(round(rescisao_euros / 100))
    dia = chegada(hoje, esperar_janela)
    if not (1 <= salario < 10_000_000) or not (2000 <= fim.year <= 2150) or fim <= dia:
        raise Recusado('salário ou fim de contrato fora do aceito pelo jogo')
    n = len(tab.linhas())
    off_c = tab.first + n * RECORD
    if n >= tab.slots or not _is_blank(_w(data, off_c, 12)):
        raise Recusado('a lista de contratos está cheia')
    contrato = list(BLANK_CONTRACT)
    contrato[0], contrato[1], contrato[2], contrato[3] = indice, tab.team_ref, 4, pack(dia)
    contrato[7], contrato[8], contrato[9], contrato[10], contrato[11] = iid, pid, salario, rescisao, pack(fim)
    if not _is_record(contrato):
        raise Recusado('o contrato novo não passou na conferência')
    vend_ref = club_ref(data, vend_idx)
    oferta = [oferta_id, tab.team_ref, 4, pack(dia), 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFF, vend_ref, iid, pid,
              valor, valor, 0xFFFF, 0xFFFF, 0]
    temporada = [iid, pid, 0, 0, 0, 0, 0, 0, -valor, 1, 0, 0, 0xFFFF]
    rodadas = [(1, hoje, hoje), (2, hoje, fim_janela(hoje))]
    noticia = list(BLANK_NEWS)
    noticia[0], noticia[1], noticia[2], noticia[13] = NEWS_AGREED, iid, pid, pack(hoje)
    rem = [
        (off_c, _enc(contrato)),
        (listas.ofertas + listas.n_ofertas * OFFER_RECORD, _enc(oferta)),
        (SEASON + listas.temporada_livre * DEAL_ENTRY, _enc(temporada)),
        (listas.historico_livre, Listas.historico(oferta_id, rodadas)),
        (listas.historico_livre + TIMELINE_BLOCK, Listas.historico(indice, rodadas)),
        (tab.first + AGREED_OFFSET + listas.acertado_livre * AGREED_ENTRY, struct.pack('<3H', oferta_id, indice, NONE16)),
        (PENDING + listas.pendente_livre * PENDING_ENTRY, _enc([iid, pid, salario])),
        (listas.linha_noticia(hoje), _enc(noticia)),
    ]
    return rem, {'chegada': dia, 'oferta': oferta_id, 'indice': indice, 'de_clube': vend_idx, 'iid': iid}


def emprestimo(data, meu_idx, pid, outro_idx, saindo, valor_euros, fim_emprestimo, hoje, esperar_janela=True):
    """Empréstimo acertado. saindo=True: jogador do seu clube vai para outro_idx (o valor é receita);
    False: jogador do outro_idx vem para o seu clube. O contrato fica com o clube de origem."""
    de_idx, para_idx = (meu_idx, outro_idx) if saindo else (outro_idx, meu_idx)
    par = [p for p in elenco_clube(data, de_idx) if p[1] == pid]
    if len(par) != 1:
        raise Recusado('jogador não encontrado (ou repetido) no clube de origem')
    iid = par[0][0]
    if len(elenco_clube(data, para_idx)) >= 40:
        raise Recusado('o clube de destino já tem 40 jogadores')
    tab = Tabela(data, meu_idx)
    listas = Listas(data, tab)
    if listas.tem_oferta(iid, pid):
        raise Recusado('o jogador já tem uma oferta no jogo')
    if saindo:
        if not any(w[7] == iid and w[8] == pid and w[2] & 0xFF == 5 for w in tab.linhas()):
            raise Recusado('só jogador com contrato com o seu clube pode ser emprestado')
    elif any(w[7] == iid and w[8] == pid for w in tab.linhas()):
        raise Recusado('o jogador já está numa negociação ou com contrato no jogo')
    dia = chegada(hoje, esperar_janela)
    if fim_emprestimo <= dia or fim_emprestimo.year > 2150:
        raise Recusado('o empréstimo precisa terminar depois da chegada')
    oferta_id = _livre(_numeros_usados(tab, listas))
    if oferta_id >= 2000:
        raise Recusado('sem número de oferta livre')
    ref = lambda i: tab.team_ref if i == meu_idx else club_ref(data, i)
    valor = int(round(valor_euros / 100))
    oferta = [oferta_id, ref(para_idx), 4, pack(dia), 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFF, ref(de_idx), iid, pid,
              valor, valor, pack(fim_emprestimo), 0xFFFF, 0]
    temporada = [iid, pid, 0, 0, 0, 0, 0, 0, valor if saindo else -valor, 2, 0, 0, 0xFFFF]
    rodadas = [(1, hoje, fim_janela(hoje))] if saindo else [(1, hoje, hoje), (2, hoje, fim_janela(hoje))]
    noticia = list(BLANK_NEWS)
    noticia[0], noticia[1], noticia[2], noticia[13] = (NEWS_LOAN_OUT if saindo else NEWS_AGREED), iid, pid, pack(hoje)
    rem = [
        (listas.ofertas + listas.n_ofertas * OFFER_RECORD, _enc(oferta)),
        (SEASON + listas.temporada_livre * DEAL_ENTRY, _enc(temporada)),
        (listas.historico_livre, Listas.historico(oferta_id, rodadas)),
        (tab.first + AGREED_OFFSET + listas.acertado_livre * AGREED_ENTRY, struct.pack('<3H', oferta_id, NONE16, NONE16)),
        (listas.linha_noticia(hoje), _enc(noticia)),
    ]
    return rem, {'chegada': dia, 'oferta': oferta_id, 'iid': iid}


def aplicar(data: bytearray, remendos):
    for off, b in remendos:
        if off is None or off < 0 or off + len(b) > len(data):
            raise Recusado('posição fora do save')
        data[off:off + len(b)] = b


def diagnostico(data, meu_idx):
    """Resumo das listas (para conferir um save antes de escrever)."""
    tab = Tabela(data, meu_idx)
    li = Listas(data, tab)
    return {'contratos_inicio': hex(tab.first), 'vagas': tab.slots, 'linhas': len(tab.linhas()),
            'team_ref': hex(tab.team_ref), 'ofertas': li.n_ofertas, 'acertados_livre': li.acertado_livre,
            'chegadas_livre': li.pendente_livre, 'temporada_livre': li.temporada_livre,
            'historico_livre': hex(li.historico_livre), 'noticia_livre': li.noticia_livre}
