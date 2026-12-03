"""4.25: o mundo da carreira visto pela tabela de TODOS os jogadores (jogo aberto) e pelo histórico de
transferências do save.

- Mercado do mundo: transferências entre outros clubes viram notícia (no save: com valor; com o jogo aberto: assim
  que o jogador aparece no clube novo).
- Desfalques do adversário: lesionados, em baixa (seta) e cansados do próximo adversário, direto do jogo.
- Contratos vencendo: quem fica livre até o fim da temporada (oportunidade de pré-contrato).
- Vitrine: jogadores que os clubes acabaram de colocar à venda no jogo.
- Patrimônio do elenco e folha salarial real.
Nada aqui grava no save.
"""
import datetime as dt
import random

FONTES = ['ge.globo', 'ESPN', 'Lance!', 'UOL Esporte', 'TNT Sports', 'Olé', 'Marca', 'Fabrizio Romano']
SETA_TXT = {0: 'em péssima fase', 1: 'em baixa', 2: 'normal', 3: 'em alta', 4: 'voando'}


def _mv(state):
    m = state.setdefault('mundo_vivo', {})
    m.setdefault('vistos', [])          # transferências do save já noticiadas (id|data|destino)
    m.setdefault('feed', [])            # últimas movimentações (para a aba Mercado)
    m.setdefault('listados', [])        # ids já vistos na lista de transferências do jogo
    return m


def _eur(v):
    return f'€ {v / 1e6:.1f} mi'.replace('.', ',') if v >= 1e6 else f'€ {v / 1e3:.0f} mil'


def _noticia(state, data, titulo, tipo, r, destaque=False, **extra):
    ns = state.setdefault('mundo', {}).setdefault('noticias', [])
    ns.append({'data': data, 'titulo': titulo, 'tipo': tipo, 'fonte': r.choice(FONTES), 'destaque': destaque, **extra})
    state['mundo']['noticias'] = ns[-200:]


def _relevante(j, valor, de, para, ctx):
    """Notícia só do que interessa: jogador bom, negócio grande ou clubes do mesmo país do técnico."""
    cgj = (j or {}).get('cgj') or 0
    if ctx['meu_tid'] in (de, para):
        return False                     # o nosso clube já tem as próprias notícias
    if valor >= 4_000_000 or cgj >= 80:
        return True
    pais = ctx['pais_de']
    return (cgj >= 72 or valor >= 1_000_000) and (pais(de) == ctx['meu_pais'] or pais(para) == ctx['meu_pais'])


def transferencias_save(state, hist, info, nome_clube, ctx, hoje):
    """hist = savedata.historico_transferencias(save). Na primeira leitura só registra (não inunda o jornal)."""
    m = _mv(state)
    vistos = set(m['vistos'])
    primeira = not m.get('hist_ok')
    novos = []
    for t in sorted(hist or [], key=lambda x: x.get('data') or ''):
        k = f"{t['id']}|{t.get('data')}|{t.get('para')}"
        if k in vistos:
            continue
        vistos.add(k)
        m['vistos'].append(k)
        if not primeira:
            novos.append(t)
    m['hist_ok'] = True
    m['vistos'] = m['vistos'][-800:]
    feitos = []
    for t in novos:
        j = info(t['id']) or {}
        if not _relevante(j, t.get('valor') or 0, t.get('de'), t.get('para'), ctx):
            continue
        feitos.append(_registrar(state, t['id'], j, t.get('de'), t.get('para'), t.get('valor') or 0,
                                 t.get('data') or hoje, nome_clube, 'save'))
    return feitos, novos


def transferencias_vivo(state, antes, agora, info, nome_clube, ctx, hoje):
    """antes/agora: {id: time_id} de duas leituras da tabela do jogo aberto."""
    m = _mv(state)
    recentes = {f['id'] for f in m['feed'][-120:]}
    feitos = []
    for pid, tid in agora.items():
        de = antes.get(pid, 'x')
        if de == 'x' or de == tid or pid in recentes:
            continue
        j = info(pid) or {}
        if not _relevante(j, 0, de, tid, ctx):
            continue
        feitos.append(_registrar(state, pid, j, de, tid, 0, hoje, nome_clube, 'jogo'))
        if len(feitos) >= 12:
            break
    return feitos


def _registrar(state, pid, j, de, para, valor, data, nome_clube, fonte):
    m = _mv(state)
    nome = j.get('nome') or f'Jogador {pid}'
    cd, cp = (nome_clube(de) if de is not None else 'sem clube'), (nome_clube(para) if para is not None else None)
    r = random.Random(f'mv|{pid}|{data}|{para}')
    if para is None:
        tit = r.choice([f'{nome} deixa o {cd} e está livre no mercado', f'Fim da linha: {nome} sai do {cd}'])
    elif de is None:
        tit = r.choice([f'{cp} anuncia {nome}, que estava sem clube', f'Livre no mercado, {nome} acerta com o {cp}'])
    elif valor:
        tit = r.choice([f'{cp} fecha com {nome}, do {cd}, por {_eur(valor)}',
                        f'Negócio fechado: {nome} troca o {cd} pelo {cp} ({_eur(valor)})',
                        f'Here we go! {nome} é do {cp}; {cd} recebe {_eur(valor)}'])
    else:
        tit = r.choice([f'{nome} já treina no {cp} depois de deixar o {cd}', f'{cp} oficializa {nome}, que estava no {cd}'])
    grande = valor >= 15_000_000 or (j.get('cgj') or 0) >= 85
    _noticia(state, data, tit, 'mundo_transf', r, destaque=grande, jogador=nome)
    item = {'id': pid, 'nome': nome, 'de': cd, 'para': cp or 'sem clube', 'valor': valor, 'data': data,
            'cgj': j.get('cgj'), 'idade': j.get('idade'), 'fonte': fonte}
    m['feed'].append(item)
    m['feed'] = m['feed'][-150:]
    return item


