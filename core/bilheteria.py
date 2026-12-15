"""Bilheteria e sócio-torcedor nos jogos em casa (efeito dentro do app).

O jogo continua pagando a bilheteria dele. O app soma ou desconta a diferença da faixa de preço escolhida em
relação à faixa Padrão (crédito ou débito no orçamento) e mexe no humor da torcida pelo resultado.
REGRA: na vitória o humor SEMPRE sobe (> 0), qualquer que seja o preço.
Sócios: a quantidade sobe com vitórias, clássicos vencidos e liderança, e cai com derrotas seguidas.
"""
import random

COTACAO = 6.0          # R$ por euro (cotação do jogo; GOGOSZ Ultimate: R$ = € x 6, conferido na Gestão Financeira)
FAIXAS = {
    'popular': {'nome': 'Popular', 'preco': 35, 'ocup': (0.85, 1.00), 'humor': (4, 2, 0)},
    'padrao': {'nome': 'Padrão', 'preco': 65, 'ocup': (0.65, 0.85), 'humor': (3, 0, -2)},
    'grande': {'nome': 'Jogo grande', 'preco': 110, 'ocup': (0.50, 0.80), 'humor': (2, -2, -5)},
    'premium': {'nome': 'Premium / final', 'preco': 160, 'ocup': (0.35, 0.75), 'humor': (1, -4, -8)},
}
CAPACIDADE_PADRAO = 40_000


def _cfg(st):
    b = st.setdefault('bilheteria', {})
    b.setdefault('socios', 0)
    b.setdefault('escolhas', {})
    b.setdefault('jogos', [])
    b.setdefault('capacidade', CAPACIDADE_PADRAO)
    return b


CAPACIDADES = {'palmeiras': 43_713, 'corinthians': 47_605, 'sao paulo': 66_795, 'santos': 16_068, 'flamengo': 78_838,
               'fluminense': 78_838, 'vasco': 21_880, 'botafogo': 44_661, 'atletico mineiro': 46_000, 'cruzeiro': 61_846,
               'gremio': 55_662, 'internacional': 50_128, 'bahia': 47_907, 'fortaleza': 63_903, 'athletico': 42_372}


def definir_capacidade(st, clube_nome):
    from . import cidades
    n = cidades._norm(clube_nome)
    for k, v in CAPACIDADES.items():
        if k in n:
            _cfg(st)['capacidade'] = v
            return v
    return _cfg(st)['capacidade']


def iniciar_socios(st, rec_socios_euros):
    """Estimativa inicial de sócios pela receita de sócios do save (mensalidade média de R$ 60)."""
    b = _cfg(st)
    if not b['socios'] and rec_socios_euros:
        b['socios'] = int(max(5_000, min(180_000, rec_socios_euros * COTACAO / 12 / 60)))
    return b['socios']


# 4.28: campanhas de sócio e receita mensal da diferença de sócios (em relação ao começo do acompanhamento)
MENSALIDADE_RS = 60
CAMPANHAS = {
    'desconto': {'nome': 'Mensalidade com desconto (3 meses)', 'custo': 250_000, 'imediato': 0.03, 'por_jogo': 0.004,
                 'dias': 90, 'texto': 'Muita adesão, mas parte cancela quando o desconto acaba.'},
    'experiencia': {'nome': 'Experiências exclusivas (treino aberto, visita ao vestiário)', 'custo': 600_000,
                    'imediato': 0.05, 'por_jogo': 0.006, 'dias': 120, 'texto': 'Fideliza: quem entra fica.'},
    'ingresso': {'nome': 'Prioridade em clássicos e finais', 'custo': 400_000, 'imediato': 0.04, 'por_jogo': 0.005,
                 'dias': 120, 'texto': 'Sobe muito perto de jogo grande.'},
}


def campanha(st, tipo, hoje_s):
    """Começa uma campanha de sócios: custo sai do orçamento de transferências (débito do app)."""
    b = _cfg(st)
    if tipo not in CAMPANHAS:
        raise ValueError('Campanha desconhecida.')
    atual = b.get('campanha')
    if atual and atual.get('fim', '') >= hoje_s:
        raise ValueError('Já tem uma campanha de sócios no ar.')
    c = CAMPANHAS[tipo]
    import datetime as _dt
    fim = (_dt.date.fromisoformat(hoje_s) + _dt.timedelta(days=c['dias'])).isoformat()
    antes = b['socios']
    b['socios'] = int(b['socios'] * (1 + c['imediato']))
    b['campanha'] = {'tipo': tipo, 'nome': c['nome'], 'inicio': hoje_s, 'fim': fim, 'antes': antes}
    st.setdefault('debitos', []).append({'data': hoje_s, 'valor': c['custo'], 'status': 'pendente',
                                         'motivo': f"campanha de sócios: {c['nome']}", 'origem': 'socios'})
    return b['campanha']


def receita_mensal(st, hoje_s):
    """Uma vez por mês: a diferença de sócios para o começo vira receita (ou perda) no orçamento."""
    b = _cfg(st)
    if not b['socios']:
        return None
    b.setdefault('socios_base', b['socios'])
    mes = hoje_s[:7]
    if b.get('ult_mes') == mes:
        return None
    primeiro = b.get('ult_mes') is None
    b['ult_mes'] = mes
    hist = b.setdefault('socios_hist', [])
    hist.append([hoje_s, b['socios']])
    del hist[:-36]
    if primeiro:
        return None
    dif = b['socios'] - b['socios_base']
    v = int(round(dif * MENSALIDADE_RS / COTACAO, -3))
    if abs(v) < 1000:
        return None
    st.setdefault('debitos', []).append({'data': hoje_s, 'valor': -v, 'status': 'pendente', 'origem': 'socios',
                                         'motivo': f"sócios: {dif:+,} em relação ao começo ({mes})".replace(',', '.')})
    return v


