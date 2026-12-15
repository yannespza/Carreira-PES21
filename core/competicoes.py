"""5.0 (GOGOSZ Ultimate): nome de cada competição pelo número que o save usa.

O save só guarda o número do torneio (ex.: 29). O Ultimate traz três listas em texto que ligam esse número a
uma competição, e o app só LÊ essas listas:
  - GOGOSZ\\Placares\\map_competitions.txt   (placar de TV: "29, AMÉRICA DO SUL\\BRASIL\\BRASILEIRÃO SÉRIE A - GLOBO")
  - GOGOSZ\\Arbitros\\map_competitions.txt   (uniforme dos juízes: "213, Paulista  # Referee kits for the Campeonato Paulista")
  - GOGOSZ\\kitserver\\map_comp.txt          (uniformes de competição: "8, lib  # Libertadores")
O número completo do torneio carrega também o grupo/fase (1237 = 213 + 1024); procura primeiro o número completo
e depois só a competição (os 10 bits de baixo).
"""
import os
import re

NOMES = {}            # número -> nome bonito
FONTE = {}            # número -> de qual lista veio (para conferência)
_CARREGADO = {'pasta': None, 'mtimes': None}

SIGLAS = {'UEFA', 'FIFA', 'AFC', 'CAF', 'MLS', 'CONMEBOL', 'CONCACAF', 'EFL', 'FA', 'DFB', 'DFL', 'CSL', 'J1', 'J2',
          'USA', 'EUA', 'II', 'III', 'IV', 'MX', 'SPL', 'SPFL', 'RPL', 'ACL', 'UCL', 'UEL', 'KNVB', 'YBC', 'ICC'}
MINUSCULAS = {'de', 'do', 'da', 'dos', 'das', 'e', 'del', 'des', 'la', 'le', 'of', 'the', 'for'}
GENERICOS = ('GENÉRICO', 'GENERICO', 'GENERIC', 'AMISTOSO')
# nomes que as listas escrevem sem acento ou em inglês
CONSERTOS = {'Paulistao': 'Paulistão', 'Sudamericana': 'Sul-Americana', 'Copa Sudamericana': 'Sul-Americana',
             'Conmebol Recopa': 'Recopa Sul-Americana', 'Recopa': 'Recopa Sul-Americana',
             'Fifa Club World Cup': 'Mundial de Clubes', 'Club World Cup': 'Mundial de Clubes'}


def _bonito(t):
    t = re.sub(r'\s+', ' ', t).strip(' -_')
    if not t:
        return ''
    if t.isupper() or t.islower():
        pal = []
        for i, w in enumerate(t.split(' ')):
            if w.upper() in SIGLAS:
                pal.append(w.upper())
            elif i and w.lower() in MINUSCULAS:
                pal.append(w.lower())
            else:
                pal.append(w[:1].upper() + w[1:].lower())
        t = ' '.join(pal)
    return CONSERTOS.get(t, t)


def _linhas(p):
    try:
        with open(p, encoding='utf-8-sig', errors='replace') as f:
            for ln in f:
                m = re.match(r'\s*(\d+)\s*,\s*([^#\r\n]*?)\s*(?:#\s*(.*?))?\s*$', ln)
                if m:
                    yield int(m.group(1)), m.group(2).strip(), (m.group(3) or '').strip()
    except OSError:
        return


def _limpa_comentario(c):
    c = re.sub(r'\([^)]*\)', '', c or '').strip()
    if not c or re.match(r'P\d+\b', c) or c.lower().startswith(('referee', 'kits', 'generic', 'default')):
        return ''
    return c.split(' - ')[0].split(':')[0].strip()


def _de_placar(caminho, comentario):
    """(nome, fraco): fraco = placar genérico ou de emissora; o nome do juiz costuma ser melhor."""
    c = _limpa_comentario(comentario)
    partes = [x for x in re.split(r'[\\/]', caminho) if x]
    outros = bool(partes) and partes[0].upper() == 'OUTROS'
    if c:
        return _bonito(c) if c.isupper() else c, outros
    if not partes or any(g in partes[-1].upper() for g in GENERICOS):
        return '', True
    seg = partes[-1].split(' - ')[0].strip()
    fraco = outros or bool(re.search(r'\w-\w', seg))
    nm = _bonito(seg)
    if len(partes) >= 3 and partes[-2].upper() != 'BRASIL' and seg.upper().startswith(('PRIMEIRA', 'SEGUNDA', 'PRIMERA', 'SEGUNDA')):
        nm += f' ({_bonito(partes[-2])})'
    return nm, fraco


