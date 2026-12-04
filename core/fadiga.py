"""Motor físico único: sequência de jogos, minutos, clima, viagem e altitude no mesmo risco por jogador.

- Sequência = jogos seguidos com no máximo 4 dias de intervalo em que o jogador atuou 45 minutos ou mais
  (jogo por semana não acumula). Ficar fora de um jogo zera a sequência.
- Carga ambiental de cada jogo: calor forte (+1), temporal (+1), viagem longa (+1; voo fretado +0,5),
  altitude (+2 a partir de 2.500 m, +3 a partir de 3.400 m; anulada pela viagem antecipada ou se o clube também
  é de altitude).
- Verde: normal. Amarelo: 3 seguidos, ou 2 com carga, ou 360+ minutos em 14 dias. Vermelho: 4+ seguidos, ou 3 com
  carga pesada.
- Quem estava no vermelho e jogou: sorteio de lesão muscular (12% a 30%, vezes o fator de altitude, no máximo 2 por jogo) no
  processamento depois do jogo; a lesão vai para o departamento médico do app.
- O efeito em campo (força do time) vai pelo módulo AppCarreiraForca.lua: o adversário ganha +1 ou +2 de força
  quando o grupo está muito desgastado ou na altitude (+2 acima de 3.400 m).
- 4.44: na altitude o nosso time entra em campo com a energia limitada (86% de 2.500 m, 78% de 3.400 m; 93% se
  aclimatou acima de 3.400 m): cansa antes no jogo, e a energia baixa no apito final pesa no risco de lesão. Mesmo mecanismo do Dynamic_Difficulty do patch.

Logística (jogos fora): voo comercial (barato), voo fretado (metade do desgaste da viagem), viagem antecipada
(só altitude ≥ 2.500 m; anula a altitude, custa caro e tira um pouco de moral pela semana fora).
"""
import datetime as dt
import random

from . import cidades, matchday

LOGISTICA = {
    'comercial': {'nome': 'Voo comercial', 'viagem': 1.0, 'altitude': 1.0},
    'fretado': {'nome': 'Voo fretado', 'viagem': 0.5, 'altitude': 1.0},
    'aclimatacao': {'nome': 'Viagem antecipada (aclimatação)', 'viagem': 0.5, 'altitude': 0.0},
}


def custo_logistica(km, tipo):
    km = km or 0
    if tipo == 'comercial':
        return int(round((15_000 + 8 * km) / 1000)) * 1000
    if tipo == 'fretado':
        return int(round((60_000 + 25 * km) / 1000)) * 1000
    return int(round((210_000 + 25 * km) / 1000)) * 1000


def decidir_logistica(km, altitude, altitude_casa, riscos, titulares, orcamento, dias_proximo=None):
    """O diretor de futebol escolhe a viagem pelo custo e pelo desgaste: (tipo, motivo)."""
    km = km or 0
    orc = orcamento if orcamento is not None else 0
    cansados = sum(1 for pid in titulares or [] if (riscos.get(pid) or {}).get('nivel') in ('amarelo', 'vermelho'))
    pode = lambda t: custo_logistica(km, t) <= max(orc * 0.03, 0)    # no máximo 3% do orçamento numa viagem
    if altitude and altitude >= 2500 and (altitude_casa or 0) < 2500:
        if altitude >= 3400 and pode('aclimatacao'):
            return 'aclimatacao', f'jogo a {altitude} m: vale chegar antes para o grupo se adaptar'
        if pode('fretado'):
            return 'fretado', f'altitude de {altitude} m: fretado para chegar inteiro (aclimatação saía cara)'
    if km >= 2500 and pode('fretado'):
        return 'fretado', f'{km} km de distância: o fretado corta metade do desgaste'
    if km >= 1000 and (cansados >= 3 or (dias_proximo is not None and dias_proximo <= 3)) and pode('fretado'):
        why = f'{cansados} titulares no limite' if cansados >= 3 else f'próximo jogo em {dias_proximo} dias'
        return 'fretado', f'{km} km e {why}'
    if km and km >= 1000 and not pode('fretado'):
        return 'comercial', 'o orçamento não comporta o fretado agora'
    return 'comercial', 'viagem curta: voo comercial resolve'


def _d(s):
    return dt.date.fromisoformat(str(s)[:10])


