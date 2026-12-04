"""Mercado de transferências do app: auxiliar técnico, diretor de futebol e propostas de outros clubes.

Como funciona (decidido com o usuário em 16/11/2026):
- O técnico escolhe as posições; o AUXILIAR varre os jogadores dos outros clubes (e os sem clube) e traz uma
  lista curta comparando com quem joga hoje na posição.
- O técnico indica um nome. O DIRETOR DE FUTEBOL negocia sozinho, alguns dias de jogo, e pode dar certo ou não.
  O técnico não vê preço, salário nem taxa (o custo existe e é descontado do orçamento quando a chegada for
  gravada no save).
- Outros clubes fazem propostas pelos jogadores do elenco. A diretoria CONSULTA o técnico, que aprova ou recusa.
  O valor acompanha o momento do jogador: gols, assistências, jogos como titular, nota, cartões, idade.
- Negócio fechado só se cumpre quando a JANELA DE TRANSFERÊNCIAS DO JOGO abre: aí o jogador sai de um clube e
  entra no outro. Com a janela fechada o app continua negociando; tudo fica na fila para a próxima abertura.
- Cada clube tem um caixa por janela, estimado pelas finanças reais (financas_clubes.py).

GRAVAR_NO_SAVE = False: a troca de clube no save ainda não está ligada (falta o teste no PC: comparar o save
antes e depois de uma transferência feita pelo jogo). Até lá o negócio fica "pronto para gravar".
Tudo aqui mexe só no estado do app (state['mercado'])."""
import random, datetime as dt
from .sim import d2s, s2d, _seed
from . import financas_clubes, mercado_reacoes

GRAVAR_NO_SAVE = False

# Janelas do CALENDÁRIO DO JOGO (mês, dia). Padrão do Master League do PES 2021; a confirmar no save.
# state['mercado']['janelas'] substitui, se o app achar as datas no save ou o usuário corrigir.
JANELAS_PADRAO = [{'nome': 'Janela do meio do ano', 'abre': (7, 1), 'fecha': (8, 31)},
                  {'nome': 'Janela do início do ano', 'abre': (1, 1), 'fecha': (1, 31)}]

POSICOES = ['GL', 'ZAG', 'LD', 'LE', 'VOL', 'MEI', 'MD', 'ME', 'PD', 'PE', 'ATA']
NOME_POS = {'GL': 'Goleiro', 'ZAG': 'Zagueiro', 'LD': 'Lateral direito', 'LE': 'Lateral esquerdo',
            'VOL': 'Volante', 'MEI': 'Meia', 'MD': 'Meia direita', 'ME': 'Meia esquerda',
            'PD': 'Ponta direita', 'PE': 'Ponta esquerda', 'ATA': 'Atacante'}
# posições parecidas que o auxiliar também considera
VIZINHAS = {'LD': ['MD'], 'LE': ['ME'], 'MD': ['PD', 'LD'], 'ME': ['PE', 'LE'], 'PD': ['MD', 'ATA'],
            'PE': ['ME', 'ATA'], 'VOL': ['MEI', 'ZAG'], 'MEI': ['VOL'], 'ATA': ['PD', 'PE'], 'ZAG': ['VOL'], 'GL': []}
# peso dos gols e assistências no "momento" do jogador, por posição
PESO_GOL = {'GL': 0, 'ZAG': 1.5, 'LD': 1.2, 'LE': 1.2, 'VOL': 1.2, 'MEI': 1.0, 'MD': 1.0, 'ME': 1.0,
            'PD': 0.8, 'PE': 0.8, 'ATA': 0.6}

DIAS_NEGOCIACAO = (3, 9)
PRAZO_RESPOSTA = 5            # dias para o técnico responder uma consulta de venda
CHANCE_PROPOSTA_SEMANA = 0.30  # perto da janela ou com ela aberta
MAX_CONSULTAS_ABERTAS = 2

MOTIVOS_FRACASSO = {
    'clube': ['O {clube} não aceitou vender.', 'O {clube} pediu um valor muito acima do que a diretoria aceita pagar.',
              'O {clube} considera o jogador inegociável nesta janela.'],
    'jogador': ['O jogador preferiu ficar no {clube}.', 'O empresário pediu um salário fora da realidade do clube.',
                'O jogador recebeu proposta de um clube maior e esfriou a conversa.'],
    'orcamento': ['A diretoria não tem orçamento de transferências para esse negócio agora.'],
    'salario': ['A folha salarial não comporta o salário dele agora: sem verba de salários, o diretor não fecha.'],
}


# ---------------------------------------------------------------- estado
def _m(state):
    m = state.setdefault('mercado', {})
    for k in ('relatorios', 'negociacoes', 'propostas', 'historico'):
        m.setdefault(k, [])
    m.setdefault('caixa', {})          # time_id -> {'janela': chave, 'saldo': euros}
    m.setdefault('seq', 0)
    # relatórios de versões antigas (antes da conta de orçamento, região e interesse do jogador) saem: traziam
    # nomes fora de alcance (Dembélé, Yamal, jogador repetido pela seleção)
    if any(not all('valor' in c for c in r.get('candidatos', [])) for r in m['relatorios']):
        m['relatorios'] = [r for r in m['relatorios'] if all('valor' in c for c in r.get('candidatos', []))]
    return m


def _id(m, pref):
    m['seq'] += 1
    return f'{pref}{m["seq"]}'


def _msg(engine, data, assunto, texto, clube, extra=None, de='Diretor de futebol'):
    if not engine:
        return
    engine.s['mensagens'].append({'id': engine._id(), 'data': data, 'empresa': '__diretoria__',
                                  'de': de + ' · ' + clube, 'assunto': assunto, 'texto': texto,
                                  'tipo': 'diretoria', 'oferta_id': None, 'lida': False, **(extra or {})})


# ---------------------------------------------------------------- janelas do jogo
def janelas(state):
    js = (state.get('mercado') or {}).get('janelas') or JANELAS_PADRAO
    return [{**j, 'abre': tuple(j['abre']), 'fecha': tuple(j['fecha'])} for j in js]


def _intervalos(state, ano):
    out = []
    for j in janelas(state):
        for a in (ano - 1, ano, ano + 1):
            ini = dt.date(a, *j['abre'])
            fim = dt.date(a if j['fecha'] >= j['abre'] else a + 1, *j['fecha'])
            out.append((ini, fim, j['nome']))
    return sorted(out)


def janela(state, hoje):
    """Situação da janela no calendário do jogo: aberta agora? quando abre a próxima?"""
    if not hoje:
        return {'aberta': False, 'nome': None, 'abre': None, 'fecha': None, 'confirmada': False}
    confirmada = bool((state.get('mercado') or {}).get('janelas'))
    for ini, fim, nome in _intervalos(state, hoje.year):
        if ini <= hoje <= fim:
            return {'aberta': True, 'nome': nome, 'abre': d2s(ini), 'fecha': d2s(fim), 'chave': d2s(ini),
                    'confirmada': confirmada}
    ini, fim, nome = next(x for x in _intervalos(state, hoje.year) if x[0] > hoje)
    return {'aberta': False, 'nome': nome, 'abre': d2s(ini), 'fecha': d2s(fim), 'chave': d2s(ini),
            'dias_para_abrir': (ini - hoje).days, 'confirmada': confirmada}


# ---------------------------------------------------------------- avaliação dos jogadores
def cgj_estimado(ficha, pos=None):
    """CGJ aproximado pelos atributos (para jogadores de outros clubes, cujo CGJ o save não guarda)."""
    if not ficha:
        return None
    a = ficha['atributos']
    p = pos or ''
    if p == 'GL':
        ks = ['Talento de goleiro', 'Firmeza de goleiro', 'Afastamento', 'Reflexos', 'Cobertura de goleiro']
    elif p == 'ZAG':
        ks = ['Talento defensivo', 'Desarme', 'Cabeceio', 'Contato físico', 'Impulsão', 'Agressividade']
    elif p in ('LD', 'LE'):
        ks = ['Talento defensivo', 'Desarme', 'Velocidade', 'Resistência', 'Passe alto', 'Aceleração']
    elif p == 'VOL':
        ks = ['Talento defensivo', 'Desarme', 'Passe rasteiro', 'Resistência', 'Contato físico', 'Agressividade']
    elif p in ('MEI', 'MD', 'ME'):
        ks = ['Passe rasteiro', 'Passe alto', 'Controle de bola', 'Talento ofensivo', 'Drible', 'Resistência']
    elif p in ('PD', 'PE'):
        ks = ['Velocidade', 'Aceleração', 'Drible', 'Controle de bola', 'Talento ofensivo', 'Finalização']
    else:
        ks = ['Finalização', 'Talento ofensivo', 'Controle de bola', 'Força do chute', 'Cabeceio', 'Aceleração']
    v = sorted((a.get(k) or 50 for k in ks), reverse=True)
    base = sum(v[:4]) / 4 * 0.75 + sum(v) / len(v) * 0.25
    return int(round(base + 0.4 * len(ficha.get('habilidades') or []) ** 0.5))


