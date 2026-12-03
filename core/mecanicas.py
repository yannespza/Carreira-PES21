"""4.26: mecânicas novas (nenhuma grava jogador no save; dinheiro entra pelo caminho normal dos débitos do app).

- Clube formador: jogador formado na base do clube vendido entre OUTROS dois clubes rende 5% do valor (como a
  regra de solidariedade da FIFA). Formados = juniores que passaram pela base do clube enquanto o app acompanhava.
- Revenda: ao aprovar uma venda você pode pedir 20% de uma venda futura (o comprador paga 8% a menos agora).
  Quando o jogador for vendido de novo no jogo, o dinheiro entra.
- Empresário: contrato com menos de 12 meses faz o empresário cobrar renovação; com menos de 4 meses ele ameaça sair
  de graça (moral cai e vira notícia).
- Semana de clássico: o clássico vira assunto na semana; vitória rende bônus da diretoria, derrota pesa mais.
"""
import random
from .sim import d2s, s2d, _seed

PCT_FORMADOR = 0.05
PCT_REVENDA = 0.20
DESCONTO_REVENDA = 0.08
FONTES = ['ge.globo', 'Lance!', 'ESPN', 'UOL Esporte', 'Setorista']


def _mc(state):
    m = state.setdefault('mecanicas', {})
    m.setdefault('formados', [])       # ids de jogadores formados no clube
    m.setdefault('revendas', {})       # id -> {'pct', 'clube_id', 'clube', 'nome', 'desde', 'status'}
    m.setdefault('recebidos', [])      # dinheiro que já entrou (formador/revenda)
    m.setdefault('empresario', {})     # id -> {'fase', 'data'}
    return m


def _eur(v):
    return f'€ {v / 1e6:.1f} mi'.replace('.', ',') if v >= 1e6 else f'€ {v / 1e3:.0f} mil'


def _noticia(state, data, titulo, tipo, r, destaque=False, **extra):
    ns = state.setdefault('mundo', {}).setdefault('noticias', [])
    ns.append({'data': data, 'titulo': titulo, 'tipo': tipo, 'fonte': r.choice(FONTES), 'destaque': destaque, **extra})
    state['mundo']['noticias'] = ns[-200:]


# ---------------------------------------------------------------- clube formador
def registrar_formados(state, juniores, base_decisoes=None):
    """Todo júnior que aparece na base do clube vira 'formado aqui' (fica guardado mesmo depois de sair)."""
    m = _mc(state)
    ja = set(m['formados'])
    for j in juniores or []:
        if j.get('id') and j['id'] not in ja:
            m['formados'].append(j['id'])
            ja.add(j['id'])
    for b in (base_decisoes or {}).values():
        if b.get('id') and b['id'] not in ja:
            m['formados'].append(b['id'])
            ja.add(b['id'])
    m['formados'] = m['formados'][-3000:]


def dinheiro_de_vendas(state, novos_hist, meu_tid, nome_jog, nome_clube, hoje, receber, msg):
    """novos_hist: transferências novas do save (savedata.historico_transferencias). Paga formador e revenda;
    registra as vendas do próprio clube (para a cláusula de revenda)."""
    m = _mc(state)
    formados = set(m['formados'])
    pend = {int(k): v for k, v in ((state.get('mercado') or {}).get('revenda_pedida') or {}).items()}
    feitos = []
    for t in novos_hist or []:
        pid, de, para, valor = t['id'], t.get('de'), t.get('para'), t.get('valor') or 0
        data = t.get('data') or hoje
        nome = nome_jog(pid)
        r = random.Random(_seed('mec', pid, data))
        # 1) venda do nosso clube com cláusula combinada no app
        if de == meu_tid and para is not None and pid in pend:
            m['revendas'][str(pid)] = {'pct': pend[pid], 'clube_id': para, 'clube': nome_clube(para), 'nome': nome,
                                       'desde': data, 'status': 'ativa'}
            continue
        # 2) revenda: o clube que comprou de nós vendeu de novo
        rv = m['revendas'].get(str(pid))
        if rv and rv['status'] == 'ativa' and de == rv['clube_id'] and para not in (None, meu_tid) and valor > 0:
            v = int(round(valor * rv['pct'], -3))
            rv.update(status='paga', paga_em=data, valor_venda=valor, recebido=v)
            receber(v, f"revenda de {nome} ({int(rv['pct'] * 100)}% da venda ao {nome_clube(para)})")
            m['recebidos'].append({'tipo': 'revenda', 'nome': nome, 'valor': v, 'data': data})
            msg('Diretor de futebol', f'Cláusula de revenda: {nome}',
                f"O {rv['clube']} vendeu {nome} ao {nome_clube(para)} por {_eur(valor)}. Pela cláusula que combinamos, "
                f"recebemos {_eur(v)}. O dinheiro já está no orçamento de transferências.")
            _noticia(state, data, f"Venda de {nome} rende {_eur(v)} ao clube pela cláusula de revenda", 'transferencia', r)
            feitos.append(('revenda', nome, v))
            continue
        # 3) formador: jogador da nossa base vendido entre outros clubes
        if pid in formados and valor > 0 and meu_tid not in (de, para) and de is not None and para is not None:
            v = int(round(valor * PCT_FORMADOR, -3))
            if v < 10_000:
                continue
            receber(v, f"mecanismo de solidariedade: {nome} ({nome_clube(de)} → {nome_clube(para)})")
            m['recebidos'].append({'tipo': 'formador', 'nome': nome, 'valor': v, 'data': data})
            msg('Diretor de futebol', f'Clube formador: {nome}',
                f"{nome}, formado na nossa base, foi vendido pelo {nome_clube(de)} ao {nome_clube(para)} por {_eur(valor)}. "
                f"Como clube formador recebemos {int(PCT_FORMADOR * 100)}%: {_eur(v)}.")
            _noticia(state, data, f"Cria da base, {nome} rende {_eur(v)} ao clube formador na venda ao {nome_clube(para)}",
                     'transferencia', r)
            feitos.append(('formador', nome, v))
    m['recebidos'] = m['recebidos'][-60:]
    return feitos