def vitrine(state, todos, info, nome_clube, ctx, hoje, observados=()):
    """Jogadores que os clubes colocaram à venda no jogo (bandeira 'listado'). Avisa dos observados pelo auxiliar."""
    m = _mv(state)
    ja = set(m['listados'])
    primeira = not m.get('listados_ok')
    agora = [pid for pid, x in todos.items() if x.get('listado') and x.get('time_id') not in (None, ctx['meu_tid'])]
    novos = [pid for pid in agora if pid not in ja]
    m['listados'] = agora[-3000:]
    m['listados_ok'] = True
    if primeira:
        return []
    obs = set(observados)
    feitos = []
    for pid in novos:
        j = info(pid) or {}
        if pid not in obs and (j.get('cgj') or 0) < 76:
            continue
        x = todos[pid]
        r = random.Random(f'vit|{pid}|{hoje}')
        nome, cl = j.get('nome') or f'Jogador {pid}', nome_clube(x['time_id'])
        _noticia(state, hoje, r.choice([f'{cl} coloca {nome} à venda', f'Vitrine: {nome} está na lista de negociáveis do {cl}']),
                 'vitrine', r, jogador=nome)
        feitos.append({'id': pid, 'nome': nome, 'clube': cl, 'observado': pid in obs})
    return feitos[:10]


def desfalques(todos, adv_tid, info):
    """Lesionados, em baixa e cansados do próximo adversário, como estão AGORA no jogo."""
    if not todos or adv_tid is None:
        return None
    les, baixa, alta, cans = [], [], [], []
    for pid, x in todos.items():
        if x.get('time_id') != adv_tid:
            continue
        j = info(pid) or {}
        if (j.get('cgj') or 0) < 60:
            continue
        it = {'id': pid, 'nome': j.get('nome') or f'Jogador {pid}', 'pos': j.get('pos'), 'cgj': j.get('cgj')}
        if x.get('dias'):
            les.append({**it, 'dias': x['dias']})
        if x.get('seta') is not None and x['seta'] <= 1:
            baixa.append({**it, 'seta': SETA_TXT.get(x['seta'])})
        elif x.get('seta') is not None and x['seta'] >= 4:
            alta.append({**it, 'seta': SETA_TXT.get(x['seta'])})
        if x.get('energia') and x['energia'] < 85:
            cans.append({**it, 'energia': x['energia']})
    srt = lambda L: sorted(L, key=lambda y: -(y.get('cgj') or 0))[:6]
    return {'lesionados': srt(les), 'em_baixa': srt(baixa), 'em_alta': srt(alta), 'cansados': srt(cans)}


def contratos_vencendo(todos, info, hoje, meu_tid, fim_temporada, minimo=74, n=25):
    """Quem tem contrato até o fim da temporada (fica livre): o diretor pode se antecipar."""
    lim = fim_temporada.isoformat()
    out = []
    for pid, x in todos.items():
        f = x.get('fim')
        if not f or f > lim or f < hoje.isoformat() or x.get('time_id') in (None, meu_tid):
            continue
        j = info(pid) or {}
        if (j.get('cgj') or 0) < minimo:
            continue
        out.append({'id': pid, 'nome': j.get('nome') or f'Jogador {pid}', 'pos': j.get('pos'), 'idade': j.get('idade'),
                    'cgj': j.get('cgj'), 'time_id': x['time_id'], 'clube': j.get('clube'), 'fim': f,
                    'salario': x.get('salario')})
    return sorted(out, key=lambda y: -(y['cgj'] or 0))[:n]


def fim_da_temporada(hoje):
    """Contratos no jogo terminam no fim de janeiro ou no começo de agosto (janelas): olha os próximos ~7 meses,
    o que pega a próxima virada de contrato."""
    return hoje + dt.timedelta(days=240)


def patrimonio_folha(elenco, todos, valor_estimado, teto, folha_save):
    """Valor de mercado do elenco (o do jogo quando existe; senão a estimativa) e a folha salarial real."""
    tot, do_jogo, linhas = 0, 0, []
    sal_tot = 0
    for j in elenco or []:
        x = (todos or {}).get(j['id']) or {}
        v = x.get('valor') or 0
        if v:
            do_jogo += 1
        else:
            v = valor_estimado(j)
        s = x.get('salario') or j.get('salario_jogo') or 0
        tot += v
        sal_tot += s
        linhas.append({'id': j['id'], 'nome': j['nome'], 'valor': v, 'salario': s, 'do_jogo': bool(x.get('valor'))})
    folha = sal_tot or folha_save
    return {'patrimonio': tot, 'do_jogo': do_jogo, 'jogadores': len(linhas),
            'mais_valiosos': sorted(linhas, key=lambda y: -y['valor'])[:5],
            'maiores_salarios': sorted(linhas, key=lambda y: -y['salario'])[:5],
            'folha': folha, 'teto': teto, 'folha_pct': round(100 * folha / teto) if teto and folha else None}


def view(state):
    m = _mv(state)
    return {'feed': m['feed'][-25:][::-1]}