def valor_base(cgj, idade):
    """Valor de mercado em euros (mesma régua do app para os juniores: 69 de CGJ aos 18 anos = € 1 mi)."""
    if not cgj:
        return 0
    v = 1_000_000 * (1.23 ** (cgj - 69))
    if idade and idade > 21:
        v *= max(0.15, 1 - (idade - 21) * 0.07)
    elif idade and idade < 21:
        v *= 1 + (21 - idade) * 0.06
    return int(round(v, -4))


def momento(j):
    """Fator (0,6 a 1,8) e explicação do momento do jogador na temporada, pela súmula."""
    s = j.get('stats') or {}
    jogos = s.get('jogos') or 0
    if jogos < 3:
        return 1.0, ['poucos jogos na temporada']
    f, por = 1.0, []
    tit = (s.get('titular') or 0) / jogos
    f += (tit - 0.5) * 0.4
    por.append(f"titular em {s.get('titular', 0)} de {jogos} jogos")
    pg = PESO_GOL.get(j.get('pos'), 1.0)
    part = ((s.get('gols') or 0) * pg + (s.get('assist') or 0) * pg * 0.7) / jogos
    if pg:
        f += min(0.45, part * 0.6)
        if s.get('gols') or s.get('assist'):
            g_, a_ = s.get('gols', 0), s.get('assist', 0)
            por.append(f"{g_} gol{'s' if g_ != 1 else ''} e {a_} assistência{'s' if a_ != 1 else ''}")
    nota = s.get('nota_media')
    if nota:
        f += (nota - 6.2) * 0.18
        por.append(f'nota média {nota:.1f}'.replace('.', ','))
    if j.get('convocado'):
        f += 0.1
        por.append('convocado para a seleção')
    cart = (s.get('amarelos') or 0) + 3 * (s.get('vermelhos') or 0)
    if cart >= 6:
        f -= 0.08
        por.append(f"{s.get('amarelos', 0)} amarelos e {s.get('vermelhos', 0)} vermelhos")
    return round(max(0.6, min(1.8, f)), 2), por


def valor_momento(j):
    """Valor de mercado: na América do Sul, o da régua real da liga (valor_ref, 4.51); senão o do próprio jogo
    quando o PES está aberto (valor_jogo); senão a estimativa pelo CGJ. A fase do jogador mexe um pouco."""
    f, por = momento(j)
    if j.get('valor_ref'):                       # 4.51: régua real da liga sul-americana
        return int(round(j['valor_ref'] * (1 + (f - 1) * 0.5), -4)), f, por
    if j.get('valor_jogo'):
        return int(round(j['valor_jogo'] * (1 + (f - 1) * 0.5), -4)), f, por
    return int(round(valor_base(j.get('cgj'), j.get('idade')) * f, -4)), f, por


# ---------------------------------------------------------------- 4.51: valores reais da América do Sul
# Transfermarkt 2026 (valor total da liga em euros, clubes da 1ª divisão, jogador mais caro). Fontes: Lance!,
# Valora Analitik, Bolavip, El Salvador/Transfermarkt, Página Millonaria, Diário do Nordeste, MKT Esportivo.
# 'est' = número estimado (a fonte não trazia o jogador mais caro ou a liga inteira).
LIGAS_REAIS = {
    ('Brasil', 'Serie A'): (1_800_000_000, 20, 35_000_000),
    ('Brasil', 'Serie B'): (250_000_000, 20, 8_000_000),
    ('Brasil', 'Serie C'): (50_000_000, 20, 800_000),        # est: clubes de ~€2,5 mi, mais caro ~€0,6 mi
    ('Brasil', 'Serie D'): (25_000_000, 28, 400_000),        # est
    ('Argentina', ''): (990_000_000, 30, 11_000_000),
    ('Colômbia', ''): (207_000_000, 20, 5_000_000),          # mais caro: est
    ('Chile', ''): (177_000_000, 16, 4_000_000),             # mais caro: est
    ('Uruguai', ''): (168_000_000, 16, 4_500_000),           # mais caro: est
    ('Equador', ''): (170_000_000, 16, 6_000_000),           # mais caro: est
    ('Peru', ''): (140_000_000, 18, 3_000_000),              # mais caro: est
    ('Paraguai', ''): (138_000_000, 12, 4_000_000),          # mais caro: est
    ('Venezuela', ''): (100_000_000, 14, 2_500_000),         # mais caro: est
    ('Bolívia', ''): (92_000_000, 16, 2_000_000),            # mais caro: est
    ('Outros da América', ''): (20_000_000, 4, 1_500_000),   # est
}
ELENCO_MEDIO = 28


def _liga_real(pais, liga):
    return LIGAS_REAIS.get((pais, liga or '')) or LIGAS_REAIS.get((pais, ''))