def pedir_revenda(state, prop):
    """Aprovar com cláusula: o comprador paga 8% a menos agora e nos deve 20% da próxima venda."""
    mk = state.setdefault('mercado', {})
    ped = mk.setdefault('revenda_pedida', {})
    ped[str(prop['jogador']['id'])] = PCT_REVENDA
    prop['valor'] = int(round(prop['valor'] * (1 - DESCONTO_REVENDA), -4))
    prop['revenda'] = PCT_REVENDA


# ---------------------------------------------------------------- empresário
def empresario(state, elenco, hoje, msg, clube, mexer_moral):
    """Uma vez por semana. Contrato < 12 meses: o empresário cobra; < 4 meses sem renovação: ameaça e moral cai."""
    if not hoje:
        return []
    m = _mc(state)
    if m.get('emp_ult') and (hoje - s2d(m['emp_ult'])).days < 7:
        return []
    m['emp_ult'] = d2s(hoje)
    renov = {r['id'] for r in ((state.get('elenco_gestao') or {}).get('renovacoes') or [])
             if r.get('status') in ('pendente', 'renovado', 'pronta')}
    cgjs = sorted(j.get('cgj') or 0 for j in elenco or [] if j.get('cgj'))
    if not cgjs:
        return []
    corte = cgjs[len(cgjs) // 2]
    feitos = []
    for j in sorted(elenco or [], key=lambda x: -(x.get('cgj') or 0)):
        fim = j.get('contrato_ate')
        if not fim or (j.get('cgj') or 0) < corte or j['id'] in renov:
            continue
        try:
            dias = (s2d(fim) - hoje).days
        except ValueError:
            continue
        e = m['empresario'].get(str(j['id'])) or {}
        if e.get('fim') != fim:
            e = {'fim': fim}
        ds = d2s(hoje)
        r = random.Random(_seed('emp', j['id'], ds))
        if 120 < dias <= 365 and not e.get('cobrou'):
            e['cobrou'] = ds
            msg('Empresário de ' + j['nome'], f"Renovação de {j['nome']}",
                f"Professor, represento o {j['nome']}. O contrato dele acaba em {s2d(fim).strftime('%m/%Y')} e já tem "
                f"clube perguntando. Queremos sentar para renovar. Se interessar, indique a renovação ao diretor "
                f"(Elenco > Gestão).")
            feitos.append(('cobrou', j['nome']))
        elif 0 < dias <= 120 and not e.get('ameacou'):
            e['ameacou'] = ds
            mexer_moral(j['nome'], -1, ds, 'contrato acabando sem renovação', 30)
            msg('Empresário de ' + j['nome'], f"{j['nome']} pode sair de graça",
                f"Sem proposta de renovação, o {j['nome']} vai ouvir outros clubes. Faltam {dias} dias para o fim do "
                f"contrato. Ainda dá tempo: indique a renovação ao diretor.")
            _noticia(state, ds, r.choice([f"Empresário de {j['nome']} abre conversas com outros clubes",
                                          f"Sem renovação, {j['nome']} pode deixar o {clube} de graça"]),
                     'bastidores', r, jogador=j['nome'])
            feitos.append(('ameacou', j['nome']))
        m['empresario'][str(j['id'])] = e
    return feitos


# ---------------------------------------------------------------- clássico
def semana_classico(state, proximo, rivais_ids, meu_tid, hoje, nome_adv, nome_classico, clube):
    """Até 7 dias antes de um clássico: a semana vira assunto (notícia e posts) e o público sobe."""
    if not proximo or not hoje:
        return None
    adv = proximo['v'] if proximo['m'] == meu_tid else proximo['m']
    if adv not in set(rivais_ids or ()):
        return None
    try:
        dias = (s2d(proximo['data']) - hoje).days
    except (ValueError, KeyError):
        return None
    if not 0 <= dias <= 7:
        return None
    m = _mc(state)
    chave = f"{proximo['data']}|{adv}"
    if m.get('classico_semana', {}).get('chave') == chave:
        return m['classico_semana']
    r = random.Random(_seed('cls', chave))
    ds = d2s(hoje)
    _noticia(state, ds, r.choice([f"Semana de {nome_classico}: cidade dividida para {clube} x {nome_adv}",
                                  f"Clima de {nome_classico}: ingressos esgotando e provocações nas redes",
                                  f"{nome_classico} mexe com a semana e a diretoria promete prêmio pela vitória"]),
             'classico_semana', r, destaque=True)
    posts = state.setdefault('mundo', {}).setdefault('posts', [])
    for t in r.sample([f"Semana de {nome_classico}! Não existe outro assunto 🔥", f"Quero ver ganhar do {nome_adv} no domingo!",
                       f"Clássico é clássico. Perder pro {nome_adv} não dá", f"Já comprei meu ingresso pro {nome_classico} 🎟️"], 2):
        posts.append({'data': ds, 'autor': '@torcida_' + clube.lower().replace(' ', '')[:12], 'texto': t, 'humor': 'classico',
                      'curtidas': r.randint(80, 4000), 'reposts': r.randint(5, 600), 'respostas': []})
    state['mundo']['posts'] = posts[-300:]
    m['classico_semana'] = {'chave': chave, 'adv': adv, 'data': proximo['data'], 'nome': nome_classico}
    return m['classico_semana']


def bonus_classico(state, partidas_novas, rivais_ids, meu_tid, receber, msg, nome_adv, orcamento):
    """Depois do clássico: vitória rende bônus da diretoria (1,5% do orçamento de transferências, entre € 200 mil e
    € 3 mi)."""
    rv = set(rivais_ids or ())
    m = _mc(state)
    pagos = set(m.setdefault('classicos_pagos', []))
    feitos = []
    for p in partidas_novas or []:
        if meu_tid not in (p.get('mandante'), p.get('visitante')):
            continue
        adv = p['visitante'] if p['mandante'] == meu_tid else p['mandante']
        if adv not in rv or p.get('res') != 'V' or p.get('chave') in pagos:
            continue
        v = int(round(max(200_000, min(3_000_000, (orcamento or 0) * 0.015)), -4))
        receber(v, f"bônus da diretoria pela vitória no clássico contra o {nome_adv(adv)}")
        msg('Presidente', 'Prêmio pelo clássico',
            f"Vitória no clássico contra o {nome_adv(adv)}! A diretoria liberou {_eur(v)} de prêmio no orçamento.")
        m['classicos_pagos'].append(p.get('chave'))
        feitos.append(v)
    m['classicos_pagos'] = m['classicos_pagos'][-40:]
    return feitos


def view(state):
    m = _mc(state)
    return {'revendas': [{'id': int(k), **v} for k, v in m['revendas'].items()][-20:],
            'recebidos': m['recebidos'][-12:][::-1], 'formados': len(m['formados']),
            'classico_semana': m.get('classico_semana')}


# ---------------------------------------------------------------- 4.30: ambiente da partida (força no PES)
def forca_nossa(state, proximo, meu_tid, rivais_ids, sugestao_dossie=()):
    """Ajuste no 'impulso' do nosso time na partida (mesmo lugar do Dynamic_Difficulty), de -1 a +2:
    estádio pulsando em casa, clássico em casa lotado, vestiário rachado e o plano tático certo do dossiê."""
    if not proximo:
        return 0, []
    casa = int(proximo['m']) == int(meu_tid)
    adv = proximo['v'] if casa else proximo['m']
    tor = (state.get('mundo') or {}).get('torcida', 60)
    clima = ((state.get('gestao') or {}).get('vestiario') or {}).get('clima', 65)
    f, mot = 0, []
    if casa and tor >= 85:
        f += 1; mot.append(f'estádio pulsando (torcida {tor}/100)')
    elif casa and adv in set(rivais_ids or ()) and tor >= 60:
        f += 1; mot.append('clássico em casa com o estádio cheio')
    if clima < 30:
        f -= 1; mot.append(f'vestiário rachado (clima {clima}/100)')
    esc = next((c for c in ((state.get('dossie') or {}).get('cartas_escolhidas') or [])
                if c.get('data') == proximo.get('data') and not c.get('resultado')), None)
    if esc and esc.get('carta') in set(sugestao_dossie or ()):
        f += 1; mot.append('plano tático certo para esse adversário')
    return max(-1, min(2, f)), mot
