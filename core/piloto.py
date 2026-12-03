"""4.28: piloto automático — o diretor e o assessor resolvem o rotineiro e mandam um resumo por semana.

Cada parte liga e desliga sozinha (state['piloto']):
- renovacoes: renovação esperando sua resposta há mais de 10 dias: renova quem é do grupo principal (CGJ na metade de
  cima do elenco e até 32 anos); deixa sair os outros.
- coletiva: coletiva aberta há mais de 1 dia: o assessor responde com a opção mais equilibrada.
- bilheteria: escolhe o preço do próximo jogo em casa pelo humor da torcida e pela importância do jogo.
Nada aqui decide venda, contratação, proposta de patrocínio ou uniforme.
"""
from .sim import d2s, s2d

PADRAO = {'ativo': False, 'renovacoes': True, 'coletiva': True, 'bilheteria': True}


def cfg(state):
    p = state.setdefault('piloto', {})
    for k, v in PADRAO.items():
        p.setdefault(k, v)
    p.setdefault('log', [])
    return p


def configurar(state, dados):
    p = cfg(state)
    for k in PADRAO:
        if k in dados:
            p[k] = bool(dados[k])
    return p


def _log(p, hoje, txt):
    p['log'].append({'data': d2s(hoje), 'texto': txt})
    p['log'] = p['log'][-60:]


def processar(state, hoje, elenco, decidir_renovacao, gestao_obj, mundo_obj, proximo, meu_tid, classico, escolher_preco):
    """Roda a cada leitura (ou data ao vivo). Devolve a lista do que decidiu agora."""
    p = cfg(state)
    if not p['ativo'] or not hoje:
        return []
    feitos = []
    # renovações
    if p['renovacoes']:
        g = state.get('elenco_gestao') or {}
        cgjs = sorted(j.get('cgj') or 0 for j in elenco or [] if j.get('cgj'))
        med = cgjs[len(cgjs) // 2] if cgjs else 0
        por_id = {j['id']: j for j in elenco or []}
        for r in list(g.get('renovacoes') or []):
            if r.get('status') != 'pendente' or r.get('indicado'):
                continue
            try:
                if (hoje - s2d(r.get('aviso') or d2s(hoje))).days < 10:
                    continue
            except ValueError:
                continue
            j = por_id.get(r['id']) or r
            renovar = (j.get('cgj') or 0) >= med and (j.get('idade') or 30) <= 32
            try:
                decidir_renovacao(r['id'], renovar)
            except Exception:
                continue
            t = f"{'Renovou' if renovar else 'Deixou sair'} {r['nome']} (contrato até {r.get('fim')})"
            _log(p, hoje, t)
            feitos.append(t)
    # coletiva
    if p['coletiva'] and gestao_obj is not None:
        for c in gestao_obj.g.get('coletivas') or []:
            if c.get('status') != 'aberta':
                continue
            try:
                if (hoje - s2d(c['data'])).days < 1:
                    continue
            except (ValueError, KeyError):
                continue
            for qi, q in enumerate(c.get('perguntas') or []):
                if q.get('escolha') is not None:
                    continue
                ef = q.get('efeitos') or []
                if not ef:
                    continue
                melhor = min(range(len(ef)), key=lambda a: abs(ef[a][1]) + abs(ef[a][2]) - (ef[a][1] + ef[a][2]) * 0.5)
                try:
                    gestao_obj.responder(c['id'], qi, melhor, mundo_obj)
                except Exception:
                    break
            t = f"Assessor respondeu a coletiva ({c.get('titulo', '')})"
            _log(p, hoje, t)
            feitos.append(t)
    # bilheteria
    if p['bilheteria'] and proximo and int(proximo['m']) == int(meu_tid):
        b = state.setdefault('bilheteria', {})
        if proximo['data'] not in (b.get('escolhas') or {}):
            tor = (state.get('mundo') or {}).get('torcida', 60)
            fx = 'grande' if classico or tor >= 80 else 'popular' if tor < 35 else 'padrao'
            try:
                escolher_preco(proximo['data'], fx)
                t = f"Preço do jogo de {proximo['data']}: {fx} (torcida {tor}/100{', clássico' if classico else ''})"
                _log(p, hoje, t)
                feitos.append(t)
            except Exception:
                pass
    return feitos


def resumo_semana(state, hoje, msg):
    """Uma vez por semana: o que o piloto automático fez."""
    p = cfg(state)
    if not p['ativo'] or not hoje:
        return
    ult = p.get('resumo_ult')
    if ult and (hoje - s2d(ult)).days < 7:
        return
    novos = [x for x in p['log'] if not ult or x['data'] > ult]
    p['resumo_ult'] = d2s(hoje)
    if novos:
        msg('Diretor de futebol', 'Piloto automático: resumo da semana',
            'Professor, resolvi o rotineiro como combinamos:\n' + '\n'.join('• ' + x['texto'] for x in novos[-12:]) +
            '\nPara mudar o que fica comigo, use o painel Hoje na Central.')


def view(state):
    p = cfg(state)
    return {**{k: p[k] for k in PADRAO}, 'log': p['log'][-8:][::-1]}