def carga_jogo(clube_nome, mandante_nome, data, chave, fora, logistica='comercial'):
    """Carga ambiental de uma partida e os motivos."""
    c = matchday.clima_partida(mandante_nome, data, chave)
    meu = cidades.do_time(clube_nome) or {}
    lg = LOGISTICA.get(logistica, LOGISTICA['comercial'])
    pts, mot = 0.0, []
    if c['calor']:
        pts += 1; mot.append('calor')
    if 'Temporal' in ' '.join(c['alertas']):
        pts += 1; mot.append('temporal')
    km = cidades.distancia_km(meu, cidades.do_time(mandante_nome)) if fora else 0
    if km and km >= 1000:
        pts += lg['viagem']; mot.append(f'viagem de {km} km')
    alt = c.get('altitude') or 0
    fator_alt = 1.0
    if fora and alt >= 2500 and (meu.get('altitude') or 0) < 2500:
        a = 3 if alt >= 3400 else 2
        fator_alt = (1.8 if alt >= 3400 else 1.35) if lg['altitude'] else 1.0
        if lg['altitude']:
            pts += a; mot.append(f'altitude de {alt} m')
        else:
            mot.append('altitude anulada pela aclimatação')
    return {'pontos': pts, 'motivos': mot, 'km': km, 'altitude': alt, 'fator_alt': fator_alt, 'clima': c}


def teto_altitude(carga):
    """4.44: energia máxima com que o nosso time entra em campo na altitude (vai para o PES pela energia de jogo).
    O dono da casa já é adaptado e não perde nada; a aclimatação (chegar dias antes) quase zera o efeito.
    Devolve (teto %, motivo) ou (None, None)."""
    alt = (carga or {}).get('altitude') or 0
    if alt < 2500:
        return None, None
    if (carga or {}).get('fator_alt', 1) > 1:
        return (78, f'altitude de {alt} m') if alt >= 3400 else (86, f'altitude de {alt} m')
    if any('aclimata' in m for m in (carga or {}).get('motivos') or []):
        return (93, f'altitude de {alt} m (aclimatados)') if alt >= 3400 else (None, None)
    return None, None


def energia_recente(energia_partidas, pid, hoje, dias=3):
    """4.41: (energia %, data) com que o jogador terminou a partida mais recente dos últimos `dias` (energia real da
    partida, lida da memória no apito final); None se não jogou ou não há leitura."""
    for data in sorted(energia_partidas or {}, reverse=True):
        try:
            d = _d(data)
        except Exception:
            continue
        if d > hoje or (hoje - d).days > dias:
            continue
        e = ((energia_partidas[data] or {}).get('jog') or {}).get(str(pid))
        if e is not None:
            return e, data
    return None


def estado_jogadores(partidas, team_id, elenco, hoje, cargas, energia_partidas=None):
    """Risco de cada jogador do elenco para o próximo jogo. 4.41: quem terminou o último jogo (até 3 dias) com a
    energia de verdade no fim sobe de nível: até 40% um nível, até 25% direto ao vermelho."""
    jogos = sorted([p for p in partidas if team_id in (p['mandante'], p['visitante'])], key=lambda p: p['data'])
    out = {}
    for j in elenco:
        pid = j['id']
        seq, carga, ult_data = 0, 0.0, None
        for p in reversed(jogos):
            lado = p['escalacao_mandante'] if p['mandante'] == team_id else p['escalacao_visitante']
            x = next((x for x in lado if x['id'] == pid), None)
            if ult_data and (_d(ult_data) - _d(p['data'])).days > 4:
                break
            if not x or x['min'] < 45:
                break
            seq += 1
            carga += (cargas.get(p['data']) or {}).get('pontos', 0)
            ult_data = p['data']
        if ult_data is None and jogos:
            pass
        # a sequência só vale se o último jogo dela foi recente (até 4 dias antes de hoje)
        ultimo = None
        for p in reversed(jogos):
            lado = p['escalacao_mandante'] if p['mandante'] == team_id else p['escalacao_visitante']
            if any(x['id'] == pid and x['min'] for x in lado):
                ultimo = p['data']
                break
        if seq and ultimo and (hoje - _d(ultimo)).days > 4:
            seq, carga = 0, 0.0
        m14 = 0
        for p in jogos:
            if 0 <= (hoje - _d(p['data'])).days <= 14:
                lado = p['escalacao_mandante'] if p['mandante'] == team_id else p['escalacao_visitante']
                m14 += sum(x['min'] for x in lado if x['id'] == pid)
        if seq >= 4 or (seq >= 3 and carga >= 2):
            nivel = 'vermelho'
        elif seq >= 3 or (seq >= 2 and carga >= 1) or m14 >= 360:
            nivel = 'amarelo'
        else:
            nivel = 'verde'
        er = energia_recente(energia_partidas, pid, hoje)
        if er and er[0] <= 25:
            nivel = 'vermelho'
        elif er and er[0] <= 40:
            nivel = {'verde': 'amarelo', 'amarelo': 'vermelho'}.get(nivel, nivel)
        out[pid] = {'id': pid, 'nome': j['nome'], 'pos': j.get('pos', ''), 'seq': seq, 'carga': round(carga, 1),
                    'min14': m14, 'nivel': nivel, **({'energia_fim': er[0], 'energia_data': er[1]} if er else {})}
    return out