def _de_arbitro(pasta, comentario):
    c = comentario or ''
    m = re.search(r'kits?\s+for\s+(?:the\s+)?(.+)$', c, re.I)
    if m:
        c = m.group(1)
    c = _limpa_comentario(c) if not m else re.sub(r'\([^)]*\)', '', c).strip()
    return CONSERTOS.get(c, c)


def carregar(pasta_jogo):
    """Lê as três listas (só quando mudam). Devolve quantos números têm nome."""
    if not pasta_jogo:
        return 0
    g = os.path.join(pasta_jogo, 'GOGOSZ')
    arqs = {'placar': os.path.join(g, 'Placares', 'map_competitions.txt'),
            'arbitro': os.path.join(g, 'Arbitros', 'map_competitions.txt'),
            'kit': os.path.join(g, 'kitserver', 'map_comp.txt')}
    mt = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in arqs.values())
    if _CARREGADO['pasta'] == pasta_jogo and _CARREGADO['mtimes'] == mt:
        return len(NOMES)
    placar, arbitro, kit = {}, {}, {}
    for n, cam, com in _linhas(arqs['placar']):
        nm, fraco = _de_placar(cam, com)
        if nm:
            placar.setdefault(n, (nm, fraco))
    for n, pasta, com in _linhas(arqs['arbitro']):
        nm = _de_arbitro(pasta, com)
        if nm:
            arbitro.setdefault(n, nm)
    for n, _, com in _linhas(arqs['kit']):
        if com:
            kit.setdefault(n, CONSERTOS.get(com.strip(), com.strip()))
    NOMES.clear(); FONTE.clear()
    for n in set(placar) | set(arbitro) | set(kit):
        p = placar.get(n)
        # placar é a lista mais caprichada; na pasta "OUTROS" (placar genérico) o nome do juiz costuma ser melhor
        if p and not (p[1] and n in arbitro):
            NOMES[n], FONTE[n] = p[0], 'placar'
        elif n in arbitro:
            NOMES[n], FONTE[n] = arbitro[n], 'arbitro'
        elif p:
            NOMES[n], FONTE[n] = p[0], 'placar'
        else:
            NOMES[n], FONTE[n] = kit[n], 'kit'
    _CARREGADO.update(pasta=pasta_jogo, mtimes=mt)
    return len(NOMES)


def nome(torneio, padrao=None):
    """Nome da competição pelo número do save (completo ou só os 10 bits de baixo)."""
    if torneio is None:
        return padrao
    t = int(torneio)
    return NOMES.get(t) or NOMES.get(t & 1023) or padrao


def peso(nome_comp):
    """Ordem de importância para um clube brasileiro (menor = mais importante), pelo nome."""
    n = (nome_comp or '').lower()
    if 'série a' in n or n in ('brasileirão', 'campeonato brasileiro'):
        return 0
    ordem = (('libertadores',), ('supercopa do brasil',), ('copa do brasil',), ('paulist', 'carioca', 'mineiro', 'gaúcho', 'gaucho', 'baian'),
             ('sul-americana', 'sudamericana'), ('recopa',),
             ('mundial', 'intercontinental', 'club world'), ('série b',), ('série c',), ('série d',))
    for i, chaves in enumerate(ordem, 1):
        if any(c in n for c in chaves):
            return i
    return 50


def antigo(torneio):
    """Número da competição no padrão antigo do app (17 Série A, 79 B, 81 C, 80 D, 23 Copa do Brasil,
    86 Supercopa, 3 Libertadores, 5 Sul-Americana, 7 Recopa, 1 Mundial/Intercontinental), para as partes do app
    que ainda pensam nesses números (prêmios da liga, metas, títulos). Com as listas do Ultimate carregadas, um
    torneio sem equivalente vira 100000 + número (assim não se confunde com os números antigos: no Ultimate o 17 é
    a Premier League)."""
    t = int(torneio or 0)
    if not NOMES:
        return t & 1023
    n = (nome(t) or '').lower()
    if 'supercopa do brasil' in n:
        return 86
    if 'copa do brasil' in n:
        return 23
    for chave, cod in (('série b', 79), ('série c', 81), ('série d', 80)):
        if chave in n:
            return cod
    if 'série a' in n or n in ('brasileirão', 'campeonato brasileiro'):
        return 17
    if 'libertadores' in n:
        return 3
    if 'sul-americana' in n or 'sudamericana' in n:
        return 5
    if 'recopa' in n:
        return 7
    if any(c in n for c in ('intercontinental', 'mundial', 'club world')) and 'repescagem' not in n:
        return 1
    return 100000 + (t & 1023)
