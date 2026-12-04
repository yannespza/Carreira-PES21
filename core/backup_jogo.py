"""Cópia de segurança de tudo que o app precisa antes de trocar a instalação do jogo (4.36, Gogosz Ultimate).

Vai para uma pasta nova no mesmo disco do jogo (ex.: F:\\Backup App Carreira PES2021\\2026-12-03_1730):
  App Carreira\\      o app inteiro (fichas das carreiras, configuração, logos, uniformes limpos, cópias do save)
  Saves do PES\\      a pasta de saves da carreira (ML, EDIT, SYSTEM...)
  Pasta do jogo\\     só o que o app criou ou mexeu dentro da pasta do jogo, no mesmo caminho de lá
  LEIA-ME.txt         o que tem em cada lugar
"""
import glob
import json
import os
import shutil
import time

IGNORAR_APP = shutil.ignore_patterns('__pycache__', '*.tmp', 'janela')   # 'janela' = perfil do navegador do app


def _tam(p):
    t = 0
    for raiz, _d, arqs in os.walk(p):
        for a in arqs:
            try:
                t += os.path.getsize(os.path.join(raiz, a))
            except OSError:
                pass
    return t


def _copia_teimosa(src, dst, *a, **k):
    """copy2 que tenta de novo quando o Windows diz que o arquivo está em uso (antivírus, OneDrive, o próprio app
    lendo uma foto...). 4.42.3: na cópia de 03/12 centenas de arquivos deram WinError 32 de uma vez."""
    for n in range(6):
        try:
            return shutil.copy2(src, dst)
        except PermissionError:
            if n == 5:
                raise
            time.sleep(0.4 * (n + 1))


def _copiar(origem, destino, itens, erros):
    try:
        if os.path.isdir(origem):
            shutil.copytree(origem, destino, ignore=IGNORAR_APP, dirs_exist_ok=True, copy_function=_copia_teimosa)
        elif os.path.isfile(origem):
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            _copia_teimosa(origem, destino)
        else:
            return
        itens.append(origem)
    except Exception as e:
        erros.append(f'{origem}: {e}')


def pastas_de_kits(data_dir, cfg):
    """Pastas de uniformes no kitserver que o app usou (clube atual e clubes das outras carreiras)."""
    out = set()
    if cfg.get('pasta_kits'):
        out.add(cfg['pasta_kits'])
    for f in glob.glob(os.path.join(data_dir, 'times', '*.json')):
        try:
            t = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        for k in ('pasta', 'pasta_kits'):
            if isinstance(t.get(k), str) and t[k]:
                out.add(t[k])
    return sorted(p for p in out if os.path.isdir(p))


def fazer(app_dir, data_dir, pasta_jogo, pasta_saves, cfg, log=print):
    pj = pasta_jogo or ''
    disco = os.path.splitdrive(pj or app_dir)[0] or os.path.splitdrive(app_dir)[0]
    base = os.path.join(disco + os.sep, 'Backup App Carreira PES2021')
    os.makedirs(base, exist_ok=True)
    # 4.42.3: duas cópias ao mesmo tempo (dois apps abertos logo depois de uma atualização) escreviam na MESMA pasta e
    # brigavam pelos arquivos. Uma trava em disco deixa só uma rodar; a pasta leva os segundos no nome.
    trava = os.path.join(base, '_copiando')
    try:
        os.mkdir(trava)
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(trava) < 1800:
                log('backup para o jogo novo: outra cópia já está rodando; esta não começa')
                return {'pulado': True, 'em': time.strftime('%d/%m/%Y %H:%M')}
        except OSError:
            pass
    try:
        return _fazer(base, app_dir, data_dir, pasta_jogo, pasta_saves, cfg, log)
    finally:
        try:
            os.rmdir(trava)
        except OSError:
            pass


def _fazer(base, app_dir, data_dir, pasta_jogo, pasta_saves, cfg, log):
    pj = pasta_jogo or ''
    raiz = os.path.join(base, time.strftime('%Y-%m-%d_%H%M%S'))
    os.makedirs(raiz, exist_ok=True)
    itens, erros = [], []
    # 1) o app inteiro
    _copiar(app_dir, os.path.join(raiz, 'App Carreira'), itens, erros)
    # 2) saves do PES
    if pasta_saves and os.path.isdir(pasta_saves):
        _copiar(pasta_saves, os.path.join(raiz, 'Saves do PES'), itens, erros)
    # 3) o que o app pôs dentro da pasta do jogo (mesmo caminho relativo)
    jogo = os.path.join(raiz, 'Pasta do jogo')
    rel = []
    if pj and os.path.isdir(pj):
        rel += ['sider.ini', os.path.join('modules', 'crowd_behavior.ini'), os.path.join('modules', 'crowd_standings.csv'),
                os.path.join('GOGOSZ', 'AppCarreira'), os.path.join('GOGOSZ', 'kitserver', 'map.txt'),
                os.path.join('GOGOSZ', 'Estadios', 'map_teams.txt')]
        rel += [os.path.relpath(p, pj) for p in glob.glob(os.path.join(pj, 'modules', 'AppCarreira*.lua'))]
        for p in pastas_de_kits(data_dir, cfg):
            if os.path.commonpath([os.path.abspath(p), os.path.abspath(pj)]) == os.path.abspath(pj):
                rel.append(os.path.relpath(p, pj))
        est = os.path.join(pj, 'GOGOSZ', 'Estadios')
        for raiz_e, _d, arqs in os.walk(est):
            if 'force_weather.ini' in arqs:
                rel.append(os.path.relpath(os.path.join(raiz_e, 'force_weather.ini'), pj))
        for r in rel:
            _copiar(os.path.join(pj, r), os.path.join(jogo, r), itens, erros)
    tam = _tam(raiz)
    txt = [
        'CÓPIA DE SEGURANÇA DO APP DE CARREIRA (feita antes de trocar o PES 2021 pelo Gogosz Ultimate)',
        f'Feita em {time.strftime("%d/%m/%Y %H:%M")} · {tam / 1e6:.0f} MB', '',
        'App Carreira\\  = a pasta inteira do app (data\\carreiras tem a ficha de cada carreira; data\\config.json a',
        '                 configuração; data\\backups_save as cópias do save; data\\kits_base os uniformes limpos).',
        f'Saves do PES\\  = cópia de {pasta_saves}',
        f'Pasta do jogo\\ = só o que o app criou/mexeu dentro de {pj} (mesmos caminhos):', ]
    txt += ['   ' + r for r in rel]
    if erros:
        txt += ['', 'NÃO COPIADOS:'] + ['   ' + e for e in erros]
    open(os.path.join(raiz, 'LEIA-ME.txt'), 'w', encoding='utf-8').write('\n'.join(txt) + '\n')
    res = {'pasta': raiz, 'mb': round(tam / 1e6), 'itens': len(itens), 'erros': erros, 'em': time.strftime('%d/%m/%Y %H:%M')}
    log('backup para o jogo novo:', res)
    return res