def prob_lesao(info, fator_alt):
    # calibrado em 20/11/2026: 45-65% derrubou 5 titulares de uma vez; agora 12% a 30% (altitude até 45%)
    return round(min(0.45, min(0.30, 0.12 + 0.03 * max(0, info['seq'] - 4)) * fator_alt), 2)

MAX_LESOES_JOGO = 2


def rolar_lesoes(st, partidas, team_id, hoje):
    """Quem jogou estando no vermelho (risco guardado antes do jogo): sorteio de lesão muscular."""
    F = st.setdefault('fadiga', {})
    antes = F.get('antes') or {}
    feitos = []
    for data, snap in list(antes.items()):
        p = next((p for p in partidas if p['data'] == data and team_id in (p['mandante'], p['visitante'])), None)
        if not p:
            if data < str(hoje - dt.timedelta(days=10)):
                antes.pop(data, None)
            continue
        lado = p['escalacao_mandante'] if p['mandante'] == team_id else p['escalacao_visitante']
        jogou = {x['id']: x['min'] for x in lado}
        fator = snap.get('_fator_alt', 1.0) * snap.get('_fator_gram', 1.0)
        gram = snap.get('_fator_gram', 1.0) > 1
        # 4.41: energia de verdade no fim da partida (apito final); quem terminou no limite também entra no sorteio
        en_fim = ((st.get('energia_partidas') or {}).get(data) or {}).get('jog') or {}
        n_les = 0
        for pid_s, info in sorted(snap.items(), key=lambda kv: -(kv[1].get('seq', 0) if isinstance(kv[1], dict) else 0)):
            if n_les >= MAX_LESOES_JOGO:
                break
            if pid_s.startswith('_'):
                continue
            ef = en_fim.get(pid_s)
            exausto = ef is not None and ef <= 30
            if info['nivel'] not in (('vermelho', 'amarelo') if gram else ('vermelho',)) and not exausto:
                continue
            pid = int(pid_s)
            if not jogou.get(pid):
                continue
            pr = prob_lesao(info, fator) * {'vermelho': 1, 'amarelo': 0.5}.get(info['nivel'], 0.35)
            if ef is not None:
                pr = min(0.45, pr * (1.5 if ef <= 30 else 1.2 if ef <= 45 else 0.7 if ef >= 70 else 1))
            r = random.Random(f'lesao|{data}|{pid}')
            if r.random() < pr:
                dias = r.randint(7, 21)
                volta = _d(data) + dt.timedelta(days=dias + 1)
                tipo = r.choice(['estiramento muscular', 'contratura na coxa', 'lesão na panturrilha'] +
                                (['torção no gramado irregular'] if gram else []))
                ev = {'id': f'fad{data}{pid}', 'data': data, 'jogador_id': pid, 'jogador': info['nome'],
                      'tipo': 'lesao', 'titulo': 'Lesão muscular (desgaste)',
                      'texto': f"{info['nome']} sofreu {tipo} depois de jogar no limite físico"
                               f"{f' (terminou o jogo com {ef}% de energia)' if ef is not None else ''}. Volta prevista: "
                               f"{volta.strftime('%d/%m/%Y')}.", 'volta': volta.isoformat()}
                st.setdefault('gestao', {}).setdefault('eventos', []).append(ev)
                feitos.append(ev)
                n_les += 1
        antes.pop(data, None)
    F['antes'] = antes
    return feitos


def forca_adversario(riscos, titulares_ids, carga_prox):
    """Força extra do adversário no módulo do jogo (0 a 2) pelo desgaste do nosso time e pela altitude."""
    vermelhos = sum(1 for i in titulares_ids if (riscos.get(i) or {}).get('nivel') == 'vermelho')
    amarelos = sum(1 for i in titulares_ids if (riscos.get(i) or {}).get('nivel') == 'amarelo')
    f = 0
    motivos = []
    if vermelhos >= 3 or vermelhos * 2 + amarelos >= 8:
        f += 1; motivos.append(f'{vermelhos} titulares no limite físico')
    if carga_prox and carga_prox.get('fator_alt', 1) > 1:
        # 4.44: acima de 3.400 m o dono da casa, adaptado, cresce ainda mais
        f += 2 if carga_prox['altitude'] >= 3400 else 1
        motivos.append(f"adaptado à altitude de {carga_prox['altitude']} m")
    return min(2, f), motivos