def _inv_normal(q):
    """Inversa da normal padrão (aproximação de Acklam), sem bibliotecas."""
    import math
    a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.3577518672690, -30.66479806614716, 2.506628277459239]
    b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572]
    c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783]
    d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416]
    q = min(max(q, 1e-9), 1 - 1e-9)
    if q < 0.02425:
        t = math.sqrt(-2 * math.log(q))
        return (((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / ((((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1)
    if q > 1 - 0.02425:
        return -_inv_normal(1 - q)
    t = q - 0.5
    r = t * t
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * t / \
        (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def calibrar_valores(pool, mapa):
    """Põe em cada jogador de clube sul-americano o valor de mercado na régua real da liga dele ('valor_ref').
    Dentro da liga a ordem vem do próprio jogo (CGJ e idade) e do peso do clube; os valores seguem a distribuição
    do Transfermarkt (média por jogador = valor da liga ÷ elencos, o mais caro = o mais caro de verdade)."""
    import math
    grupos = {}
    for j in pool:
        tid = j.get('time_id')
        if tid is None or not j.get('cgj'):
            continue
        reg, pais, liga = local_do_time(mapa, tid)
        if reg != 'América do Sul':
            continue
        ref = _liga_real(pais, liga)
        if not ref:
            continue
        grupos.setdefault((pais, liga), (ref, []))[1].append(j)
    n_cal = 0
    for (pais, liga), ((total, n_times, topo), js) in grupos.items():
        if len(js) < 20:
            continue
        base = {j['id']: math.log(max(valor_base(j['cgj'], j.get('idade')), 10_000)) for j in js}
        por_clube = {}
        for j in js:
            por_clube.setdefault(j['time_id'], []).append(base[j['id']])
        forca = {t: sum(sorted(v, reverse=True)[:14]) / min(14, len(v)) for t, v in por_clube.items()}
        media_f = sum(forca.values()) / len(forca)
        # o clube pesa: o mesmo jogador vale mais num grande do que num pequeno (como no Transfermarkt)
        nota = sorted(js, key=lambda j: -(base[j['id']] + 0.6 * (forca[j['time_id']] - media_f)))
        n = len(nota)
        media = total / (n_times * ELENCO_MEDIO)
        z_top = _inv_normal(1 - 0.5 / n)
        dif = math.log(topo) - math.log(media)
        disc = z_top * z_top - 2 * dif
        sig = z_top - math.sqrt(disc) if disc > 0 else z_top
        mu = math.log(media) - sig * sig / 2
        for i, j in enumerate(nota):
            z = _inv_normal(1 - (i + 0.5) / n)
            j['valor_ref'] = int(max(10_000, round(math.exp(mu + sig * z), -4)))
            n_cal += 1
    return n_cal


# ---------------------------------------------------------------- caixa dos clubes
def caixa(m, tid, jan):
    """Saldo do clube nesta janela (reinicia a cada janela pelo orçamento sugerido nas finanças reais)."""
    if tid is None:
        return 10 ** 12
    c = m['caixa'].get(str(tid))
    if not c or c.get('janela') != jan.get('chave'):
        c = {'janela': jan.get('chave'), 'saldo': financas_clubes.orcamento_janela_eur(tid)}
        m['caixa'][str(tid)] = c
    return c['saldo']


def _gastar(m, tid, valor, jan):
    if tid is None:
        return
    caixa(m, tid, jan)
    m['caixa'][str(tid)]['saldo'] -= valor


# ---------------------------------------------------------------- auxiliar técnico
def _titular_da_posicao(elenco, pos):
    da_pos = [j for j in elenco if j.get('pos') == pos and j.get('cgj')]
    return max(da_pos, key=lambda j: j['cgj']) if da_pos else None


# ---------------------------------------------------------------- 4.20: mercado crível
EUROPA_PAISES = {'Inglaterra', 'França', 'Italia', 'Espanha', 'Alemanha', 'Outros Europa', 'Belgica', 'Turquia',
                 'Portugal', 'Holanda', 'Escocia', 'Dinamarca'}
AMERICA_NORTE = {'EUA', 'Mexico', 'CONCACAF', 'Costa Rica'}
AMERICA_SUL = {'Brasil', 'Argentina', 'Uruguai', 'Chile', 'Colombia', 'Equador', 'Paraguai', 'Peru', 'Bolivia', 'Venezuela'}
NOME_PAIS = {'Italia': 'Itália', 'Belgica': 'Bélgica', 'Escocia': 'Escócia', 'Colombia': 'Colômbia', 'Bolivia': 'Bolívia',
             'Mexico': 'México', 'EUA': 'Estados Unidos', 'Outros Europa': 'Outros (Europa)', 'CONCACAF': 'Outros (CONCACAF)'}
REGIOES = ['América do Sul', 'Europa', 'América do Norte e Central', 'Sem clube', 'Outros']


def local_do_time(mapa, tid):
    """(região, país, liga) do time pela pasta do kitserver do patch."""
    if tid is None:
        return 'Sem clube', 'Sem clube', ''
    cam = (mapa or {}).get(tid) or ''
    p = cam.split('\\')
    pais = p[0] if p and p[0] else ''
    liga = p[1].title() if len(p) > 2 else ''
    if pais == 'SELECOES':
        return 'Seleções', 'Seleções', liga
    if liga.upper() == 'OUTROS DA AMERICA':
        return 'América do Sul', 'Outros da América', ''
    if pais in AMERICA_SUL:
        reg = 'América do Sul'
    elif pais in EUROPA_PAISES:
        reg = 'Europa'
    elif pais in AMERICA_NORTE:
        reg = 'América do Norte e Central'
    else:
        reg = 'Outros'
    return reg, NOME_PAIS.get(pais, pais or 'Outros'), liga


def contexto(pool, meu_tid, elenco, orcamento, folha_livre=None, mapa=None, hoje=None):
    """Tudo o que o auxiliar e o diretor precisam para julgar se um negócio é possível."""
    por_clube = {}
    for j in pool:
        if j.get('time_id') is not None and j.get('cgj'):
            por_clube.setdefault(j['time_id'], []).append(j['cgj'])
    forca = {t: sum(sorted(v, reverse=True)[:15]) / min(15, len(v)) for t, v in por_clube.items() if len(v) >= 11}
    meus = sorted((j.get('cgj') or 0 for j in elenco if j.get('cgj')), reverse=True)
    meu_forca = sum(meus[:15]) / max(1, min(15, len(meus))) if meus else 70
    return {'meu_tid': meu_tid, 'forca': forca, 'meu_forca': meu_forca, 'meu_top': meus[2] if len(meus) > 2 else 80,
            'orc': orcamento if orcamento is not None else 10 ** 12, 'folha_livre': folha_livre, 'mapa': mapa or {},
            'por_clube': por_clube, 'hoje': hoje}


def indice_clube(tid, ctx):
    """Índice de poder: o das finanças reais quando existe; senão, pela força do elenco no jogo (clubes da Europa
    e de fora da base de finanças não são mais tratados como pequenos)."""
    c = financas_clubes._dados().get(int(tid)) if tid is not None else None
    if c:
        return c['indice_poder']
    est = financas_clubes.clube(tid) if tid is not None else None
    f = (ctx or {}).get('forca', {}).get(tid)
    por_forca = max(5, min(98, round((f - 62) * 4.2))) if f else None
    if por_forca is not None and est:
        return max(est['indice_poder'], por_forca)
    if por_forca is not None:
        reg = local_do_time((ctx or {}).get('mapa'), tid)[0]
        return min(98, por_forca + (15 if reg == 'Europa' else 0))
    return est['indice_poder'] if est else 20


def custo_estimado(j, ctx):
    """Quanto o clube dono pediria (euros) e o salário anual que o jogador vai querer."""
    valor, f, _ = valor_momento(j)
    if j.get('time_id') is None:
        base_sal = j.get('salario_jogo') or valor * 0.14
        return 0, int(round(max(base_sal * 1.1, 60_000), -3))
    pedida = 1.0 + indice_clube(j['time_id'], ctx) / 160
    if j.get('na_lista'):
        pedida = 0.9                     # o clube colocou à venda no jogo: aceita menos
    fim = j.get('contrato_ate')
    hoje_ = (ctx or {}).get('hoje')
    if fim and hoje_:
        try:
            meses = (dt.date.fromisoformat(fim) - hoje_).days / 30.4
        except ValueError:
            meses = 99
        if 0 <= meses <= 6:
            pedida *= 0.45               # contrato acabando: o clube prefere vender barato a perder de graça
        elif meses <= 12:
            pedida *= 0.75
    sal = max(valor * 0.13, 30_000 if j.get('valor_ref') else 80_000)
    if j.get('salario_jogo'):
        sal = max(sal * 0.5, j['salario_jogo'] * 1.15)   # para mudar, quer ganhar um pouco mais do que ganha
    if local_do_time(ctx.get('mapa'), j['time_id'])[0] == 'Europa':
        sal *= 1.8                       # salário europeu: para vir, quer ganhar parecido
    if eh_rival(j, ctx):
        pedida *= 1.4                    # rival só negocia com a gente por um preço bem acima
    return int(round(valor * pedida, -4)), int(round(sal, -3))


IDADE_EMPRESTIMO_RIVAL = 21


def eh_rival(j, ctx):
    """Jogador de um rival do nosso clube (clássicos do app + rivais escolhidos à mão)."""
    return j.get('time_id') is not None and j['time_id'] in ((ctx or {}).get('rivais') or ())


def viabilidade(j, ctx):
    """(chance 0..1, motivo do não). Chance 0 = nem vale a pena tentar (o auxiliar nem cita)."""
    custo, sal = custo_estimado(j, ctx)
    tid = j.get('time_id')
    cgj = j.get('cgj') or 0
    meu_idx = indice_clube(ctx['meu_tid'], ctx)
    if custo > ctx['orc'] * 1.05:
        return 0.0, f'custaria uns {_eur(custo)}, acima do orçamento'
    if ctx.get('folha_livre') is not None and sal > max(ctx['folha_livre'], 0) * 1.3 + 200_000:
        return 0.0, f'pediria uns {_eur(sal)} por ano de salário, que a folha não comporta'
    if (j.get('dias_lesao') or 0) > 30:
        return 0.0, f"está lesionado no jogo ({j['dias_lesao']} dias para voltar)"
    reg = local_do_time(ctx['mapa'], tid)[0] if tid is not None else None
    if reg == 'Seleções':
        return 0.0, 'é da seleção, não de um clube'
    europa = reg == 'Europa'
    idade = j.get('idade') or 25
    if tid is None and idade >= 36:
        return 0.0, 'sem clube e em fim de carreira'
    if tid is None and cgj >= ctx['meu_top'] + 4 and idade < 32:
        return 0.0, 'livre, mas com nível para clube europeu: espera proposta de lá'
    if europa and cgj >= ctx['meu_top'] - 2 and idade < 31:
        return 0.0, 'joga na Europa e não voltaria agora'
    if europa and indice_clube(tid, ctx) >= 85 and cgj >= ctx['meu_forca'] and idade < 33:
        return 0.0, 'peça de um gigante europeu: não sai para cá'
    if cgj >= ctx['meu_top'] + 6:
        return 0.0, 'nível acima do elenco: não trocaria de patamar para vir'
    idx = indice_clube(tid, ctx) if tid is not None else None
    p = (0.85 if cgj < ctx['meu_top'] else 0.6) if tid is None else 0.5 + (meu_idx - idx) / 120
    if tid is not None:
        top = sorted(ctx['por_clube'].get(tid, []), reverse=True)[:3]
        if top and cgj >= top[-1]:
            p -= 0.2                       # peça importante do clube
        elenco_dele = sorted(ctx['por_clube'].get(tid, []), reverse=True)
        if len(elenco_dele) >= 11 and cgj >= elenco_dele[10]:
            p -= 0.1                       # titular do clube dele
        if idx >= meu_idx + 20:
            p -= 0.25                      # clube bem maior: só vende se o jogador forçar
        if idx >= 55 and local_do_time(ctx['mapa'], tid)[1] == local_do_time(ctx['mapa'], ctx['meu_tid'])[1]:
            p -= 0.15                      # rival direto no mesmo país: não gosta de reforçar um concorrente
    if cgj >= ctx['meu_top'] + 3:
        p -= 0.15
    if custo > ctx['orc'] * 0.7:
        p -= 0.15                          # quase todo o orçamento numa compra
    if europa:
        p -= 0.2                           # trocar a Europa pela América do Sul pesa para o jogador
    if j.get('na_lista'):
        p += 0.25                          # à venda no jogo
    elif j.get('emprestavel'):
        p += 0.1
    if idade >= 31:
        p += 0.1
    elif idade <= 21:
        p -= 0.1
    p = round(max(0.0, min(0.88, p)), 2)
    if p < 0.08:
        return 0.0, 'o clube dele não vende e ele não força a saída'
    if eh_rival(j, ctx):
        # regra do técnico: negócio com rival é sempre muito difícil
        p = round(max(0.08, min(p * 0.4, 0.2)), 2)
    return p, None


def _eur1(v, simb='€'):
    return f'{simb} {v / 1e6:.1f} mi'.replace('.', ',') if abs(v) >= 1e6 else f'{simb} {v / 1e3:.0f} mil'


def _eur(v):
    """Na moeda do app (a do jogo) e, ao lado, em euros (4.51)."""
    from .sim import moeda
    simb, taxa = moeda()
    if taxa == 1:
        return _eur1(v)
    return f'{_eur1(v * taxa, simb)} ({_eur1(v)})'


def chance(meu_tid, j, pool_clube):
    """Chance (0 a 1) de o diretor fechar o negócio."""
    if j.get('time_id') is None:
        return 0.85
    p = 0.5 + (financas_clubes.indice(meu_tid) - financas_clubes.indice(j['time_id'])) / 150
    if pool_clube:
        top = sorted((x.get('cgj') or 0 for x in pool_clube), reverse=True)[:3]
        if top and (j.get('cgj') or 0) >= top[-1]:
            p -= 0.2                     # peça importante do clube
    idade = j.get('idade') or 25
    if idade >= 31:
        p += 0.1
    elif idade <= 21:
        p -= 0.1
    return round(max(0.05, min(0.9, p)), 2)


def chance_texto(c):
    return 'muito provável' if c >= 0.75 else 'provável' if c >= 0.55 else 'possível' if c >= 0.35 else 'difícil' if c >= 0.18 else 'muito difícil'


def varrer(state, posicoes, pool, meu_tid, elenco, hoje, por_posicao=5, ctx=None):
    """O auxiliar monta o relatório: os melhores candidatos de cada posição pedida."""
    m = _m(state)
    meus = {j['id'] for j in elenco}
    por_clube = {}
    for j in pool:
        por_clube.setdefault(j.get('time_id'), []).append(j)
    ocupados = {n['jogador']['id'] for n in m['negociacoes'] if n['status'] in ('negociando', 'acertada')}
    rel = {'id': _id(m, 'r'), 'data': d2s(hoje) if hoje else None, 'posicoes': [], 'candidatos': []}
    for pos in posicoes:
        if pos not in POSICOES:
            continue
        tit = _titular_da_posicao(elenco, pos)
        ref = (tit or {}).get('cgj') or 60
        cands = []
        for j in pool:
            if j['id'] in meus or j['id'] in ocupados or j.get('time_id') == meu_tid:
                continue
            if j.get('pos') != pos and pos not in VIZINHAS.get(j.get('pos'), []):
                continue
            if not j.get('cgj') or j['cgj'] < ref - 2:
                continue
            f, por = momento(j)
            if ctx:
                c, _nao = viabilidade(j, ctx)
                if not c:
                    continue                 # fora de alcance: o auxiliar nem cita
            else:
                c = chance(meu_tid, j, por_clube.get(j.get('time_id')))
            if pos in (m.get('prioridades') or []):
                c = round(min(0.92, c + 0.08), 2)       # o diretor se empenha nas prioridades do planejamento
            idade = j.get('idade') or 27
            nota = j['cgj'] + (f - 1) * 10 - max(0, idade - 29) * 1.2 + max(0, 23 - idade) * 0.8 + c * 6
            if j.get('pos') != pos:
                nota -= 3
            cands.append((nota, j, f, por, c))
        cands.sort(key=lambda x: -x[0])
        rel['posicoes'].append({'pos': pos, 'nome': NOME_POS[pos], 'titular': (tit or {}).get('nome'),
                                'titular_cgj': (tit or {}).get('cgj'), 'achados': len(cands)})
        for nota, j, f, por, c in cands[:por_posicao]:
            obs = []
            if tit:
                d = j['cgj'] - tit['cgj']
                obs.append(f"{'+' if d >= 0 else ''}{d} de CGJ sobre o {tit['nome']}" if d else f"mesmo nível do {tit['nome']}")
            else:
                obs.append('o elenco não tem ninguém de ofício na posição')
            if j.get('pos') != pos:
                obs.append(f"joga de {NOME_POS.get(j['pos'], j['pos'])}, mas faz a função")
            if f >= 1.15:
                obs.append('vive grande fase')
            elif f <= 0.85:
                obs.append('em baixa na temporada')
            if (j.get('idade') or 30) <= 22:
                obs.append('jovem, ainda pode evoluir')
            elif (j.get('idade') or 0) >= 32:
                obs.append('experiente, contrato curto')
            rel['candidatos'].append({
                'id': j['id'], 'nome': j['nome'], 'pos': j.get('pos'), 'para': pos, 'idade': j.get('idade'),
                'cgj': j['cgj'], 'time_id': j.get('time_id'), 'clube': j.get('clube') or 'Sem clube',
                'estilo': (j.get('ficha') or {}).get('estilo') or j.get('estilo'),
                'stats': j.get('stats') or {}, 'momento': f, 'momento_por': por,
                'chance': c, 'chance_texto': chance_texto(c), 'obs': obs,
                'valor': valor_momento(j)[0], 'regiao': local_do_time((ctx or {}).get('mapa'), j.get('time_id'))[1],
                'ref': {'nome': tit['nome'], 'cgj': tit['cgj']} if tit else None})
    m['relatorios'].append(rel)
    m['relatorios'] = m['relatorios'][-6:]
    return rel


# ---------------------------------------------------------------- busca igual à do jogo
# posição da ficha (siglas do jogo) -> posições do mercado
DA_FICHA = {'GO': 'GL', 'ZC': 'ZAG', 'LE': 'LE', 'LD': 'LD', 'VOL': 'VOL', 'MLG': 'MEI', 'MAT': 'MEI', 'MLE': 'ME',
            'MLD': 'MD', 'PTE': 'PE', 'PTD': 'PD', 'SA': 'ATA', 'CA': 'ATA'}


def aptidao(j, pos):
    """2 = joga bem (A), 1 = quebra o galho (B), 0 = não joga. A posição de origem conta como 2."""
    if j.get('pos') == pos:
        return 2
    return max([v for k, v in (j.get('aptidoes') or {}).items() if DA_FICHA.get(k) == pos] or [0])


def _cartao(j, ctx, extra=None):
    c, nao = viabilidade(j, ctx)
    custo, sal = custo_estimado(j, ctx)
    reg, pais, liga = local_do_time(ctx['mapa'], j.get('time_id'))
    f, por = momento(j)
    return {'id': j['id'], 'nome': j['nome'], 'pos': j.get('pos'), 'para': j.get('pos'), 'idade': j.get('idade'),
            'cgj': j.get('cgj'), 'time_id': j.get('time_id'), 'clube': j.get('clube') or 'Sem clube',
            'regiao': reg, 'pais': pais, 'liga': liga, 'estilo': j.get('estilo'), 'pe': j.get('pe'),
            'habilidades': j.get('habilidades') or [], 'aptidoes': j.get('aptidoes') or {},
            'stats': j.get('stats') or {}, 'momento': f, 'momento_por': por, 'valor': custo, 'salario': sal,
            'valor_do_jogo': bool(j.get('valor_jogo')) and not j.get('valor_ref'), 'valor_real': bool(j.get('valor_ref')), 'na_lista': j.get('na_lista'), 'dias_lesao': j.get('dias_lesao'),
            'contrato_ate': j.get('contrato_ate'), 'rival': eh_rival(j, ctx),
            'empresta': j.get('time_id') is not None and (not eh_rival(j, ctx) or (j.get('idade') or 99) <= IDADE_EMPRESTIMO_RIVAL),
            'chance': c, 'chance_texto': chance_texto(c) if c else 'Fora de alcance', 'nao': nao, **(extra or {})}


def filtros_busca(pool, mapa):
    """Opções da busca: região → país → liga → time, montadas com os times que existem na carreira."""
    arv = {}
    for j in pool:
        reg, pais, liga = local_do_time(mapa, j.get('time_id'))
        t = arv.setdefault(reg, {}).setdefault(pais, {}).setdefault(liga or '—', {})
        if j.get('time_id') is not None:
            t[j['time_id']] = j.get('clube')
    out = []
    for reg in REGIOES:
        if reg not in arv:
            continue
        paises = []
        for pais in sorted(arv[reg]):
            ligas = [{'nome': lg, 'times': sorted(({'id': i, 'nome': n} for i, n in ts.items()), key=lambda x: x['nome'])}
                     for lg, ts in sorted(arv[reg][pais].items())]
            paises.append({'nome': pais, 'ligas': ligas})
        out.append({'nome': reg, 'paises': paises})
    return out


def buscar(state, pool, ctx, f, meu_tid, limite=30):
    """Busca do técnico, com os filtros do jogo. Mostra também quem está fora de alcance (com o motivo)."""
    m = _m(state)
    mapa = ctx['mapa']
    res = []
    for j in pool:
        if j.get('time_id') == meu_tid or not j.get('cgj'):
            continue
        reg, pais, liga = local_do_time(mapa, j.get('time_id'))
        if f.get('regiao') and reg != f['regiao']:
            continue
        if f.get('pais') and pais != f['pais']:
            continue
        if f.get('liga') and (liga or '—') != f['liga']:
            continue
        if f.get('time') not in (None, '') and str(j.get('time_id')) != str(f['time']):
            continue
        if f.get('pos'):
            ap = aptidao(j, f['pos'])
            if ap < (2 if f.get('so_a') else 1):
                continue
        idade = j.get('idade') or 0
        if f.get('idade_max') and idade > int(f['idade_max']):
            continue
        if f.get('idade_min') and idade < int(f['idade_min']):
            continue
        if f.get('cgj_min') and j['cgj'] < int(f['cgj_min']):
            continue
        if f.get('pe') and j.get('pe') != f['pe']:
            continue
        if f.get('estilo') and j.get('estilo') != f['estilo']:
            continue
        if f.get('habilidade') and f['habilidade'] not in (j.get('habilidades') or []):
            continue
        if f.get('nome') and f['nome'].lower() not in (j.get('nome') or '').lower():
            continue
        cart = _cartao(j, ctx)
        if f.get('valor_max') and cart['valor'] > float(f['valor_max']) * 1e6:
            continue
        if f.get('so_viaveis') and not cart['chance']:
            continue
        res.append(cart)
    res.sort(key=lambda c: (-(1 if c['chance'] else 0), -c['cgj'], c['valor']))
    m['busca'] = {'filtros': f, 'total': len(res), 'lista': res[:limite]}
    return m['busca']


# ---------------------------------------------------------------- auxiliar observando
def observar(state, pool, ctx, elenco, hoje, partidas, meu_tid, engine=None, clube=''):
    """O auxiliar anota jogadores que se destacaram contra nós e, uma vez por semana, alguém em grande fase
    noutro clube. Só quem é viável (preço, salário e patamar) e melhoraria o elenco."""
    m = _m(state)
    obs = m.setdefault('observados', [])
    vistos = set(m.setdefault('obs_jogos', []))
    ja = {o['id'] for o in obs}
    meus = {j['id'] for j in elenco}
    por_id = {j['id']: j for j in pool}
    novos = []

    def serve(j):
        if not j or j['id'] in meus or j['id'] in ja or j.get('time_id') == meu_tid or not j.get('cgj'):
            return False
        if (j.get('idade') or 0) > 33:
            return False
        tit = _titular_da_posicao(elenco, j.get('pos'))
        if tit and j['cgj'] < (tit.get('cgj') or 0) - 1:
            return False
        return bool(viabilidade(j, ctx)[0])

    for p in partidas or []:
        chave = f"{p.get('data')}-{p.get('mandante')}-{p.get('visitante')}"
        if chave in vistos or meu_tid not in (p.get('mandante'), p.get('visitante')):
            continue
        vistos.add(chave)
        adv = p['escalacao_visitante'] if p.get('mandante') == meu_tid else p['escalacao_mandante']
        melhores = sorted((x for x in adv if (x.get('nota') or 0) >= 7.0), key=lambda x: -(x.get('nota') or 0))
        for x in melhores:
            j = por_id.get(x['id'])
            if serve(j):
                ref = _titular_da_posicao(elenco, j.get('pos'))
                novos.append(_cartao(j, ctx, {'motivo': f"Destaque contra nós ({p.get('data')}): nota {x['nota']:.1f}"
                                              + (f", {x['gols']} gol(s)" if x.get('gols') else ''),
                                              'quando': d2s(hoje), 'ref': {'nome': ref['nome'], 'cgj': ref['cgj']} if ref else None}))
                ja.add(j['id'])
                break
    m['obs_jogos'] = sorted(vistos)[-60:]
    sem = m.get('obs_semana')
    if hoje and (not sem or (hoje - s2d(sem)).days >= 7):
        m['obs_semana'] = d2s(hoje)
        fase = []
        for j in pool:
            st = j.get('stats') or {}
            if (st.get('jogos') or 0) < 5:
                continue
            f, por = momento(j)
            if f >= 1.15 and serve(j):
                fase.append((f, j, por))
        fase.sort(key=lambda x: -x[0])
        for f, j, por in fase[:2]:
            ref = _titular_da_posicao(elenco, j.get('pos'))
            novos.append(_cartao(j, ctx, {'motivo': 'Grande fase: ' + (', '.join(por) if por else 'números acima da média'),
                                          'quando': d2s(hoje), 'ref': {'nome': ref['nome'], 'cgj': ref['cgj']} if ref else None}))
            ja.add(j['id'])
    if novos:
        obs.extend(novos)
        m['observados'] = obs[-12:]
        linhas = [f"• {c['nome']} ({NOME_POS.get(c['pos'], c['pos'])}, {c['idade']} anos, {c['clube']}): {c['motivo']}."
                  for c in novos]
        _msg(engine, d2s(hoje), 'Jogadores que eu observei',
             'Professor, anotei alguns nomes que valem acompanhar. Todos cabem no nosso bolso, pelo que o diretor '
             'passou:\n' + '\n'.join(linhas) + '\nSe quiser algum, é só indicar ao diretor na aba Mercado.',
             clube, de='Auxiliar técnico')
    return novos


# ---------------------------------------------------------------- diretor de futebol (compras)
def indicar(state, cand_id, hoje, meu_tid, clube, engine=None, ctx=None, emprestimo=False):
    """O técnico indica um candidato do último relatório; o diretor abre a negociação.
    emprestimo=True (4.37): pede o jogador emprestado até o fim da temporada (paga só uma taxa)."""
    m = _m(state)
    cand = None
    fontes = [rel['candidatos'] for rel in reversed(m['relatorios'])]
    fontes += [(m.get('busca') or {}).get('lista') or [], m.get('observados') or []]
    for lista in fontes:
        cand = next((c for c in lista if c['id'] == cand_id), None)
        if cand:
            break
    if not cand:
        raise ValueError('Jogador não está nos relatórios do auxiliar nem na última busca.')
    if ctx:
        chc, nao = viabilidade(cand, ctx)
        if not chc:
            raise ValueError(f'O diretor nem abre conversa: {nao}.')
        cand = {**cand, 'chance': chc}
    cand.setdefault('para', cand.get('pos'))
    if any(n['jogador']['id'] == cand_id and n['status'] in ('negociando', 'acertada') for n in m['negociacoes']):
        raise ValueError('A diretoria já está cuidando desse jogador.')
    r = random.Random(_seed('neg', cand_id, d2s(hoje)))
    if ctx:
        c0, s0 = custo_estimado(cand, ctx)
        custo = int(round(c0 * r.uniform(0.95, 1.2), -4))
        salario = int(round(s0 * r.uniform(0.9, 1.15), -3))
    else:
        valor, f, _ = valor_momento(cand)
        pedida = 1.0 if cand['time_id'] is None else 1.0 + financas_clubes.indice(cand['time_id']) / 200
        custo = int(round(valor * pedida * r.uniform(0.95, 1.2), -4)) if cand['time_id'] is not None else 0
        salario = int(round(max(valor * 0.12, 60_000) * r.uniform(0.9, 1.15), -3))
    if emprestimo:
        if cand['time_id'] is None:
            raise ValueError('Jogador sem clube não pode vir emprestado: indique para contratar.')
        rival = eh_rival(cand, ctx)
        if rival and (cand.get('idade') or 99) > IDADE_EMPRESTIMO_RIVAL:
            raise ValueError(f"O {cand.get('clube') or 'clube dele'} é rival: só empresta para a gente jogador bem jovem "
                             f"(até {IDADE_EMPRESTIMO_RIVAL} anos).")
        custo = int(round(custo * 0.12, -4))           # taxa do empréstimo
        bonus = round(min(0.2, (cand.get('chance') or 0) + 0.05), 2) if rival else \
            round(min(0.9, (cand.get('chance') or 0) + 0.1), 2)
        cand = {**cand, 'chance': bonus}
    dias = r.randint(*DIAS_NEGOCIACAO)
    n = {'id': _id(m, 'n'), 'jogador': {k: cand.get(k) for k in ('id', 'nome', 'pos', 'idade', 'cgj', 'time_id', 'clube',
                                                                    'stats', 'momento', 'ref')},
         'para': cand['para'], 'status': 'negociando', 'inicio': d2s(hoje), 'previsto': d2s(hoje + dt.timedelta(days=dias)),
         'chance': cand['chance'], 'custo': custo, 'salario': salario, 'motivo': None}
    if emprestimo:
        n['tipo'] = 'emprestimo'
    m['negociacoes'].append(n)
    mercado_reacoes.reagir(state, 'sondagem', n['jogador'], d2s(hoje), clube, cand.get('ref'))
    _msg(engine, d2s(hoje), f'{"Pedido de empréstimo" if emprestimo else "Negociação aberta"}: {cand["nome"]}',
         f'Recebemos a sua indicação{" para pedir o jogador emprestado até o fim da temporada" if emprestimo else ""}. '
         f'Já fizemos o primeiro contato com '
         f'{"o " + cand["clube"] if cand["time_id"] is not None else "o empresário do jogador"} '
         f'e devemos ter uma resposta em até {dias} dias.', clube)
    return n


def cancelar(state, neg_id):
    m = _m(state)
    n = next((x for x in m['negociacoes'] if x['id'] == neg_id), None)
    if not n or n['status'] not in ('negociando', 'acertada'):
        raise ValueError('Essa negociação não pode mais ser cancelada.')
    n['status'], n['motivo'] = 'cancelada', 'Cancelada a pedido do técnico.'
    return n


def _resolver_compra(state, m, n, hoje, meu_tid, orcamento, jan, engine, clube, salario_livre=None):
    r = random.Random(_seed('res', n['id'], n['jogador']['id']))
    j = n['jogador']
    if n['custo'] > orcamento - _comprometido(m):
        n['status'], tipo = 'fracassou', 'orcamento'
    elif salario_livre is not None and (n.get('salario') or 0) > salario_livre - _comprometido_sal(m):
        n['status'], tipo = 'fracassou', 'salario'      # 4.50: não contrata quem a folha não paga
    elif r.random() < n['chance']:
        n['status'], tipo = 'acertada', None
    else:
        n['status'], tipo = 'fracassou', r.choice(['clube', 'clube', 'jogador']) if j['time_id'] is not None else 'jogador'
    n['resolvido'] = d2s(hoje)
    mercado_reacoes.reagir(state, 'acertada' if n['status'] == 'acertada' else 'fracassou', j, d2s(hoje),
                           clube, j.get('ref'))
    if n['status'] == 'acertada':
        if j['time_id'] is not None:
            caixa(m, j['time_id'], jan)
            m['caixa'][str(j['time_id'])]['saldo'] += n['custo']
        quando = 'Ele se apresenta agora, com a janela aberta.' if jan['aberta'] else \
            f'Ele chega quando a janela abrir ({_dbr(jan["abre"])}).'
        emp = n.get('tipo') == 'emprestimo'
        _msg(engine, d2s(hoje), f'{"Empréstimo acertado" if emp else "Contratação acertada"}: {j["nome"]}',
             f'{"Empréstimo fechado" if emp else "Negócio fechado"} com {j["nome"]} '
             f'({NOME_POS.get(n["para"], n["para"])}){" até o fim da temporada" if emp else ""}. {quando}', clube)
    else:
        n['motivo'] = r.choice(MOTIVOS_FRACASSO[tipo]).format(clube=j['clube'])
        _msg(engine, d2s(hoje), f'Negociação encerrada: {j["nome"]}',
             f'Não foi possível contratar {j["nome"]}. {n["motivo"]}', clube)


def acertar_agora(state, nid, hoje, meu_tid, engine, clube):
    """Só no espaço de teste: o diretor fecha a negociação na hora (para testar a transferência dentro da janela
    sem esperar os dias da negociação)."""
    m = _m(state)
    n = next((x for x in m['negociacoes'] if x['id'] == nid and x['status'] == 'negociando'), None)
    if not n:
        raise ValueError('Essa negociação não está mais em andamento.')
    n['chance'] = 1.0
    _resolver_compra(state, m, n, hoje, meu_tid, 10 ** 12, janela(state, hoje), engine, clube)
    return n


def _comprometido(m):
    # 4.37: negócio já gravado no save (dinheiro já saiu do orçamento do jogo) não conta de novo
    return sum(n['custo'] for n in m['negociacoes'] if n['status'] in ('acertada', 'pronta')
               and not (n.get('no_jogo') or {}).get('gravado'))


def _comprometido_sal(m):
    """4.50: salários dos negócios fechados que ainda não chegaram ao elenco (o jogo só desconta quando ele chega)."""
    return sum(n.get('salario') or 0 for n in m['negociacoes'] if n['status'] in ('acertada', 'pronta')
               and not (n.get('no_jogo') or {}).get('gravado'))


FONTES = (('rec_transmissao', 'TV'), ('rec_patrocinio', 'patrocínio'), ('rec_socios', 'sócios'),
          ('rec_bilheteria', 'bilheteria'))


def _cem_mil(v, cima=True):
    return int((-(-v // 100_000) if cima else v // 100_000) * 100_000)


def _no_elenco(elenco, pos):
    """4.50.1: quantos o elenco tem na posição e o melhor CGJ (para ver qual contratação é mais urgente)."""
    if elenco is None or not pos:
        return {}
    da_pos = [j for j in elenco if j.get('pos') == pos]
    cgjs = [j['cgj'] for j in da_pos if j.get('cgj')]
    return {'no_elenco': len(da_pos), 'melhor_cgj': max(cgjs) if cgjs else None}


def plano_verba(m, orcamento, salario_livre=None, dinheiro=None, capacidade=None, elenco=None):
    """4.49: quando as negociações abertas, somadas, passam da verba de transferências livre. A ordem é a da resposta
    prevista, que é a ordem em que o diretor fecha e reserva o dinheiro; 'cabe' diz quem ainda cabe nessa ordem.
    4.50: confere também os salários (verba de salários livre do jogo menos os já fechados), só sugere remanejar o
    que sobra dos salários depois dos novos e mostra de onde a diretoria tiraria a verba extra (receitas do clube)."""
    if orcamento is None:
        return None
    abertas = sorted((n for n in m['negociacoes'] if n['status'] == 'negociando'),
                     key=lambda n: (n['previsto'], n['inicio'], n['id']))
    if not abertas:
        return None
    comp = _comprometido(m)
    livre = orcamento - comp
    total = sum(n['custo'] for n in abertas)
    sal_total = sum(n.get('salario') or 0 for n in abertas)
    sal_comp = _comprometido_sal(m) if salario_livre is not None else 0
    sal_livre = (salario_livre - sal_comp) if salario_livre is not None else None
    falta_sal = max(0, sal_total - max(sal_livre, 0)) if sal_livre is not None else 0
    if total <= livre and not falta_sal:
        return None
    resto, resto_sal, itens = livre, sal_livre, []
    for n in abertas:
        sal = n.get('salario') or 0
        cabe_t = n['custo'] <= resto
        cabe_s = resto_sal is None or sal <= resto_sal
        cabe = cabe_t and cabe_s
        if cabe:
            resto -= n['custo']
            if resto_sal is not None:
                resto_sal -= sal
        itens.append({'id': n['id'], 'nome': n['jogador']['nome'], 'clube': n['jogador'].get('clube') or '',
                      'pos': n.get('para'), 'pos_nome': NOME_POS.get(n.get('para'), n.get('para') or ''),
                      'cgj': n['jogador'].get('cgj'), 'idade': n['jogador'].get('idade'), **_no_elenco(elenco, n.get('para')),
                      'previsto': n['previsto'], 'custo': n['custo'], 'salario': sal, 'cabe': cabe,
                      'falta_de': None if cabe else ('transferencias' if not cabe_t else 'salarios'),
                      'emprestimo': n.get('tipo') == 'emprestimo'})
    falta = _cem_mil(max(0, total - max(livre, 0)))
    falta_sal = _cem_mil(falta_sal)
    # remanejar só o que sobra dos salários depois de pagar os que vão chegar
    sobra_sal = _cem_mil(max(0, sal_livre - sal_total), cima=False) if sal_livre is not None else None
    mover = min(falta, sobra_sal) if sobra_sal is not None else falta
    aporte = falta + falta_sal
    din = dinheiro or {}
    fontes = [{'nome': n_, 'valor': din.get(k) or 0} for k, n_ in FONTES]
    receita = sum(f['valor'] for f in fontes)
    p = {'verba': orcamento, 'comprometido': comp, 'livre': max(livre, 0), 'total': total, 'falta': falta,
         'sal_livre': None if sal_livre is None else max(sal_livre, 0), 'sal_comprometido': sal_comp,
         'sal_total': sal_total, 'falta_sal': falta_sal, 'sobra_sal': sobra_sal, 'mover': mover,
         'aporte': aporte, 'aporte_salario': falta_sal, 'fontes': fontes, 'receita': receita,
         'capacidade': capacidade, 'itens': itens, 'chave': ','.join(sorted(n['id'] for n in abertas))}
    if capacidade:
        peso = aporte / capacidade
        p['aporte_chance'] = ('o presidente deve aceitar' if peso <= 0.35 else
                              'o presidente deve aceitar pedindo algo em troca' if peso <= 0.8 else
                              'pedido difícil: ele pode oferecer menos' if peso <= 1.4 else
                              'valor alto demais: ele quase certamente nega')
    # o que o diretor recomenda
    if falta and mover >= falta and not falta_sal:
        p['sugestao'] = 'mover'
    elif aporte:
        p['sugestao'] = 'aporte'
    return p


def _texto_verba(p):
    def linha(i, x):
        sal = f" + salário de {_eur(x['salario'])}/ano" if x['salario'] else ''
        pos = f", {x['pos_nome']}" if x.get('pos_nome') else ''
        pos += f", CGJ {x['cgj']}" if x.get('cgj') else ''
        tem = ''
        if x.get('no_elenco') is not None:
            tem = (f" · temos {x['no_elenco']} na posição" + (f" (melhor CGJ {x['melhor_cgj']})" if x.get('melhor_cgj') else '')
                   if x['no_elenco'] else ' · não temos ninguém na posição')
        if x['cabe']:
            ok = 'cabe'
        else:
            ok = 'NÃO cabe (' + ('salários' if x['falta_de'] == 'salarios' else 'transferências') + ')'
        return (f"{i + 1}. {x['nome']}{pos} ({x['clube']}): uns {_eur(x['custo'])}{sal}, resposta até "
                f"{_dbr(x['previsto'])}{tem} · {ok}")
    linhas = '\n'.join(linha(i, x) for i, x in enumerate(p['itens']))
    partes = []
    if p['falta']:
        partes.append(f"as negociações somam uns {_eur(p['total'])} e a verba de transferências livre é de "
                      f"{_eur(p['livre'])} (faltam uns {_eur(p['falta'])})")
    if p['falta_sal']:
        partes.append(f"os salários pedidos somam uns {_eur(p['sal_total'])}/ano e a verba de salários livre é de "
                      f"{_eur(p['sal_livre'])} (faltam uns {_eur(p['falta_sal'])})")
    t = f"Professor, {' e '.join(partes)}. Vou fechando nesta ordem:\n{linhas}\n"
    if p.get('sugestao') == 'mover':
        t += (f"Minha sugestão: remanejar {_eur(p['mover'])} dos salários. Depois dos salários dos que vão chegar ainda "
              f"sobram uns {_eur(p['sobra_sal'])} na folha, então dá sem apertar.\n")
    elif p.get('sugestao') == 'aporte':
        if p['falta_sal']:
            t += 'Remanejar dos salários não resolve: a folha precisa desse dinheiro para pagar quem chega. '
        elif p['falta'] and p['mover'] < p['falta']:
            t += (f"Dos salários só dá para tirar uns {_eur(p['mover'])} sem faltar para pagar quem chega. "
                  if p['mover'] else 'Dos salários não sobra nada depois de pagar quem chega. ')
        t += f"Minha sugestão: pedir {_eur(p['aporte'])} de verba extra ao presidente"
        t += f" ({_eur(p['aporte_salario'])} vão para a folha de salários)" if p['aporte_salario'] else ''
        t += f"; {p['aporte_chance']}.\n" if p.get('aporte_chance') else '.\n'
    if p['receita']:
        t += ('De onde sai: o clube faturou na temporada uns ' + _eur(p['receita']) + ' ('
              + ', '.join(f"{f['nome']} {_eur(f['valor'])}" for f in p['fontes'] if f['valor']) + ').')
        if p.get('capacidade'):
            t += f" A diretoria consegue liberar do caixa até uns {_eur(p['capacidade'])} por temporada para o futebol."
        t += '\n'
    t += 'Se preferir, desista de alguém para priorizar outro. Está tudo no quadro da Diretoria de futebol (Elenco > Mercado).'
    return t


def _avisar_verba(m, orcamento, hoje, engine, clube, salario_livre=None, dinheiro=None, capacidade=None, elenco=None):
    """Manda uma vez a lista do diretor quando a soma passa da verba (de novo só se mudarem as negociações)."""
    p = plano_verba(m, orcamento, salario_livre, dinheiro, capacidade, elenco)
    if not p:
        m['plano_verba_aviso'] = None
        return
    if m.get('plano_verba_aviso') == p['chave']:
        return
    m['plano_verba_aviso'] = p['chave']
    _msg(engine, d2s(hoje), 'Verba para as contratações: precisamos decidir', _texto_verba(p), clube)


def _dbr(s):
    d = s2d(s)
    return f'{d.day:02d}/{d.month:02d}/{d.year}'


# ---------------------------------------------------------------- propostas pelos jogadores do elenco
def _compradores(meu_tid, pool_tids):
    out = []
    for c in financas_clubes.todos():
        if c['time_id'] != meu_tid and (not pool_tids or c['time_id'] in pool_tids):
            out.append(c)
    return out


def _nova_proposta(state, m, hoje, meu_tid, elenco, jan, r, engine, clube, pool_tids):
    abertas = [p for p in m['propostas'] if p['status'] == 'consulta']
    if len(abertas) >= MAX_CONSULTAS_ABERTAS:
        return None
    ja = {p['jogador']['id'] for p in m['propostas'] if p['status'] in ('consulta', 'aprovada', 'pronta')}
    cands = [j for j in elenco if j.get('cgj') and j['id'] not in ja]
    if not cands:
        return None
    lst = set(m.get('listados') or [])
    pesos = [max(1, valor_momento(j)[0]) ** 0.5 * (6 if j['id'] in lst else 1) for j in cands]
    j = r.choices(cands, pesos)[0]
    valor, f, por = valor_momento(j)
    compradores = [c for c in _compradores(meu_tid, pool_tids) if caixa(m, c['time_id'], jan) >= valor * 0.85]
    if not compradores:
        return None
    comp = r.choices(compradores, [max(5, c['indice_poder']) ** 1.5 for c in compradores])[0]   # clubes fortes procuram mais
    oferta = int(round(min(caixa(m, comp['time_id'], jan), valor * r.uniform(0.85, 1.3)), -4))
    p = {'id': _id(m, 'p'), 'jogador': {k: j.get(k) for k in ('id', 'nome', 'pos', 'idade', 'cgj', 'stats')},
         'comprador': comp['clube'], 'comprador_id': comp['time_id'], 'valor': oferta, 'valor_momento': valor,
         'momento': f, 'momento_por': por, 'status': 'consulta', 'data': d2s(hoje),
         'prazo': d2s(hoje + dt.timedelta(days=PRAZO_RESPOSTA))}
    avaliacao = 'acima' if oferta > valor * 1.08 else 'abaixo' if oferta < valor * 0.92 else 'dentro'
    p['avaliacao'] = avaliacao
    m['propostas'].append(p)
    mercado_reacoes.reagir(state, 'proposta', {**p['jogador'], 'momento': f, 'comprador': comp['clube']},
                           d2s(hoje), clube)
    _msg(engine, d2s(hoje), f'Proposta do {comp["clube"]} por {j["nome"]}',
         f'O {comp["clube"]} fez uma proposta por {j["nome"]}. A diretoria avalia que o valor está {avaliacao} do que '
         f'ele vale hoje e quer a sua opinião antes de responder. Responda até {_dbr(p["prazo"])} na aba Elenco > Mercado.',
         clube)
    return p


EUROPA = ['Benfica', 'Porto', 'Sporting', 'Ajax', 'PSV', 'Chelsea', 'Manchester City', 'Real Madrid', 'Barcelona',
          'Atlético de Madrid', 'Lyon', 'Monaco', 'Brighton', 'RB Leipzig', 'Bayer Leverkusen', 'Juventus', 'Milan',
          'Internazionale', 'Zenit', 'Shakhtar Donetsk', 'Lille', 'Villarreal', 'Real Betis', 'Feyenoord']
CHANCE_EUROPA_SEMANA = 0.12


def _proposta_europa(state, m, hoje, jovens, jan, r, engine, clube):
    """Clube europeu sonda uma joia (até 21 anos, CGJ 70+ ou evolução forte). Valores bem acima do mercado."""
    ja = {p['jogador']['id'] for p in m['propostas'] if p['status'] in ('consulta', 'aprovada', 'pronta')}
    cands = [j for j in jovens if (j.get('idade') or 99) <= 21 and (j.get('cgj') or 0) >= 68 and j['id'] not in ja]
    if not cands:
        return None
    j = max(cands, key=lambda j: (j.get('cgj') or 0) + r.random() * 4)
    valor, f, por = valor_momento(j)
    oferta = int(round(valor * r.uniform(1.8, 3.0), -4))
    comp = r.choice(EUROPA)
    p = {'id': _id(m, 'p'), 'jogador': {k: j.get(k) for k in ('id', 'nome', 'pos', 'idade', 'cgj', 'stats')},
         'comprador': comp, 'comprador_id': None, 'estrangeiro': True, 'valor': oferta, 'valor_momento': valor,
         'momento': f, 'momento_por': por, 'status': 'consulta', 'data': d2s(hoje), 'avaliacao': 'muito acima',
         'prazo': d2s(hoje + dt.timedelta(days=PRAZO_RESPOSTA)), 'junior': bool(j.get('junior'))}
    m['propostas'].append(p)
    mercado_reacoes.reagir(state, 'proposta_europa', {**p['jogador'], 'momento': f, 'comprador': comp}, d2s(hoje), clube)
    _msg(engine, d2s(hoje), f'{comp} quer {j["nome"]}',
         f'O {comp} fez uma proposta muito acima do valor de mercado por {j["nome"]}, de {j.get("idade")} anos. '
         f'É a chance de uma grande venda, mas a torcida vai se dividir. Responda até {_dbr(p["prazo"])} na aba Elenco > Mercado.',
         clube)
    return p


def responder(state, prop_id, aprovar, hoje, clube, engine=None):
    m = _m(state)
    p = next((x for x in m['propostas'] if x['id'] == prop_id), None)
    if not p or p['status'] != 'consulta':
        raise ValueError('Essa proposta não está mais aguardando a sua resposta.')
    p['status'] = 'aprovada' if aprovar else 'recusada'
    p['respondida'] = d2s(hoje)
    jan = janela(state, hoje)
    ev = ('venda_europa' if aprovar else 'recusa_europa') if p.get('estrangeiro') else ('venda' if aprovar else 'recusa')
    mercado_reacoes.reagir(state, ev,
                           {**p['jogador'], 'momento': p.get('momento'), 'comprador': p['comprador']}, d2s(hoje), clube)
    if aprovar:
        quando = 'Ele se despede agora, com a janela aberta.' if jan['aberta'] else \
            f'A saída acontece quando a janela abrir ({_dbr(jan["abre"])}).'
        _msg(engine, d2s(hoje), f'Venda acertada: {p["jogador"]["nome"]}',
             f'Aceitamos a proposta do {p["comprador"]}. {quando}', clube)
        _gastar(m, p['comprador_id'], p['valor'], jan)
        if p['jogador']['id'] in (m.get('listados') or []):
            m['listados'].remove(p['jogador']['id'])
    return p


# ---------------------------------------------------------------- a cada save lido
def processar(state, engine, hoje, meu_tid, clube, elenco, orcamento=None, pool_tids=None, jovens=None,
              salario_livre=None, dinheiro=None, capacidade=None):
    """Resolve negociações, cria propostas, vence consultas e cumpre os negócios quando a janela abre."""
    if not hoje:
        return
    m = _m(state)
    jan = janela(state, hoje)
    orc = orcamento if orcamento is not None else 10 ** 12
    for n in m['negociacoes']:
        if n['status'] == 'negociando' and s2d(n['previsto']) <= hoje:
            _resolver_compra(state, m, n, hoje, meu_tid, orc, jan, engine, clube, salario_livre)
    _avisar_verba(m, orcamento, hoje, engine, clube, salario_livre, dinheiro, capacidade, elenco)
    for p in m['propostas']:
        if p['status'] == 'consulta' and s2d(p['prazo']) < hoje:
            p['status'], p['motivo'] = 'expirada', 'O técnico não respondeu a tempo; a diretoria recusou.'
    # propostas novas: perto da janela (até 21 dias antes) ou com ela aberta, no máximo uma checagem por semana
    ult = m.get('ult_semana')
    if (jan['aberta'] or (jan.get('dias_para_abrir') or 999) <= 21) and (not ult or (hoje - s2d(ult)).days >= 7):
        m['ult_semana'] = d2s(hoje)
        r = random.Random(_seed('prop', d2s(hoje), meu_tid))
        lst = bool(m.get('listados'))
        if r.random() < CHANCE_PROPOSTA_SEMANA * (2 if lst else 1):
            _nova_proposta(state, m, hoje, meu_tid, elenco, jan, r, engine, clube, pool_tids)
        if r.random() < CHANCE_EUROPA_SEMANA:
            _proposta_europa(state, m, hoje, jovens if jovens is not None else elenco, jan, r, engine, clube)
    # janela aberta: os negócios fechados ficam prontos para a troca de clube no save
    if jan['aberta']:
        for n in m['negociacoes']:
            if n['status'] == 'acertada':
                n['status'], n['janela'] = 'pronta', jan['chave']
        for p in m['propostas']:
            if p['status'] == 'aprovada':
                p['status'], p['janela'] = 'pronta', jan['chave']
    m['janela'] = jan


# ---------------------------------------------------------------- tela
def view(state, hoje, orcamento=None, salario_livre=None, dinheiro=None, capacidade=None, elenco=None):
    m = _m(state)
    jan = janela(state, hoje)
    neg = m['negociacoes']
    sem_custo = lambda n: {k: v for k, v in n.items() if k not in ('custo', 'salario', 'chance')}
    return {
        'janela': jan, 'gravar_no_save': GRAVAR_NO_SAVE, 'posicoes': [{'sigla': p, 'nome': NOME_POS[p]} for p in POSICOES],
        'relatorio': m['relatorios'][-1] if m['relatorios'] else None,
        'negociando': [sem_custo(n) for n in neg if n['status'] == 'negociando'][::-1],
        'chegadas': [sem_custo(n) for n in neg if n['status'] in ('acertada', 'pronta')][::-1],
        'encerradas': [sem_custo(n) for n in neg if n['status'] in ('fracassou', 'cancelada')][-8:][::-1],
        'consultas': [p for p in m['propostas'] if p['status'] == 'consulta'][::-1],
        'saidas': [p for p in m['propostas'] if p['status'] in ('aprovada', 'pronta')][::-1],
        'propostas_passadas': [p for p in m['propostas'] if p['status'] in ('recusada', 'expirada')][-6:][::-1],
        'prioridades': m.get('prioridades') or [], 'listados': m.get('listados') or [],
        'busca': m.get('busca'), 'observados': (m.get('observados') or [])[::-1],
        'plano_verba': plano_verba(m, orcamento, salario_livre, dinheiro, capacidade, elenco),
    }