def publico(st, faixa, crise, forma_boa, humor=None):
    """Público do jogo em casa: faixa de preço, fase (crise/boa forma) e, 4.40, o humor da torcida (0-100;
    60 = neutro, cada 10 pontos ≈ 2,5% do estádio)."""
    b = _cfg(st)
    lo, hi = FAIXAS[faixa]['ocup']
    o = (lo + hi) / 2 + (0.08 if forma_boa else 0)
    if humor is not None:
        o += (humor - 60) / 400
    if crise and faixa in ('grande', 'premium'):
        o -= 0.25
    piso = min(0.70, b['socios'] / max(1, b['capacidade']))
    o = max(piso, min(1.0, o))
    return int(b['capacidade'] * o)


def processar(st, partidas, team_id, hoje_s, rivais_ids=()):
    """Jogos em casa já disputados que ainda não foram contabilizados. Devolve os lançamentos feitos."""
    b = _cfg(st)
    feitos = []
    vistos = {j['data'] for j in b['jogos']}
    meus = sorted([p for p in partidas if team_id in (p['mandante'], p['visitante'])], key=lambda p: p['data'])
    for i, p in enumerate(meus):
        if p['data'] in vistos or p['data'] < b.get('desde', hoje_s):
            continue
        casa = p['mandante'] == team_id
        gp, gc = (p['gols_mandante'], p['gols_visitante']) if casa else (p['gols_visitante'], p['gols_mandante'])
        res = 'V' if gp > gc else 'D' if gp < gc else 'E'
        antes = [x for x in meus[:i]][-3:]
        crise = len(antes) == 3 and all(
            ((x['gols_mandante'] < x['gols_visitante']) if x['mandante'] == team_id else
             (x['gols_visitante'] < x['gols_mandante'])) for x in antes)
        rival = (p['visitante'] if casa else p['mandante']) in set(rivais_ids or [])
        # sócios: todo jogo conta
        r = random.Random(f'socios|{p["data"]}')
        camp = b.get('campanha') or {}
        if camp and camp.get('inicio', '') <= p['data'] <= camp.get('fim', ''):
            extra = CAMPANHAS[camp['tipo']]['por_jogo'] * (2 if camp['tipo'] == 'ingresso' and rival else 1)
            b['socios'] = int(b['socios'] * (1 + extra))
        if res == 'V':
            b['socios'] = int(b['socios'] * (1 + (0.012 if rival else 0.005) + r.random() * 0.003))
        elif res == 'D':
            b['socios'] = int(b['socios'] * (1 - (0.010 if crise else 0.004)))
        reg = {'data': p['data'], 'casa': casa, 'resultado': res, 'placar': f'{gp} x {gc}'}
        if casa:
            fx = b['escolhas'].pop(p['data'], 'padrao')
            F = FAIXAS[fx]
            tor = (st.get('mundo') or {}).get('torcida', 62)
            pub = publico(st, fx, crise, res == 'V', tor)
            h = F['humor'][0 if res == 'V' else 1 if res == 'E' else 2]
            if res == 'V':
                h = max(1, h)            # regra: vitória sempre sobe o humor
            if res == 'D' and fx == 'popular' and gc - gp >= 3:
                h = -1
            # diferença para o que o PES já paga (faixa padrão, torcida neutra, sem crise/boa fase): (preço x público)
            # - (preço padrão x público de referência), em euros. 4.40: torcida em alta enche e rende mais.
            pub_pad = publico(st, 'padrao', False, False, 60)
            dif_rs = F['preco'] * pub - FAIXAS['padrao']['preco'] * pub_pad
            dif = int(round(dif_rs / COTACAO / 1000)) * 1000
            m = st.setdefault('mundo', {})
            m['torcida'] = int(max(0, min(100, m.get('torcida', 62) + h)))
            if dif:
                st.setdefault('debitos', []).append({'data': hoje_s, 'valor': -dif, 'status': 'pendente',
                                                     'motivo': f"bilheteria {F['nome'].lower()} ({p['data']})",
                                                     'origem': 'bilheteria'})
            reg.update(faixa=fx, publico=pub, humor=h, torcida=tor, diferenca=dif, renda_rs=F['preco'] * pub)
            feitos.append(reg)
        b['jogos'].append(reg)
    b['jogos'] = b['jogos'][-60:]
    return feitos


def escolher(st, data, faixa):
    if faixa not in FAIXAS:
        raise ValueError('Faixa de preço inválida.')
    _cfg(st)['escolhas'][data] = faixa


def view(st, prox, team_id):
    b = _cfg(st)
    casa = bool(prox) and int(prox['m']) == int(team_id)
    sim = {}
    tor = (st.get('mundo') or {}).get('torcida', 62)
    if casa:
        for k in FAIXAS:
            pub = publico(st, k, False, False, tor)
            sim[k] = {'publico': pub, 'renda_rs': FAIXAS[k]['preco'] * pub}
    return {'socios': b['socios'], 'socios_base': b.get('socios_base'), 'socios_hist': b.get('socios_hist', [])[-12:],
            'campanha': b.get('campanha'), 'campanhas': CAMPANHAS, 'mensalidade_rs': MENSALIDADE_RS,
            'capacidade': b['capacidade'], 'faixas': FAIXAS, 'simulacao': sim, 'torcida': tor,
            'escolha': b['escolhas'].get(prox['data'], 'padrao') if casa else None, 'em_casa': casa,
            'jogos': [j for j in reversed(b['jogos']) if j.get('casa')][:10]}
