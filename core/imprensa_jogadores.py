"""Imprensa e torcida avaliando os jogadores depois de cada jogo (4.20.0).

As notas da súmula viram manchete: o melhor em campo é elogiado (moral sobe), quem foi mal vira alvo
(moral cai), três críticas no mês viram pressão, e uma boa sequência deixa o jogador "em alta". O ídolo da
torcida é defendido nas redes e não sente a crítica. Tudo passa por gestao.moral_ajuste, então chega ao
jogo como seta de condição (rendimento de verdade) pela sincronização do app."""
import random, datetime as dt
from .sim import d2s, s2d, _seed
from .gestao import moral_ajuste
from .textos import FONTES

NOTA_CRAQUE = 7.0
NOTA_RUIM = 5.0
JANELA_DIAS = 10          # só jogos recentes geram manchete (na primeira leitura não refaz a temporada)

ELOGIO = ['{nome} é eleito o melhor em campo: nota {nota}', 'Imprensa exalta {nome} depois de atuação de gala',
          '{nome} brilha e ganha as manchetes do dia', 'Nota {nota}: {nome} carrega o time e é o nome do jogo']
CRITICA = ['{nome} vai mal e vira alvo de críticas: nota {nota}', 'Atuação apagada de {nome} irrita comentaristas',
           'Imprensa cobra {nome} depois de jogo fraco', '{nome} recebe a pior nota do time e é criticado']
PRESSAO = ['Pressão sobre {nome}: {n} críticas no último mês', '{nome} vive fase ruim e a cobrança aumenta',
           'Torcida e imprensa pegam no pé de {nome}']
ALTA = ['{nome} em alta: {n} grandes atuações seguidas', 'Fase iluminada: {nome} vira destaque da temporada',
        '{nome} empilha boas notas e já é pedido na seleção']
DEFESA = ['Torcida sai em defesa de {nome} depois das críticas', 'Ídolo da torcida, {nome} ganha apoio nas redes']


def _st(state):
    s = state.setdefault('imprensa_jog', {})
    s.setdefault('vistos', [])
    s.setdefault('hist', [])          # {'nome', 'data', 'tipo': 'elogio'|'critica'}
    return s


def _noticia(state, data, titulo, r, destaque=False, jogador=None, bom=True):
    m = state.setdefault('mundo', {}).setdefault('noticias', [])
    m.append({'data': data, 'titulo': titulo, 'tipo': 'jog_elogio' if bom else 'jog_critica', 'jogador': jogador,
              'fonte': r.choice(FONTES), 'destaque': destaque, 'pela_nota': True})
    state['mundo']['noticias'] = m[-200:]


def processar(state, partidas, meu_tid, elenco, hoje, idolo=None):
    """partidas = sumulas.partidas(save). Devolve a lista de efeitos aplicados (para o log)."""
    if not hoje:
        return []
    s = _st(state)
    vistos = set(s['vistos'])
    nomes = {j['id']: j['nome'] for j in elenco}
    feitos = []
    for p in sorted(partidas or [], key=lambda x: x.get('data') or ''):
        if meu_tid not in (p.get('mandante'), p.get('visitante')) or not p.get('data'):
            continue
        chave = f"{p['data']}-{p['mandante']}-{p['visitante']}"
        if chave in vistos:
            continue
        try:
            dia = s2d(p['data'])
        except Exception:
            continue
        if dia > hoje:
            continue
        vistos.add(chave)
        if (hoje - dia).days > JANELA_DIAS:
            continue
        meus = p['escalacao_mandante'] if p['mandante'] == meu_tid else p['escalacao_visitante']
        jogou = [x for x in meus if x.get('nota') is not None and (x.get('min') or 0) >= 30 and x['id'] in nomes]
        if not jogou:
            continue
        r = random.Random(_seed('imp', chave))
        ds = p['data']
        melhor = max(jogou, key=lambda x: (x['nota'], x.get('gols') or 0))
        if melhor['nota'] >= NOTA_CRAQUE:
            nome = nomes[melhor['id']]
            moral_ajuste(state, nome, 1, ds, 'elogiado pela imprensa', 7)
            _noticia(state, ds, r.choice(ELOGIO).format(nome=nome, nota=f"{melhor['nota']:.1f}".replace('.', ',')), r, jogador=nome)
            s['hist'].append({'nome': nome, 'data': ds, 'tipo': 'elogio'})
            feitos.append(('elogio', nome))
        piores = [x for x in jogou if x.get('titular') and x['nota'] <= NOTA_RUIM and x['id'] != melhor['id']]
        if piores:
            x = min(piores, key=lambda y: y['nota'])
            nome = nomes[x['id']]
            _noticia(state, ds, r.choice(CRITICA).format(nome=nome, nota=f"{x['nota']:.1f}".replace('.', ',')), r, jogador=nome, bom=False)
            s['hist'].append({'nome': nome, 'data': ds, 'tipo': 'critica'})
            if idolo and nome == idolo:
                _noticia(state, ds, r.choice(DEFESA).format(nome=nome), r, jogador=nome)
                feitos.append(('defendido', nome))
            else:
                moral_ajuste(state, nome, -1, ds, 'criticado pela imprensa', 7)
                feitos.append(('critica', nome))
                ult = [h for h in s['hist'] if h['nome'] == nome and h['tipo'] == 'critica'
                       and (dia - s2d(h['data'])).days <= 30]
                if len(ult) == 3:
                    moral_ajuste(state, nome, -1, ds, 'pressão da imprensa e da torcida', 14)
                    _noticia(state, ds, r.choice(PRESSAO).format(nome=nome, n=len(ult)), r, destaque=True, jogador=nome, bom=False)
                    feitos.append(('pressao', nome))
        # sequência de boas notas (3 jogos seguidos com nota de craque)
        for x in jogou:
            nome = nomes[x['id']]
            if x['nota'] < NOTA_CRAQUE:
                continue
            seq = s.setdefault('seq', {})
            seq[nome] = seq.get(nome, 0) + 1
            if seq[nome] == 3:
                moral_ajuste(state, nome, 1, ds, 'em alta com a imprensa', 14)
                _noticia(state, ds, r.choice(ALTA).format(nome=nome, n=3), r, destaque=True, jogador=nome)
                feitos.append(('alta', nome))
        for x in jogou:
            if x['nota'] < NOTA_CRAQUE:
                s.setdefault('seq', {})[nomes[x['id']]] = 0
    s['vistos'] = sorted(vistos)[-200:]
    s['hist'] = s['hist'][-120:]
    return feitos


def resumo(state, hoje, nome):
    """Como a imprensa trata o jogador nos últimos 30 dias (para a ficha do elenco)."""
    h = [x for x in (state.get('imprensa_jog') or {}).get('hist', [])
         if x['nome'] == nome and hoje and (hoje - s2d(x['data'])).days <= 30]
    e, c = sum(1 for x in h if x['tipo'] == 'elogio'), sum(1 for x in h if x['tipo'] == 'critica')
    return {'elogios': e, 'criticas': c} if h else None
