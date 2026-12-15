"""App de Carreira – Patrocínios (PES 2021 · GOGOSZ). Servidor local + motor de simulação."""
import os, sys, json, struct, time, threading, glob, re, io, shutil, subprocess, traceback, webbrowser, random, datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)
from core import campeonatos, escudos, jogadores
from core import marketing, ingame, cena, imprensa, tecnico, estudio, savedata, kits, sim, mundo, times, gestao, numeros
from core import rivais, vestiario, estrutura, diretoria, retro, tecnico_carreira, ranking, medico, aovivo, sumulas
from core import assessor, dirigentes, diretor, presidente, escalacao, posicao, copia_remota, mercado
from core import jogovivo, imprensa_jogadores, janela_pes, backup_jogo
from core import mundo_vivo, mecanicas, piloto, negocios_ml, vozes, card_pes
from core import comissao, gestao_elenco, clube_eventos, premios, matchday, cidades, tribunal, dossie, fadiga, forca, bilheteria, museu, olheiros, financas_clubes, conselho
from core.logos import LogoBank
from core import so_leitura, competicoes

# 4.17.2: era 8765, a mesma do HS3 Companion (app do Hunting Simulator 3). Com um aberto, abrir o outro mostrava a
# janela do primeiro. Cada app tem a sua porta agora.
PORT = 8775
TESTE_SUFIXO = ' - TESTE'          # ficha do app para o espaço de teste (separada da carreira de verdade)
DATA = os.path.join(APP_DIR, 'data')
LOG_PATH = os.path.join(DATA, 'app.log')
LOCK = threading.RLock()
LOGOS_LOCK = threading.Lock()     # uma leitura da pasta de logos por vez (botão e verificação automática)


def log(*a):
    line = time.strftime('%d/%m %H:%M:%S ') + ' '.join(str(x) for x in a)
    print(line)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def jload(p, default):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return default


def jsave(p, obj):
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
        f.flush()
        os.fsync(f.fileno())          # grava de verdade no disco (PC desligado no meio não estraga o arquivo)
    for n in range(6):                # 4.42.3: no Windows o arquivo pode estar aberto por outra leitura (WinError 5/32)
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if n == 5:
                raise
            time.sleep(0.25 * (n + 1))


CFG = jload(os.path.join(DATA, 'config.json'), {})
# chaves de recursos que saíram do app (IA, busca na memória, estatísticas por print, leitor de memória)
_VELHAS = ('ia_modo', 'ia_modelo', 'ia_ollama_url', 'ia_nuvem_url', 'ia_chave', 'captura_partida', 'captura_memoria',
           'print_estatisticas', 'memoria_diag', 'memoria_diag_versao', 'memoria_diag_motivo')
if any(k in CFG for k in _VELHAS):
    for _k in _VELHAS:
        CFG.pop(_k, None)
    jsave(os.path.join(DATA, 'config.json'), CFG)


# ---------------- primeira configuração (PC novo, app emprestado) ----------------
def _docs_bases():
    home = os.path.expanduser('~')
    bases = [os.path.join(home, x) for x in ('Documents', 'Documentos')]
    try:
        for d in os.listdir(home):
            if d.lower().startswith('onedrive') and os.path.isdir(os.path.join(home, d)):
                bases += [os.path.join(home, d, x) for x in ('Documents', 'Documentos')]
    except OSError:
        pass
    return [b for b in bases if os.path.isdir(b)]


def _saves_em(pasta):
    return [p for p in glob.glob(os.path.join(pasta, '*', 'save', 'ML*'))
            if re.fullmatch(r'ML[0-9A-F]{8}', os.path.basename(p))]


def detectar_saves():
    """Pastas de save do PES 2021 (KONAMI, GOGOSZ...) dentro de Documentos, a mais usada primeiro."""
    achadas = {}
    for b in _docs_bases():
        try:
            n1 = [os.path.join(b, d) for d in os.listdir(b)]
        except OSError:
            continue
        for d in n1:
            if not os.path.isdir(d):
                continue
            cands = [d]
            try:
                cands += [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
            except OSError:
                pass
            for c in cands:
                ms = _saves_em(c)
                if ms:
                    achadas[c] = max(os.path.getmtime(m) for m in ms)
    return [k for k, _ in sorted(achadas.items(), key=lambda kv: -kv[1])]


def _jogo_ok(p):
    return bool(p) and os.path.isfile(os.path.join(p, 'PES2021.exe'))


def detectar_jogo():
    """Pastas com o PES2021.exe: caminhos da Steam e até 3 níveis abaixo da raiz de cada disco.
    As que têm o patch GOGOSZ (kitserver) vêm primeiro."""
    import string
    achadas = []
    pular = {'windows', '$recycle.bin', 'programdata', 'users', 'system volume information', 'recovery',
             'perflogs', 'msocache', 'intel', 'amd', 'nvidia', '$windows.~bt', '$windows.~ws', 'onedrivetemp'}
    for letra in string.ascii_uppercase[2:]:
        raiz = f'{letra}:\\'
        if not os.path.isdir(raiz):
            continue
        for sub in (r'Program Files (x86)\Steam', r'Program Files\Steam', 'SteamLibrary', 'Steam',
                    r'Games\Steam', r'Games\SteamLibrary'):
            p = os.path.join(raiz, sub, 'steamapps', 'common', 'eFootball PES 2021')
            if _jogo_ok(p):
                achadas.append(p)
        fila, vistos = [(raiz, 0)], 0
        while fila and vistos < 4000:
            d, nivel = fila.pop(0)
            vistos += 1
            try:
                itens = os.listdir(d)
            except OSError:
                continue
            if 'PES2021.exe' in itens:
                achadas.append(d)
                continue
            if nivel >= 3:
                continue
            for x in itens:
                if x.lower() in pular or x.startswith('.'):
                    continue
                c = os.path.join(d, x)
                if os.path.isdir(c):
                    fila.append((c, nivel + 1))
    vistas = []
    for a in achadas:
        if a not in vistas:
            vistas.append(a)
    tem_patch = lambda p: os.path.isfile(os.path.join(p, 'GOGOSZ', 'kitserver', 'map.txt'))
    return sorted(vistas, key=lambda p: not tem_patch(p))


def config_status():
    probs = []
    if not _jogo_ok(CFG.get('pasta_jogo')):
        probs.append('jogo')
    if not CFG.get('pasta_saves') or not _saves_em(CFG.get('pasta_saves')):
        probs.append('saves')
    return probs


def preparar_config():
    """PC novo: preenche sozinho o que conseguir achar e grava. O que faltar, a tela de configuração pede."""
    mudou = False
    if 'tecnico_nome' not in CFG and CFG.get('pasta_jogo'):
        # instalação antiga (antes do nome ser configurável): o nome era fixo
        CFG['tecnico_nome'] = 'Técnico'; mudou = True
    if not CFG.get('pasta_logos'):
        CFG['pasta_logos'] = os.path.join(APP_DIR, 'Logos')
        os.makedirs(CFG['pasta_logos'], exist_ok=True)
        mudou = True
    if os.name == 'nt' and not _jogo_ok(CFG.get('pasta_jogo')):
        j = detectar_jogo()
        if j:
            CFG['pasta_jogo'] = j[0]; mudou = True
    if os.name == 'nt' and not (CFG.get('pasta_saves') and _saves_em(CFG['pasta_saves'])):
        sv = detectar_saves()
        if sv:
            CFG['pasta_saves'] = sv[0]; CFG.pop('save_escolhido', None); mudou = True
    if mudou:
        jsave(os.path.join(DATA, 'config.json'), CFG)


try:
    preparar_config()
except Exception:
    pass

# ---------------- 5.0 (GOGOSZ Ultimate): só leitura ----------------
# Tudo o que mexia no jogo (Lua na memória, kits, clima/torcida, janela sem borda, card por cima do PES)
# ou gravava no save (dinheiro, energia, formação, transferências, verba) fica desligado até ser testado
# com o Ultimate. A trava de core/so_leitura.py recusa qualquer escrita nas pastas do jogo e dos saves.
SO_LEITURA_DESLIGA = {'ao_vivo': False, 'jogo_vivo': False, 'sincronizar_jogo': False, 'card_auxiliar': False,
                      'pes_sem_borda': False, 'pes_sem_borda_admin': False, 'efetivar_transferencias': False,
                      'zerar_patrocinio_novo': False, 'matchday_clima': False, 'matchday_torcida': False,
                      'forca_no_jogo': False, 'visuais_jogo': False,
                      'avisos_no_jogo': False}


# botões que gravam no save ou na pasta do jogo: na 5.0 respondem com o aviso de só leitura
SO_LEITURA_ROTAS = {'/api/orcamento/redistribuir', '/api/kits/aplicar', '/api/kits/testar', '/api/ingame/atualizar',
                    '/api/sistema/pes_sem_borda', '/api/sistema/pes_sem_borda_admin', '/api/sistema/restaurar',
                    '/api/sistema/slot_teste', '/api/sistema/slot_principal', '/api/sistema/backup',
                    '/api/sistema/memoria', '/api/sistema/confirmar', '/api/fadiga/forca', '/api/dm/no_jogo',
                    '/api/card/teste', '/api/mercado/acertar_teste', '/api/time/limpar',
                    '/api/estudio/salvar', '/api/estudio/remover'}


def aplicar_so_leitura():
    if not so_leitura.ATIVO:
        return
    mudou = any(CFG.get(k) != v for k, v in SO_LEITURA_DESLIGA.items())
    CFG.update(SO_LEITURA_DESLIGA)
    if not CFG.get('backup_ultimate'):
        CFG['backup_ultimate'] = {'pulado': 'versão 5.0 só leitura'}   # o backup antigo copiava a pasta do jogo
        mudou = True
    pastas = [CFG.get('pasta_jogo'), CFG.get('pasta_saves'), CFG.get('pasta_kits')]
    so_leitura.proteger([p for p in pastas if p], liberar=[APP_DIR])
    if mudou:
        try:
            jsave(os.path.join(DATA, 'config.json'), CFG)
        except Exception:
            pass


aplicar_so_leitura()
try:
    competicoes.carregar(CFG.get('pasta_jogo'))       # 5.0: nomes das competições pelas listas do Ultimate
except Exception:
    pass


def nome_torneio(t, padrao=None):
    """Nome da competição pelo número do save: listas do Ultimate primeiro, depois a lista antiga do app."""
    if competicoes.NOMES:
        return competicoes.nome(t, padrao)
    return TORNEIOS.get(int(t) & 1023, padrao)


TORNEIOS = {17: 'Brasileirão', 79: 'Série B', 81: 'Série C', 80: 'Série D', 23: 'Copa do Brasil',
            86: 'Supercopa do Brasil', 2: 'Libertadores', 3: 'Libertadores', 4: 'Libertadores (final)',
            5: 'Sudamericana', 6: 'Sudamericana (final)', 7: 'Recopa', 1: 'Intercontinental'}


def mapa_kitserver():
    """{id: 'Pais\\Liga\\Time'} do kitserver do GOGOSZ (país e liga de cada time do jogo)."""
    out = {}
    p = os.path.join(CFG.get('pasta_jogo', ''), 'GOGOSZ', 'kitserver', 'map.txt')
    try:
        for line in open(p, encoding='utf-8-sig', errors='replace'):
            m = re.match(r'\s*(\d+)\s*,\s*"([^"]+)"', line)
            if m:
                out[int(m.group(1))] = m.group(2)
    except OSError:
        pass
    return out


# pastas onde o patch guarda as minifotos dos jogadores (common\render\symbol\player\<id>.dds)
PASTAS_FOTO = ('Minifaces', 'Faces', 'Facesbase', 'Custom Players')


def foto_jogador(pid):
    """PNG da foto do jogador (cache em data/fotos); None se o patch não tiver foto dele."""
    cache = os.path.join(DATA, 'fotos')
    cf = os.path.join(cache, f'{pid}.png')
    if os.path.exists(cf):
        return open(cf, 'rb').read()
    if os.path.exists(cf + '.sem') and time.time() - os.path.getmtime(cf + '.sem') < 3 * 86400:
        return None          # sem foto: procura de novo a cada 3 dias (caso você instale fotos novas)
    os.makedirs(cache, exist_ok=True)
    for pasta in PASTAS_FOTO:
        f = os.path.join(CFG.get('pasta_jogo', ''), 'GOGOSZ', pasta, 'common', 'render', 'symbol', 'player', f'{pid}.dds')
        if os.path.exists(f):
            try:
                from PIL import Image
                im = Image.open(f).convert('RGBA')
                im.thumbnail((256, 256))
                b = io.BytesIO(); im.save(b, 'PNG'); open(cf, 'wb').write(b.getvalue())
                return b.getvalue()
            except Exception:
                log(traceback.format_exc())
    open(cf + '.sem', 'w').close()
    return None


def _trocar_nomes(o, nome_de):
    """Troca "Jogador <id>" pelo nome do jogador em todos os textos guardados (só valores, não chaves)."""
    n = 0

    def tr(txt):
        def f(m):
            nonlocal n
            nm = nome_de(int(m.group(1)))
            if nm:
                n += 1
                return nm
            return m.group(0)
        return re.sub(r'\bJogador (\d{3,7})\b', f, txt)
    def anda(x):
        if isinstance(x, dict):
            for k, v in x.items():
                x[k] = tr(v) if isinstance(v, str) else anda(v)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                x[i] = tr(v) if isinstance(v, str) else anda(v)
        return x
    anda(o)
    return n


_NOMES_MEM = {'mtime': None, 'nomes': {}}


def nomes_memoria():
    """5.0: no GOGOSZ Ultimate os nomes dos jogadores ficam no banco de dados do patch (cifrado), não no save.
    'Ler nomes dos jogadores.bat' lê da memória do PES aberto e grava data/nomes_memoria.json."""
    p = os.path.join(DATA, 'nomes_memoria.json')
    try:
        m = os.path.getmtime(p)
    except OSError:
        return {}
    if _NOMES_MEM['mtime'] != m:
        try:
            js = json.load(open(p, encoding='utf-8')).get('jogadores') or {}
            nomes = {}
            for k, v in js.items():
                nomes[int(k)] = {'nome': v.get('nome', ''), 'altura': v.get('altura'), 'pos': v.get('pos', '')}
                if v.get('ficha'):
                    try:
                        savedata.FICHAS.setdefault(int(k), bytes.fromhex(v['ficha']))
                    except ValueError:
                        pass
            _NOMES_MEM.update(mtime=m, nomes=nomes)
        except Exception:
            log(traceback.format_exc())
    return _NOMES_MEM['nomes']


def team_names():
    names = {}
    p = os.path.join(CFG.get('pasta_jogo', ''), 'GOGOSZ', 'kitserver', 'map.txt')
    try:
        for line in open(p, encoding='utf-8-sig', errors='replace'):
            m = re.match(r'\s*(\d+)\s*,\s*"([^"]+)"', line)
            if m:
                names[int(m.group(1))] = m.group(2).split('\\')[-1]
    except OSError:
        pass
    return names


# gravações que você já conferiu no PES (não precisam mais passar pelo espaço de teste)
CONFIRMADAS_NO_JOGO = ['formacao', 'lesao_jogo', 'bola_parada']   # formação (21/11), lesão e capitão/batedores (03/12/2026)

CARD_ESGOTADO = 25   # energia em campo (%) a partir da qual o auxiliar avisa qualquer jogador (4.47.2)

class App:
    def __init__(self):
        self.logos = LogoBank(APP_DIR, CFG.get('pasta_logos', ''))
        self.names = team_names()
        self.mapa = mapa_kitserver()
        diretoria.MAPA = self.mapa
        self.state_path = None
        self.state = None
        self.engine = None
        self.career = None
        self.save_path = None
        self.save_mtime = None
        self.status = {'kits': 'ok', 'kits_msg': '', 'kits_prog': None, 'aviso': None, 'erro': None, 'lendo': False}
        self.kit_thread = None
        self.kits_aplicados = None
        self.times = times.Times(DATA, CFG, log)
        sim.MOEDAS.update({k: (sim.MOEDAS[k][0], float(v)) for k, v in (CFG.get('taxas_moeda') or {}).items()
                           if k in sim.MOEDAS})
        sim.MOEDA['cod'] = CFG.get('moeda', 'EUR')
        self.time = None          # configuração do clube da carreira atual
        # partida ao vivo: o módulo Lua grava live_match_data.json; esta thread lê sem travar nada
        self.aovivo = aovivo.Monitor(lambda: CFG.get('pasta_jogo'), self.ao_vivo_evento, log=log)
        self.aovivo.start()
        savedata.TRAVA = self.trava_gravacao
        savedata.AO_GRAVAR = lambda caminho, motivo: self.evento_jogo('save', motivo)
        if CFG.get('ao_vivo', True) and CFG.get('pasta_jogo') and os.path.isdir(CFG.get('pasta_jogo', '')):
            try:
                aovivo.instalar(CFG.get('pasta_jogo', ''), os.path.join(DATA, 'backups_save'), log)
            except Exception:
                log(traceback.format_exc())
        # pesquisa do Master League na memória do jogo aberto (aplicar sem recarregar a carreira)
        if CFG.get('jogo_vivo', True) and CFG.get('pasta_jogo') and os.path.isdir(os.path.join(CFG.get('pasta_jogo', ''), 'modules')):
            try:
                jogovivo.instalar(CFG.get('pasta_jogo', ''), os.path.join(DATA, 'backups_save'), log)
            except Exception:
                log(traceback.format_exc())
        # módulos de pesquisa antigos (busca de estatísticas e leitor de memória): saem do jogo
        if not so_leitura.ATIVO and CFG.get('pasta_jogo') and os.path.isdir(os.path.join(CFG.get('pasta_jogo', ''), 'modules')):
            for mod_ in ('AppCarreiraCaptura.lua', 'AppCarreiraMemoria.lua'):
                try:
                    ingame.remover_modulo(CFG.get('pasta_jogo', ''), mod_, os.path.join(DATA, 'backups_save'), log)
                except Exception:
                    log(traceback.format_exc())
        # o instalador do patch reescreve o sider.ini; recoloca o módulo do visual do estádio (gramado, faixas)
        if not so_leitura.ATIVO and CFG.get('pasta_jogo') and os.path.isdir(os.path.join(CFG.get('pasta_jogo', ''), 'modules')):
            try:
                ingame.instalar_modulo(CFG.get('pasta_jogo', ''), os.path.join(DATA, 'backups_save'), log)
            except Exception:
                log(traceback.format_exc())
        self.elenco = []
        self.campeonatos = []
        self.juniores = []
        self.moral_data = None
        self.estatisticas = None   # súmulas da temporada lidas do save (gols, assistências, minutos, notas)
        self.escalacao = None      # plano de jogo lido do save (ordem dos 40 jogadores)
        self._esc_pendente = False

    # ----- clube da carreira -----
    def tid(self):
        return self.time['id'] if self.time else CFG.get('time_id', 137)

    def clube(self):
        if not self.time:
            return CFG.get('clube', 'Palmeiras')
        nome = self.time['nome']
        if re.fullmatch(r'Time \d+', nome or ''):      # 5.0: sem o map.txt do kitserver, o nome vem do save
            nome = (self.names or {}).get(self.time['id']) or (CFG.get('clube') if self.time['id'] == CFG.get('time_id') else None) or nome
        return nome

    def resolver_time(self, clube, data):
        """Descobre o id do clube pelo nome que aparece no save (confere com os dados da carreira)."""
        cands = times.candidatos(clube, self.times.mapa)
        if not cands:
            return CFG.get('time_id') if times.norm(clube) == times.norm(CFG.get('clube', '')) else None
        if len(cands) == 1:
            return cands[0]
        for t in cands:
            if savedata.find_results(data, t):
                return t
        for t in cands:
            if savedata.team_index(data, t):
                return t
        return cands[0]

    def usar_time(self, tid):
        if self.time and self.time['id'] == tid:
            return
        t = self.times.obter(tid)
        self.time = t
        kits.usar_time(t)
        log('clube da carreira:', t['nome'], tid, '| uniformes:', len(t['variantes']),
            '| preparado' if t.get('preparado') else '| precisa preparar')
        if not t.get('preparado'):
            # lê o uniforme do jogo e grava a cópia limpa só na pasta do app (a trava de só leitura protege o jogo)
            self.preparar_time()

    def preparar_time(self, so_detectar=False):
        t = self.time
        if not t['variantes']:
            self.status['erro'] = f"Não achei os uniformes do {t['nome']} na pasta do kitserver ({t['pasta']})."
            return

        def depois(tt):
            with LOCK:
                if self.time and self.time['id'] == tt['id']:
                    kits.usar_time(tt)
                    if self.state is not None and not so_detectar:
                        self.state['kits_aplicados'] = None
                        # posições novas aprendidas no uniforme também ganham as propostas de início
                        if self.state.get('ofertas_iniciais') and self.engine and self.engine.hoje():
                            usados = {o['slot'] for o in self.state['ofertas']} | {
                                c['slot'] for c in self.state['contratos']}
                            faltam = [x for x in kits.SLOT_ORDER if x not in usados]
                            if faltam:
                                self.engine.ofertas_iniciais(self.engine.hoje(), slots=faltam)
                        self.persist()
        self.times.preparar(t, so_detectar, depois)

    def ler_elenco(self, car):
        try:
            idx = savedata.team_index(bytes(car.sf.data), car.team_id)
            ids = savedata.elenco(bytes(car.sf.data), idx)
            edit = os.path.join(os.path.dirname(car.path), 'EDIT00000000')
            nomes = savedata.nomes_jogadores(edit) if os.path.exists(edit) else {}
            nomes = {**nomes_memoria(), **nomes}      # 5.0: nomes lidos da memória do PES (recursos/ler_nomes.py)
            el = [{'id': i, **nomes.get(i, {'nome': f'Jogador {i}', 'pos': ''})} for i in ids]
            self.aovivo.jogadores = nomes          # goleador ao vivo: id -> nome
            # moral = seta de condição do plano de jogo, lida do próprio save (conferida em 03/12/2026)
            us = sorted(glob.glob(os.path.join(os.path.dirname(car.path), 'USERT*')), key=os.path.getmtime)
            self.moral_data = None
            try:
                setas = savedata.setas_jogo(bytes(car.sf.data), ids, car.team_id)
            except Exception:
                log(traceback.format_exc())
                setas = {}
            self.setas_jogo = setas
            if setas:
                for j in el:
                    if j['id'] in setas:
                        j['moral'] = setas[j['id']]
                self.moral_data = 'save do jogo'
                us = [u for u in us if 0]          # contratos já vêm do save; o "Dados do time" não é mais preciso
            if us:
                try:
                    mor = savedata.dados_usert(us[-1], ids)
                    if mor:
                        for j in el:
                            if j['id'] in mor:
                                j.update(mor[j['id']])
                        self.moral_data = time.strftime('%d/%m %H:%M', time.localtime(os.path.getmtime(us[-1])))
                except Exception:
                    log(traceback.format_exc())
            try:          # energia (cansaço): 255 = barra ciano no plano de jogo
                self.energia = {pid: v for pid, (_, v) in savedata.energia(bytes(car.sf.data), ids).items()}
            except Exception:
                log(traceback.format_exc())
                self.energia = {}
            # o save guarda a energia do fim do último jogo; o jogo soma a recuperação dos dias seguintes
            self.ultimo_jogo = {}
            try:
                try:
                    self.ofertas_jogo = savedata.ofertas_tecnico(bytes(car.sf.data), car.fin_off,
                                                                 savedata.nomes_clubes(bytes(car.sf.data)))
                except Exception:
                    log(traceback.format_exc())
                    self.ofertas_jogo = []
                self._partidas = sumulas.partidas(bytes(car.sf.data))
                for p_ in self._partidas:
                    if car.team_id in (p_['mandante'], p_['visitante']):
                        for x in p_['escalacao_mandante'] + p_['escalacao_visitante']:
                            if x['min'] and x['id'] in self.energia:
                                self.ultimo_jogo[x['id']] = p_['data']
            except Exception:
                log(traceback.format_exc())
            self.energia_data = car.date
            for j in el:
                if j['id'] in self.energia:
                    j['energia'] = self.energia_pct(j['id'])
            try:      # contador do próprio jogo: quanto maior, mais tempo sem jogar
                tj = savedata.tempo_jogo(bytes(car.sf.data), ids)
                for j in el:
                    if j['id'] in tj:
                        j['tempo_jogo'] = tj[j['id']]
            except Exception:
                log(traceback.format_exc())
            self.elenco = sorted(el, key=lambda j: savedata.ORDEM_POS.get(j.get('pos'), 99))
            posicao.registrar(self.elenco)
            self._fichas(car, nomes)
            try:
                self.estatisticas = sumulas.do_clube(bytes(car.sf.data), car.team_id, nomes)
            except Exception:
                log(traceback.format_exc())
                self.estatisticas = None
            if self.state is not None:
                self.state['elenco_nomes'] = [j['nome'] for j in el if not j['nome'].startswith('Jogador ')]
        except Exception:
            log(traceback.format_exc())
            self.elenco = []

    # ----- arquivos -----
    def listar_saves(self):
        from core import pescrypt
        out = []
        for p in glob.glob(os.path.join(CFG.get('pasta_saves', ''), '*', 'save', 'ML*')):
            if not re.fullmatch(r'ML[0-9A-F]{8}', os.path.basename(p)):
                continue
            try:
                with open(p, 'rb') as f:
                    head = f.read(8192)
                d = pescrypt.peek(head)
            except Exception:
                continue
            txt = '\n'.join(d)
            m = savedata.DATE_RE.search(txt)
            linhas = txt.split('\n')
            out.append({'caminho': p, 'arquivo': os.path.basename(p), 'nome': d[0] if d else os.path.basename(p),
                        'clube': (linhas[1].split('/')[0].strip() if len(linhas) > 1 else ''),
                        'data': f'{int(m.group(3)):04d}-{int(m.group(2)):02d}-{int(m.group(1)):02d}' if m else None,
                        'salvo_em': time.strftime('%d/%m/%Y %H:%M', time.localtime(os.path.getmtime(p))),
                        'mtime': os.path.getmtime(p)})
        return sorted(out, key=lambda x: -x['mtime'])

    def find_save(self):
        """O save da carreira: o último que o jogo gravou. Um save escolhido na lista vale até o jogo gravar
        outro save depois da escolha (aí o jogador está jogando aquele e o app passa para ele sozinho)."""
        cands = [p for p in glob.glob(os.path.join(CFG.get('pasta_saves', ''), '*', 'save', 'ML*'))
                 if re.fullmatch(r'ML[0-9A-F]{8}', os.path.basename(p))]
        novo = max(cands, key=os.path.getmtime) if cands else None
        esc = CFG.get('save_escolhido')
        if esc and os.path.exists(esc):
            desde = max(CFG.get('save_escolhido_em', 0), os.path.getmtime(esc))
            if not novo or os.path.normcase(novo) == os.path.normcase(esc) or os.path.getmtime(novo) <= desde:
                return esc
            log('o jogo gravou outro save depois do escolhido; passando para', novo)
            CFG.pop('save_escolhido', None)
            CFG.pop('save_escolhido_em', None)
            jsave(os.path.join(DATA, 'config.json'), CFG)
        return novo

    def game_running(self):
        if os.name != 'nt':
            return bool(CFG.get('_sim_jogo_aberto'))          # só para os testes fora do Windows
        c = getattr(self, '_jogo_cache', None)
        if c and time.time() - c[0] < 2:
            return c[1]
        try:
            out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq PES2021.exe', '/NH'], capture_output=True,
                                 text=True, creationflags=0x08000000).stdout
            r = 'PES2021.exe' in out
        except Exception:
            r = False
        self._jogo_cache = (time.time(), r)
        return r

    # ----- segurança das gravações (Etapa 0) -----
    def partida_ao_vivo(self):
        try:
            return bool(self.aovivo.estado().get('ativo'))
        except Exception:
            return False

    def trava_gravacao(self, caminho=None):
        """Motivo para não gravar no save agora (ou None). Com uma partida em andamento o jogo segura a
        carreira na memória e grava por cima depois: o app espera o fim do jogo e tenta de novo sozinho."""
        if so_leitura.ATIVO:
            return so_leitura.MOTIVO
        if self.partida_ao_vivo():
            return 'Partida em andamento no PES: o app grava no save quando o jogo acabar.'
        return None

    def estado_gravacao(self):
        """Selo do topo da tela."""
        aberto = self.game_running()
        teste = self.no_slot_teste()
        if so_leitura.ATIVO:
            s = {'cor': 'azul', 'texto': ('PES aberto · ' if aberto else '') + 'Só leitura: o app não grava no save nem no jogo',
                 'so_leitura': True}
        elif self.partida_ao_vivo():
            s = {'cor': 'vermelho', 'texto': 'Partida em andamento · gravação em espera'}
        elif aberto or self.vivo_estado().get('aberto'):
            v = self.vivo_estado()
            if v.get('pronto'):
                s = {'cor': 'verde', 'texto': 'PES aberto · o app aplica na hora'}
            elif v.get('aberto'):
                s = {'cor': 'ambar', 'texto': 'PES aberto · carregue a carreira: o app acha ela na memória sozinho'}
            else:
                s = {'cor': 'ambar', 'texto': 'Jogo aberto · o que o app gravar vale ao recarregar a carreira'}
            aberto = True
        else:
            s = {'cor': 'verde', 'texto': 'Jogo fechado · gravação liberada'}
        s.update(jogo_aberto=aberto, teste=teste, slot=os.path.basename(self.save_path) if self.save_path else None)
        return s

    def exigir_jogo_fechado(self, oque):
        if self.game_running():
            raise ValueError(f'Salve a carreira no PES e feche o jogo antes de {oque}. Com o jogo aberto ele pode gravar por cima.')

    def backups_view(self):
        bks = savedata.listar_backups(os.path.join(DATA, 'backups_save'))
        atual = os.path.basename(self.save_path) if self.save_path else None
        for b in bks:
            b['deste_save'] = (b.get('arquivo') == atual) if b.get('arquivo') else None
        return bks

    def restaurar_backup(self, bk_id):
        self.exigir_jogo_fechado('desfazer uma gravação')
        if not self.save_path:
            raise ValueError('O app ainda não leu o save.')
        info = next((b for b in self.backups_view() if b['id'] == bk_id), None)
        if not info:
            raise ValueError('Essa cópia não existe mais.')
        if info.get('arquivo') and info['arquivo'] != os.path.basename(self.save_path):
            raise ValueError(f"Essa cópia é do arquivo {info['arquivo']}, não do save que o app está usando agora.")
        if self.career and info.get('carreira') and info['carreira'] != self.career.slot_name:
            raise ValueError(f"Essa cópia é da carreira \"{info['carreira']}\", não da atual.")
        savedata.restaurar_backup(os.path.join(DATA, 'backups_save'), bk_id, self.save_path, log)
        self.save_mtime = None          # relê na próxima volta
        self.state.setdefault('restauracoes', []).append({'em': time.strftime('%Y-%m-%d %H:%M'), 'copia': bk_id,
                                                          'data_jogo': info.get('data_jogo')})
        self.persist()

    # ----- painel pré-jogo no PES (overlay do Sider) -----
    def briefing_texto(self):
        st = self.state or {}
        if not st.get('data'):
            return ''
        hoje = sim.s2d(st['data'])
        L = []
        a = getattr(self, 'analise_adv', None)
        prox = (st.get('proximos') or [None])[0]
        if a:
            casa = a.get('casa')
            br = '/'.join(reversed(str(a.get('data') or '').split('-')))
            adv = (getattr(self, 'names', None) or {}).get(a.get('adv')) or a['nome']
            L.append(f"PRÓXIMO JOGO: {CFG.get('clube') or self.clube()} {'x' if casa else '(fora) x'} {adv} · {br}")
            f = ''.join(a.get('forma') or [])
            L.append(f"Adversário: forma {f or '—'} · marca {str(a.get('gols_marcados', '—')).replace('.', ',')} e sofre "
                     f"{str(a.get('gols_sofridos', '—')).replace('.', ',')} por jogo")
            if a.get('perigo'):
                L.append('Perigo: ' + ', '.join(f"{x['nome']} ({x['gols']}G {x['assist']}A)" for x in a['perigo']))
            if a.get('suspensos') or a.get('pendurados'):
                L.append(('Suspensos deles: ' + ', '.join(a['suspensos']) + '   ' if a.get('suspensos') else '') +
                         ('Pendurados: ' + ', '.join(a['pendurados']) if a.get('pendurados') else ''))
            for d in (a.get('dicas') or [])[:2]:
                L.append('Comissão: ' + d)
            try:
                T = getattr(self, 'todos_jogo', None)
                df = mundo_vivo.desfalques(T, a.get('adv'), self._info_jogadores()) if T else None
                if df and df['lesionados']:
                    L.append('Lesionados deles: ' + ', '.join(f"{x['nome']} ({x['dias']}d)" for x in df['lesionados'][:4]))
                if df and df['em_baixa']:
                    L.append('Em baixa: ' + ', '.join(x['nome'] for x in df['em_baixa'][:4]))
                if df and df['cansados']:
                    L.append('Cansados: ' + ', '.join(f"{x['nome']} ({x['energia']}%)" for x in df['cansados'][:4]))
            except Exception:
                pass
        elif prox:
            L.append('PRÓXIMO JOGO: ' + str(prox.get('data', '')))
        try:
            mv = self.museu_view() or {}
            if mv.get('carrascos_prox'):
                L.append('Carrasco histórico: ' + ', '.join(f"{c['nome']} ({c['gols']} gols contra nós)" for c in mv['carrascos_prox'][:3]))
        except Exception:
            pass
        md = st.get('matchday') or {}
        if md.get('clima'):
            L.append('Clima: ' + md['clima']['texto'] + ''.join(' · ' + a for a in md['clima'].get('alertas', [])))
        if md.get('torcida'):
            L.append(md['torcida']['texto'])
        if md.get('arbitro'):
            L.append('Árbitro: ' + md['arbitro']['texto'])
        dm = medico.view(st, hoje, {j['id'] for j in (self.elenco or [])} or None).get('ativos') or []
        if dm:
            L.append('DM: ' + ', '.join(f"{x['jogador']} (até {'/'.join(reversed(x['volta'].split('-')))[:5]})" for x in dm[:6]))
        cans = sorted(((self.energia_pct(j['id']), j) for j in (self.elenco or [])), key=lambda t: (t[0] is None, t[0] or 0))
        cans = [f"{self._nome(j['id'])} {round(e)}%" for e, j in cans if e is not None and e < 70][:6]
        if cans:
            L.append('Cansados: ' + ', '.join(cans))
        esc = self.escalacao or {}
        b = self._bola_view(esc) if esc.get('bola') else None
        if b:
            c = {x['k']: x['nome'] for x in b['campos']}
            L.append(f"Capitão: {c.get('capitao') or '—'} · Pênalti: {c.get('penalti') or '—'} · "
                     f"Falta: {c.get('falta_longa') or '—'} · Escanteios: {c.get('esc_esq') or '—'}")
        return '\n'.join(L)

    def matchday_atualizar(self):
        """Clima do próximo jogo (StadiumServer), torcida única e rivalidades (crowd_behavior) e tabela real
        para o público (crowd_standings.csv). Só escreve arquivos de configuração dos módulos do patch."""
        st = self.state or {}
        pj = CFG.get('pasta_jogo') or ''
        prox = next((p for p in (st.get('proximos') or []) if not p.get('jogada')), None)
        md = {'proximo': prox}
        if prox:
            nomes = getattr(self, 'names', None) or {}
            mand = nomes.get(prox['m']) or prox.get('mn', '')
            md['clima'] = matchday.clima_partida(mand, prox['data'], f"{prox['m']}x{prox['v']}")
            md['arbitro'] = matchday.arbitro(prox['data'], f"{prox['m']}x{prox['v']}", eh_classico=int(prox['v'] if int(prox['m']) == int(self.tid() or 0) else prox['m']) in set(self.rivais_ids()))
            if self.state is not None:
                arb = self.state.setdefault('arbitros', {})
                arb[prox['data']] = md['arbitro']['perfil']
                for k in sorted(arb)[:-30]:
                    arb.pop(k, None)
            loc_m = cidades.do_time(mand)
            loc_c = cidades.do_time(self.clube())
            md['fora'] = int(prox['m']) != int(self.tid() or 0)
            md['distancia_km'] = cidades.distancia_km(loc_c, loc_m) if md['fora'] else 0
            ant = (st.get('matchday') or {}).get('clima_arquivo')
            arq = None
            if pj and CFG.get('matchday_clima', True):
                est = ingame.estadio_do_time(pj, prox['m'])
                arq = matchday.gravar_clima(est and est['pasta'], md['clima'])
            if ant and ant != arq:
                matchday.apagar_clima(ant)
            md['clima_arquivo'] = arq
            md['clima_no_jogo'] = bool(arq)
        try:
            self._torcida_na_moral(st, prox)
        except Exception:
            log(traceback.format_exc())
        if pj and CFG.get('matchday_torcida', True):
            try:
                bloco, regra = matchday.bloco_torcida(self.tid(), self.clube(), prox, self.rivais_ids(),
                                                      getattr(self, 'names', {}) or {}, self._publico_prox(prox))
                md['torcida'] = regra
                md['torcida_no_jogo'] = matchday.gravar_ini_torcida(pj, bloco)
                tab = st.get('tabela') or {}
                linhas = tab.get('linhas') if isinstance(tab, dict) else None
                if linhas:
                    fm = matchday.formas(getattr(self, '_partidas', None) or [])
                    md['tabela_no_jogo'] = matchday.gravar_csv(pj, matchday.csv_tabela(linhas, fm))
            except Exception:
                log(traceback.format_exc())
        try:
            self.fadiga_atualizar(md, prox)
        except Exception:
            log(traceback.format_exc())
        if self.state is not None:
            self.state['matchday'] = md
        return md

    def _torcida_na_moral(self, st, prox):
        """4.40: perto de um jogo em casa, o humor da torcida chega ao vestiário (e à seta do PES pela sincronização):
        estádio em festa (≥85) dá +1 ao grupo; arquibancada na bronca (≤25) dá −1. Uma vez por jogo."""
        if not prox or not st or not st.get('data') or int(prox['m']) != int(self.tid() or 0):
            return
        dias = (sim.s2d(prox['data']) - sim.s2d(st['data'])).days
        chave = f"{prox['data']}|{prox['v']}"
        if not 0 <= dias <= 2 or st.get('torcida_moral') == chave:
            return
        tor = (st.get('mundo') or {}).get('torcida', 60)
        if tor >= 85:
            gestao.moral_ajuste(st, '*', 1, st['data'], f'torcida em festa para o jogo em casa ({tor}/100)', 3)
        elif tor <= 25:
            gestao.moral_ajuste(st, '*', -1, st['data'], f'pressão da arquibancada ({tor}/100)', 3)
        else:
            return
        st['torcida_moral'] = chave
        log('torcida na moral do grupo:', tor, chave)

    def _publico_prox(self, prox):
        """Público do próximo jogo no estádio do PES: em casa pela faixa de preço da bilheteria e pelo humor da
        torcida; fora, quantos torcedores viajam (humor e distância)."""
        st = self.state or {}
        if not prox or not CFG.get('publico_no_jogo', True):
            return None
        tor = (st.get('mundo') or {}).get('torcida', 60)
        if int(prox['m']) == int(self.tid()):
            b = bilheteria._cfg(st)
            fx = b['escolhas'].get(prox['data'], 'padrao')
            pub = bilheteria.publico(st, fx, tor < 30, tor >= 75, tor)
            pct = 100 * pub / max(1, b['capacidade'])
            cs = (st.get('mecanicas') or {}).get('classico_semana') or {}
            if cs.get('data') == prox['data']:
                pct += 12                  # clássico enche o estádio
            return {'base_home': max(10, min(100, round(pct)))}
        km = cidades.distancia_km(cidades.do_time(self.clube()) or {}, cidades.do_time(prox.get('mn', '')) or {}) or 0
        return {'base_away': max(5, min(100, round(20 + tor * 0.7 - km / 60)))}

    def _cargas(self):
        """Carga ambiental de cada jogo já disputado pelo clube (recalculada: o clima é sorteio fixo)."""
        st = self.state or {}
        tid = self.tid()
        nomes = getattr(self, 'names', None) or {}
        lg = st.get('logistica') or {}
        out = {}
        for p in getattr(self, '_partidas', None) or []:
            if tid in (p['mandante'], p['visitante']):
                out[p['data']] = fadiga.carga_jogo(self.clube(), nomes.get(p['mandante'], ''), p['data'],
                                                   f"{p['mandante']}x{p['visitante']}", p['mandante'] != tid,
                                                   lg.get(p['data'], 'comercial'))
        return out

    def fadiga_atualizar(self, md, prox):
        st = self.state
        if st is None or not st.get('data'):
            return
        hoje = sim.s2d(st['data'])
        tid = self.tid()
        riscos = fadiga.estado_jogadores(getattr(self, '_partidas', None) or [], tid, self.elenco or [], hoje, self._cargas(),
                                        st.get('energia_partidas'))
        F = st.setdefault('fadiga', {})
        md['riscos'] = sorted(riscos.values(), key=lambda r: ({'vermelho': 0, 'amarelo': 1, 'verde': 2}[r['nivel']], -r['seq'], -r['min14']))
        if not prox:
            return
        nomes = getattr(self, 'names', None) or {}
        lg = (st.get('logistica') or {}).get(prox['data'], 'comercial')
        fora = int(prox['m']) != int(tid)
        cp = fadiga.carga_jogo(self.clube(), nomes.get(prox['m']) or prox.get('mn', ''), prox['data'],
                               f"{prox['m']}x{prox['v']}", fora, lg)
        md['carga_prox'] = {k: v for k, v in cp.items() if k != 'clima'}
        md['altitude_energia'] = dict(zip(('teto', 'motivo'), fadiga.teto_altitude(cp)))
        md['logistica'] = {'escolha': lg if fora else None, 'fora': fora, 'km': cp['km'], 'altitude': cp['altitude'],
                           'opcoes': {k: {**v, 'custo': fadiga.custo_logistica(cp['km'], k)} for k, v in fadiga.LOGISTICA.items()
                                      if k != 'aclimatacao' or cp['altitude'] >= 2500}}
        if fora and prox['data'] not in (st.get('logistica') or {}) and CFG.get('viagem_auto', True):
            try:
                tit = [x['id'] for x in ((self.escalacao_view() or {}).get('titulares') or []) if x.get('id')]
                orc = ((self.career.money() if self.career else {}) or {}).get('orc_transf')
                seg = sorted(p_['data'] for p_ in (st.get('proximos') or [])[1:2])
                dias_p = (sim.s2d(seg[0]) - sim.s2d(prox['data'])).days if seg else None
                meu = cidades.do_time(self.clube()) or {}
                tipo, motivo = fadiga.decidir_logistica(cp['km'], cp['altitude'], meu.get('altitude'), riscos, tit, orc, dias_p)
                st.setdefault('logistica', {})[prox['data']] = tipo
                st.setdefault('logistica_auto', {})[prox['data']] = motivo
                valor = fadiga.custo_logistica(cp['km'], tipo)
                st.setdefault('debitos', []).append({'data': st.get('data'), 'valor': valor, 'status': 'pendente',
                                                     'motivo': f"viagem: {fadiga.LOGISTICA[tipo]['nome'].lower()}",
                                                     'origem': 'logistica'})
                if tipo == 'aclimatacao':
                    gestao.moral_ajuste(st, '*', -1, st.get('data'), 'semana fora para aclimatação', 7)
                self._msg_app(f'Diretor de futebol · {self.clube()}', f"Viagem para {nomes.get(prox['m']) or prox.get('mn', '')}",
                              f"Já organizei a viagem: {fadiga.LOGISTICA[tipo]['nome'].lower()} ({mundo.eur_mi(valor)}). "
                              f"Motivo: {motivo}. Se quiser outra opção, troque na aba Jogo > Viagem (a diferença volta ao orçamento).")
                lg = tipo
                cp = fadiga.carga_jogo(self.clube(), nomes.get(prox['m']) or prox.get('mn', ''), prox['data'],
                                       f"{prox['m']}x{prox['v']}", fora, lg)
                md['carga_prox'] = {k: v for k, v in cp.items() if k != 'clima'}
                md['altitude_energia'] = dict(zip(('teto', 'motivo'), fadiga.teto_altitude(cp)))
                md['logistica']['escolha'] = tipo
            except Exception:
                log(traceback.format_exc())
        md['logistica']['motivo_auto'] = (st.get('logistica_auto') or {}).get(prox['data'])
        F['altitude_prox'] = {'data': prox['data'], **md['altitude_energia']}
        # dia de jogo, PES aberto: o desgaste do app vira energia de verdade em campo (só baixa, uma vez por jogo)
        try:
            viva = getattr(self, 'energia_viva', None) or {}
            if viva and st.get('data') == prox['data'] and CFG.get('fadiga_energia', True) \
                    and (st.get('fadiga') or {}).get('energia_jogo') != prox['data']:
                teto = {'vermelho': 80, 'amarelo': 90}
                t_alt, _m = fadiga.teto_altitude(cp)        # 4.44: altitude limita o elenco todo
                pend = st.setdefault('energia_vivo', {})
                for pid, r in riscos.items():
                    t = min(x for x in (teto.get(r['nivel']), t_alt, 101) if x)
                    if t <= 100 and viva.get(pid) is not None and viva[pid] > t:
                        pend[str(pid)] = t
                F['energia_jogo'] = prox['data']
                if pend:
                    log('fadiga: energia de jogo para o PES', pend)
        except Exception:
            log(traceback.format_exc())
        for r in md['riscos']:
            r['prob'] = fadiga.prob_lesao(r, cp['fator_alt']) if r['nivel'] == 'vermelho' else None
        snap = {str(k): v for k, v in riscos.items()}
        snap['_fator_alt'] = cp['fator_alt']
        # 4.30: gramado ruim em casa aumenta o risco de lesão muscular (vai para o PES pelo DM)
        cond_g = (st.get('gramado') or {}).get('cond', 80)
        snap['_fator_gram'] = (1.6 if cond_g < 20 else 1.3 if cond_g < 35 else 1.0) if not fora else 1.0
        F.setdefault('antes', {})[prox['data']] = snap
        tit = [x['id'] for x in ((self.escalacao_view() or {}).get('titulares') or []) if x.get('id')]
        f, mot = fadiga.forca_adversario(riscos, tit, cp)
        try:
            sug = (getattr(self, 'dossie', None) or {}).get('sugestao') or []
            nf, nmot = mecanicas.forca_nossa(st, prox, self.tid(), self.rivais_ids(), sug)
        except Exception:
            log(traceback.format_exc())
            nf, nmot = 0, []
        pj = CFG.get('pasta_jogo') or ''
        ligado = CFG.get('forca_no_jogo', True)
        md['forca'] = {'valor': f, 'motivos': mot, 'ligado': ligado, 'nossa': nf, 'motivos_nossa': nmot}
        if pj and not so_leitura.ATIVO and os.path.isdir(os.path.join(pj, 'modules')):
            if ligado:
                forca.instalar(pj, os.path.join(DATA, 'backups_save'), log)
                casa_f, fora_f = (nf, f) if not fora else (f, nf)
                md['forca']['no_jogo'] = forca.gravar(pj, prox['m'], prox['v'], casa_f, fora_f)
            else:
                forca.desinstalar(pj)

    def _receita(self, valor, motivo):
        """Dinheiro que entra no orçamento de transferências (vai para o save com os outros lançamentos do app)."""
        if valor and self.state is not None:
            self.state.setdefault('debitos', []).append({'data': self.state.get('data'), 'valor': -int(valor),
                                                         'motivo': motivo, 'status': 'pendente', 'receita': True})

    def _msg_app(self, de, assunto, texto, tipo='diretoria'):
        st = self.state
        st.setdefault('mensagens', []).append({
            'id': self.engine._id() if self.engine else f'm{int(time.time() * 1000)}', 'data': st.get('data'),
            'empresa': '__diretoria__', 'de': de, 'assunto': assunto, 'texto': texto, 'tipo': tipo,
            'oferta_id': None, 'lida': False})

    def tribunal_dossie(self, st, todas, nomes_cl, hoje, car):
        """Abre processos por vermelho direto, julga os vencidos, monta o dossiê e confere a carta tática."""
        nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000'))
        tid = self.tid()
        hoje_s = str(hoje)
        for p in tribunal.detectar(st, todas, tid, nj, nomes_cl):
            self._msg_app('Departamento jurídico', f"Processo no tribunal: {p['jogador']}",
                          f"{p['jogador']} foi expulso direto contra {p['adversario']} e vai a julgamento. Escolha a defesa "
                          f"na aba Jogo > Tribunal antes do próximo jogo; sem escolha, vai a defesa do clube.")
        for p in tribunal.julgar_vencidos(st, st.get('proximos') or [], hoje_s):
            self._msg_app('Departamento jurídico', f"Julgamento: {p['jogador']}", f"{p['jogador']}: {p['resultado']}.")
        prox = next((p for p in (st.get('proximos') or []) if not p.get('jogada')), None)
        self.dossie = None
        if prox:
            adv = prox['v'] if int(prox['m']) == int(tid) else prox['m']
            meus = dossie.provaveis(todas, tid)
            fich = lambda pid: jogadores.ficha(savedata.FICHAS.get(pid))
            self.dossie = dossie.montar(todas, adv, (self.names or {}).get(adv) or f'Time {adv}', meus, nj, fich)
            if self.dossie:
                self.dossie['data'] = prox['data']
        for ev in fadiga.rolar_lesoes(st, todas, tid, hoje if not isinstance(hoje, str) else sim.s2d(hoje)):
            self._msg_app('Departamento médico', f"Lesão muscular: {ev['jogador']}", ev['texto'], 'medico')
        try:
            bilheteria.definir_capacidade(st, self.clube())
            bilheteria.iniciar_socios(st, (st.get('dinheiro') or {}).get('rec_socios'))
            st.setdefault('bilheteria', {}).setdefault('desde', hoje_s)
            lanc = bilheteria.processar(st, todas, tid, hoje_s, self.rivais_ids())
            for b_ in lanc:
                self._msg_app('Marketing', f"Bilheteria: {b_['publico']:,} torcedores".replace(',', '.'),
                              f"Jogo de {b_['data']} ({b_['placar']}), faixa {bilheteria.FAIXAS[b_['faixa']]['nome']}: "
                              f"humor da torcida {'+' if b_['humor'] > 0 else ''}{b_['humor']}.")
            rm = bilheteria.receita_mensal(st, hoje_s)
            if rm:
                self._msg_app('Marketing', 'Sócios: balanço do mês',
                              f"Temos {st['bilheteria']['socios']:,} sócios. A diferença para o começo "
                              f"{'rendeu' if rm > 0 else 'custou'} {sim.fmt_eur(abs(rm))} no mês.".replace(',', '.'))
            if any(b_.get('diferenca') for b_ in lanc) or rm:
                self.aplicar_creditos()
        except Exception:
            log(traceback.format_exc())
        try:
            museu.registrar(st, todas, tid, nj, nomes_cl)
        except Exception:
            log(traceback.format_exc())
        for c in dossie.conferir_cartas(st, todas, tid):
            if c['resultado'] == 'funcionou':
                gestao.moral_ajuste(st, '*', 1, hoje_s, f"plano tático cumprido ({dossie.CARTAS[c['carta']][0]})", 10)
            self._msg_app('Comissão técnica', 'Plano tático: ' + c['resultado'],
                          f"{dossie.CARTAS[c['carta']][0]} contra {c.get('adv', 'o adversário')}: {c['placar']}. "
                          + ('O grupo ganhou confiança.' if c['resultado'] == 'funcionou' else 'Fica a lição para o próximo.'))

    def museu_view(self):
        st = self.state or {}
        if not st:
            return None
        prox = next((p for p in (st.get('proximos') or []) if not p.get('jogada')), None)
        adv_ids = None
        if prox and self.career is not None:
            try:
                d = bytes(self.career.sf.data)
                adv = prox['v'] if int(prox['m']) == int(self.tid()) else prox['m']
                adv_ids = savedata.elenco(d, savedata.team_index(d, adv))
            except Exception:
                adv_ids = None
        v = museu.view(st, prox, adv_ids)
        try:
            v['analise'] = museu.analise(getattr(self, '_partidas', None) or [], self.tid(), self.elenco or [])
        except Exception:
            log(traceback.format_exc())
        return v

    def bilheteria_view(self):
        st = self.state or {}
        prox = next((p for p in (st.get('proximos') or []) if not p.get('jogada')), None)
        return bilheteria.view(st, prox, self.tid() or 0) if st else None

    def tribunal_view(self):
        return tribunal.view(self.state or {})

    def dossie_view(self):
        d = getattr(self, 'dossie', None)
        if not d:
            return None
        esc = next((c for c in ((self.state or {}).get('dossie') or {}).get('cartas_escolhidas', [])
                    if c['data'] == d.get('data')), None)
        return {**d, 'carta_escolhida': esc and esc['carta']}

    def matchday_view(self):
        st = self.state or {}
        md = dict(st.get('matchday') or {})
        md.pop('clima_arquivo', None)
        return md

    def briefing_gravar(self):
        pj = CFG.get('pasta_jogo')
        if not pj or not os.path.isdir(pj):
            return
        try:
            self.matchday_atualizar()
        except Exception:
            log(traceback.format_exc())
        if so_leitura.ATIVO:          # 5.0: o resumo para o jogo (pasta GOGOSZ\AppCarreira) fica de fora
            return
        txt = self.briefing_texto()
        pasta = os.path.join(pj, 'GOGOSZ', 'AppCarreira')
        os.makedirs(pasta, exist_ok=True)
        arq = os.path.join(pasta, 'briefing.txt')
        try:
            if os.path.exists(arq) and open(arq, encoding='utf-8').read() == txt:
                return
            tmp = arq + '.tmp'
            open(tmp, 'w', encoding='utf-8').write(txt)
            os.replace(tmp, arq)
        except OSError as e:
            log('não gravou o painel pré-jogo:', e)

    def sistema_view(self):
        pj = CFG.get('pasta_jogo') or ''
        mods = []
        try:
            for ln in open(os.path.join(pj, 'sider.ini'), encoding='utf-8', errors='replace'):
                m_ = re.match(r'\s*lua\.module\s*=\s*"([^"]+)"', ln)
                if m_:
                    mods.append({'nome': m_.group(1), 'nosso': m_.group(1).startswith('AppCarreira')})
        except OSError:
            pass
        jv = jogovivo.situacao(CFG.get('pasta_jogo', '')) if CFG.get('pasta_jogo') else {}
        vivo = {**self.vivo_estado(), 'fila': len((self.state or {}).get('vivo_fila') or []),
                'hist': ((self.state or {}).get('vivo_hist') or [])[-6:][::-1],
                'data_jogo': (getattr(self, 'vivo_lido', None) or {}).get('data'),
                'datas_jogo': (getattr(self, 'vivo_lido', None) or {}).get('datas')}
        return {'memoria': jv, 'vivo': vivo, 'gravacao': self.estado_gravacao(), 'backups': self.backups_view(), 'slots': self.slots_view(),
                'modulos': mods,
                'briefing': self.briefing_texto(), 'aovivo': self.aovivo.estado(self.names),
                'restauracoes': (self.state or {}).get('restauracoes', [])[-5:][::-1],
                'backup': {**(CFG.get('backup_ultimate') or {}), 'rodando': _BACKUP['rodando']},
                'janela_pes': {**janela_pes.estado(), 'ligado': bool(CFG.get('pes_sem_borda')),
                               'admin': janela_pes.ajudante_estado(), 'admin_ligado': bool(CFG.get('pes_sem_borda_admin'))}}

    # ----- espaço de teste (Etapa 0, regra 2) -----
    def no_slot_teste(self, caminho=None):
        caminho = caminho or self.save_path
        return bool(caminho and CFG.get('slot_teste') and os.path.basename(caminho) == CFG['slot_teste'])

    def slots_view(self):
        pasta = os.path.dirname(self.save_path) if self.save_path else None
        lista = {os.path.basename(x['caminho']): x for x in self.listar_saves()
                 if not pasta or os.path.normcase(os.path.dirname(x['caminho'])) == os.path.normcase(pasta)}
        out = []
        for i in range(8):
            nome = f'ML{i:08X}'
            x = lista.get(nome)
            out.append({'arquivo': nome, 'espaco': i + 1, 'existe': bool(x), 'nome': (x or {}).get('nome'),
                        'clube': (x or {}).get('clube'), 'data': (x or {}).get('data'), 'salvo_em': (x or {}).get('salvo_em'),
                        'atual': bool(self.save_path) and os.path.basename(self.save_path) == nome,
                        'principal': CFG.get('slot_principal') == nome, 'teste': CFG.get('slot_teste') == nome})
        return {'pasta': pasta, 'espacos': out, 'teste': CFG.get('slot_teste'), 'principal': CFG.get('slot_principal'),
                'no_teste': self.no_slot_teste(), 'confirmadas': CONFIRMADAS_NO_JOGO + CFG.get('gravacoes_confirmadas', [])}

    def criar_slot_teste(self, destino):
        """Copia o save da carreira atual para outro espaço e passa o app para ele."""
        self.exigir_jogo_fechado('criar o espaço de teste')
        if not re.fullmatch(r'ML0000000[0-7]', destino or ''):
            raise ValueError('Espaço inválido.')
        if not self.save_path or not self.state_path:
            raise ValueError('O app ainda não leu o save da carreira.')
        if self.no_slot_teste():
            raise ValueError('O app já está no espaço de teste. Volte para a carreira principal antes.')
        origem = self.save_path
        if os.path.basename(origem) == destino:
            raise ValueError('Esse é o espaço da sua carreira. Escolha outro.')
        alvo = os.path.join(os.path.dirname(origem), destino)
        bdir = os.path.join(DATA, 'backups_save')
        os.makedirs(bdir, exist_ok=True)
        if os.path.exists(alvo):          # guarda o que havia no espaço escolhido
            shutil.copy2(alvo, os.path.join(bdir, f'espaco_{destino}_{time.strftime("%Y%m%d_%H%M%S")}.bak'))
            for velho in sorted(glob.glob(os.path.join(bdir, 'espaco_*.bak')), key=os.path.getmtime)[:-3]:
                try:
                    os.remove(velho)
                except OSError:
                    pass
        self.persist()
        shutil.copyfile(origem, alvo)
        # a carreira de teste tem a própria ficha do app (começa igual à verdadeira)
        teste_json = self.career_state_path(self.career.slot_name + TESTE_SUFIXO, self.career.team_id)
        shutil.copyfile(self.state_path, teste_json)
        CFG['slot_teste'] = destino
        CFG['slot_teste_nome'] = self.career.slot_name
        CFG['slot_principal'] = os.path.basename(origem)
        CFG['save_escolhido'] = alvo
        CFG['save_escolhido_em'] = time.time()
        jsave(os.path.join(DATA, 'config.json'), CFG)
        log('espaço de teste criado:', origem, '->', alvo)
        self.save_path = None; self.save_mtime = None; self.state = None; self.state_path = None
        self.engine = None; self.career = None

    def voltar_slot_principal(self):
        p = CFG.get('slot_principal')
        if not p or not self.save_path:
            raise ValueError('Não há espaço de teste em uso.')
        self.persist()
        CFG['save_escolhido'] = os.path.join(os.path.dirname(self.save_path), p)
        CFG['save_escolhido_em'] = time.time()
        jsave(os.path.join(DATA, 'config.json'), CFG)
        self.save_path = None; self.save_mtime = None; self.state = None; self.state_path = None
        self.engine = None; self.career = None

    def gravacao_liberada(self, tipo):
        """Gravação nova (ainda não testada no jogo): só no espaço de teste até você confirmar que funcionou."""
        if so_leitura.ATIVO:
            raise ValueError(so_leitura.MOTIVO)
        if tipo in CONFIRMADAS_NO_JOGO or tipo in CFG.get('gravacoes_confirmadas', []) or self.no_slot_teste():
            return
        raise ValueError('Essa gravação ainda não foi testada no jogo. Crie o espaço de teste na aba Sistema, '
                         'grave lá, carregue esse espaço no PES e confira. Depois marque "Funcionou no jogo".')

    def career_state_path(self, slot_name, team_id=None):
        """Arquivo do app para esta carreira. O nome vem do save ("Liga Master 03"), mas o jogo pode ter dois
        saves com o mesmo nome e clubes diferentes: nesse caso o clube entra no nome do arquivo."""
        safe = re.sub(r'[^\w\- ]', '_', slot_name).strip() or 'carreira'
        os.makedirs(os.path.join(DATA, 'carreiras'), exist_ok=True)
        base = os.path.join(DATA, 'carreiras', safe + '.json')
        if not team_id:
            return base
        alt = os.path.join(DATA, 'carreiras', f'{safe} - {team_id}.json')
        if os.path.exists(alt):
            return alt
        if not os.path.exists(base):
            return base
        dono = (self.state or {}).get('time_id') if self.state_path == base else jload(base, {}).get('time_id')
        return base if not dono or dono == team_id else alt

    def persist(self):
        if self.state is not None:
            self._limpar_mensagens()
            jsave(self.state_path, self.state)

    def _limpar_mensagens(self, manter=10):
        """Caixa de mensagens: as 10 mais recentes, as não lidas (até 30) e as que têm proposta aberta para responder."""
        ms = self.state.get('mensagens')
        if not ms or len(ms) <= manter:
            return
        abertas = {o['id'] for o in self.state.get('ofertas', []) if o.get('status') in ('aberta', 'aguardando')}
        ult = ms[-manter:]
        # 4.52.1: mensagem ainda não lida também fica (antes sumia se chegassem 10 novas antes de você abrir)
        guardar = [m for m in ms[:-manter] if m.get('oferta_id') in abertas or not m.get('lida')][-30:]
        self.state['mensagens'] = guardar + ult

    # ----- leitura do save -----
    def tick(self):
        try:
            self.kits_conferir()
        except Exception:
            log(traceback.format_exc())
        if (self.state or {}).get('vivo_fila'):
            try:
                with LOCK:
                    self.vivo_conferir()
                    self.persist()
            except Exception:
                log(traceback.format_exc())
        try:
            with LOCK:
                self.vivo_leitura()
                self.avisos_gravar()
                self.cards_auxiliar()
                self.lista_venda_sincronizar()
        except Exception:
            log(traceback.format_exc())
        path = self.find_save()
        if not path:
            self.status['erro'] = 'Não encontrei o save do Master League. Confira a pasta de saves.'
            return
        m = os.path.getmtime(path)
        if path == self.save_path and m == self.save_mtime and self.career is not None:
            # só o elenco foi salvo ("Dados do time"): relê moral e contratos sem esperar o save da carreira
            us = glob.glob(os.path.join(os.path.dirname(path), 'USERT*'))
            um = max(map(os.path.getmtime, us)) if us else None
            if um and um != getattr(self, '_usert_mtime', None):
                if getattr(self, '_usert_mtime', None) is not None:
                    with LOCK:
                        self.ler_elenco(self.career)
                    log('dados do time relidos (elenco salvo no jogo)')
                self._usert_mtime = um
            if self._esc_pendente and time.time() >= getattr(self, '_prox_tentativa', 0):
                with LOCK:
                    self.escalacao_processar(self.career)
                    self.persist()
            # decisões novas do app (coletiva, imprensa, DM...) vão para o jogo sem esperar o próximo save
            if self.state and any(not a.get('jogo') for a in (self.state.get('gestao') or {}).get('moral_aj', [])) or \
                    any(e.get('tipo') == 'lesao' and not e.get('no_jogo') and e.get('volta', '') > (self.state or {}).get('data', '')
                        and (e.get('no_jogo_tent') or 0) < 3 for e in ((self.state or {}).get('gestao') or {}).get('eventos', [])):
                with LOCK:
                    try:
                        self.sincronizar_jogo()
                    except Exception:
                        log(traceback.format_exc())
                    self.persist()
            # renovação acertada pelo diretor ainda não gravada
            if any(r.get('status') == 'renovado' and not r.get('no_jogo') and r.get('anos')
                   for r in ((self.state or {}).get('elenco_gestao') or {}).get('renovacoes', [])):
                try:
                    with LOCK:
                        self.renovacoes_no_jogo()
                        self.persist()
                except Exception:
                    log(traceback.format_exc())
            m_ = (self.state or {}).get('mercado') or {}
            if any(n.get('status') in ('acertada', 'pronta') and not n.get('no_jogo') for n in m_.get('negociacoes', [])) or \
                    any(p.get('status') in ('aprovada', 'pronta') and not p.get('no_jogo') for p in m_.get('propostas', [])) or \
                    any(e.get('status') in ('acertado', 'pronta') and not e.get('no_jogo')
                        for e in ((self.state or {}).get('elenco_gestao') or {}).get('emprestimos', [])):
                try:
                    with LOCK:
                        self.transferencias_no_jogo()
                        self.persist()
                except Exception:
                    log(traceback.format_exc())
            if self.mercado_ligado() and set(((self.state or {}).get('mercado') or {}).get('listados') or []) != set((self.state or {}).get('lista_save_quer') or []):
                try:
                    with LOCK:
                        self.lista_venda_no_save()
                        self.persist()
                except Exception:
                    log(traceback.format_exc())
            # afastamento novo do app (indisciplina, problema pessoal...) tira o jogador do plano de jogo na hora
            try:
                car_ = self.career
                if self.escalacao and CFG.get('escalacao_auto', True) and car_ and car_.date and self.state:
                    f_ = self._indisponivel_fn(car_.date)
                    ant_ = set(self.state.get('escalacao_afastados') or [])
                    if any(p and p not in ant_ and f_(p) for p in self.escalacao['vagas']):
                        with LOCK:
                            self.escalacao_processar(car_)
                            self.persist()
            except Exception:
                log(traceback.format_exc())
            # save não mudou: se ficou crédito/multa pendente (ex.: falha ao gravar), tenta de novo
            if time.time() >= getattr(self, '_prox_tentativa', 0) and self.engine and self.career and (self.engine.pagamentos_pendentes() or any(
                    x['status'] == 'pendente' for x in (self.state or {}).get('multas', []) + (self.state or {}).get('debitos', []))
                    or (self.state or {}).get('energia_pend') or (self.state or {}).get('energia_set')):
                with LOCK:
                    self.aplicar_creditos()
                    self.persist()
            return
        # espera o jogo terminar de gravar (tamanho estável)
        s1 = os.path.getsize(path); time.sleep(1.5)
        if os.path.getsize(path) != s1 or os.path.getmtime(path) != m:
            return
        self.status['lendo'] = True
        try:
            car = savedata.Career(path, CFG.get('time_id'), self.resolver_time)
        except Exception as e:
            self.status['erro'] = f'Não consegui ler o save agora ({e}). Vou tentar de novo.'
            self.status['lendo'] = False
            return
        self.status['erro'] = None
        with LOCK:
            # mesmo arquivo de save com outro clube = o técnico aceitou uma proposta no jogo
            troca = None
            if self.state is not None and self.save_path == path and self.state.get('time_id') and car.team_id \
                    and int(self.state['time_id']) != int(car.team_id):
                troca = {'de_id': int(self.state['time_id']), 'de': self.clube(), 'estado_antigo': self.state_path}
                self.persist()
            self.usar_time(car.team_id or CFG.get('time_id'))
            self.save_path, self.save_mtime, self.career = path, m, car
            # no espaço de teste o PES troca o nome do save ("Liga Master 07" vira "Liga Master 01" ao salvar):
            # a ficha do app segue o nome da carreira de onde o teste foi copiado
            if self.no_slot_teste(path):
                sp = self.career_state_path((CFG.get('slot_teste_nome') or car.slot_name) + TESTE_SUFIXO, car.team_id)
            else:
                sp = self.career_state_path(car.slot_name, car.team_id)
            novo = False
            if sp != self.state_path or self.state is None:
                self.state_path = sp
                self.state = jload(sp, {})
                self.state.pop('estat_jogos', None)          # estatísticas por print (removidas no 4.11.0)
                novo = not self.state
                self.sync_estudio()
            st = self.state
            # carreira nova no mesmo arquivo: a data voltou muito
            # (ou voltou um pouco e o save tem menos jogos do clube do que o app já registrou)
            volta = st.get('data') and car.date and car.date < sim.s2d(st['data'])
            dv = st.get('data_vivo') or {}
            if volta and dv.get('save') and car.date >= sim.s2d(dv['save']) and dv.get('data') == st.get('data'):
                volta = False                  # o app andou com a data ao vivo e o jogo foi recarregado sem salvar
            menos_jogos = False
            if volta:
                try:
                    menos_jogos = len(sumulas.do_time(bytes(car.sf.data), car.team_id)) < len(st.get('partidas', []))
                except Exception:
                    menos_jogos = False
            # ou o app guarda jogo com data depois da data do save (só pode ser de outra carreira)
            lim = car.date.isoformat() if car.date else ''
            if dv.get('data') and dv.get('save') and car.date and car.date >= sim.s2d(dv['save']):
                lim = max(lim, str(dv['data']))     # o app andou com a data ao vivo: jogos até ela são desta carreira
            futuro = bool(car.date) and any(str(p.get('data', '')) > lim
                                            for p in st.get('partidas', []) if isinstance(p, dict))
            if (volta and (car.date < sim.s2d(st['data']) - dt.timedelta(days=30) or menos_jogos)) or futuro:
                arq = sp.replace('.json', time.strftime('_arquivo_%Y%m%d_%H%M%S.json'))
                os.replace(sp, arq) if os.path.exists(sp) else None
                self.state = st = {}
                novo = True
                log('carreira nova detectada; estado anterior arquivado em', arq)
            if troca:
                try:
                    self._trocou_de_clube(troca, st, car)
                except Exception:
                    log(traceback.format_exc())
            st['time_id'] = self.tid()
            st['pais'] = (self.mapa.get(self.tid()) or 'Brasil').split('\\')[0]
            prest = tecnico_carreira.carregar(DATA).get('prestigio')
            if prest is not None:
                st['prestigio_tecnico'] = prest
            if novo:
                st['carreira_nova'] = True     # para a carreira do técnico abrir uma passagem nova
                # diretoria do clube novo recebe o técnico conforme o prestígio dele
                st.setdefault('mundo', {})['diretoria'] = tecnico_carreira.confianca_inicial(prest)
                # carreira começando agora (nenhum jogo no save): a receita de patrocínio do jogo volta a zero
                if not car.results and CFG.get('zerar_patrocinio_novo', False):
                    st['zerar_pat'] = {'status': 'pendente'}
            st['atr_base'] = self.time.get('atratividade_base', 60)
            self._cotacao_do_jogo(st, car)
            self.engine = sim.Engine(st, self.clube(), self.time.get('atratividade_base', 60))
            for velho, novo_nome in (self.logos.map.get('_renomeados') or {}).items():
                self.engine.renomear_empresa(velho, novo_nome)
            nomes = [(n, '') for n in self.logos.nomes()]
            self.engine.sync_empresas(nomes)
            st['save_info'] = {'arquivo': path, 'slot': car.slot_name, 'clube': car.club_line,
                               'lido_em': time.strftime('%d/%m %H:%M:%S')}
            st['dinheiro'] = car.money()
            try:
                self.caixa_conselho(st)
            except Exception:
                log(traceback.format_exc())
            self._fin_delta(st, car)
            try:
                competicoes.carregar(CFG.get('pasta_jogo'))       # só relê se as listas do patch mudaram
                nm_save = savedata.nomes_clubes(bytes(car.sf.data))
                nomes_c = {**{k: v.title() for k, v in nm_save.items()}, **self.names}
                self.nomes_clubes_save = nomes_c
                # 5.0: no Ultimate o map.txt do kitserver é cifrado; os nomes dos clubes vêm do próprio save
                for k_, v_ in nomes_c.items():
                    self.names.setdefault(k_, v_)
                self.campeonatos, st['proximos'] = campeonatos.ler(bytes(car.sf.data), car.team_id or self.tid(),
                                                                   nomes_c, self.mapa)
            except Exception:
                log(traceback.format_exc())
            if car.tabela:
                st['tabela'] = {'linhas': car.tabela, 'data': sim.d2s(car.date) if car.date else None}
            # histórico financeiro (um ponto por data da carreira)
            fh = st.setdefault('fin_hist', [])
            ponto = {'data': sim.d2s(car.date), **st['dinheiro']}
            if fh and fh[-1]['data'] == ponto['data']:
                fh[-1] = ponto
            else:
                fh.append(ponto)
            st['fin_hist'] = fh[-200:]
            if car.fin_off is None:
                self.status['erro'] = 'Não achei o bloco de finanças nesse save.'
            # o app não mexe mais no dinheiro de transferências em carreira nova
            if (st.get('orc_inicial') or {}).get('status') == 'pendente':
                st['orc_inicial']['status'] = 'cancelado'
            antes = st.get('data')
            novas = self.engine.registrar_partidas(self.resultados_completos(car), self.tid(), sim.d2s(car.date))
            self.engine.avancar(car.date, primeira_leitura=novo)
            if novo:
                self.engine.ofertas_iniciais(car.date)
            self.presidente_processar()
            self.ler_elenco(car)
            self.verificar_creditos(car)
            self.aplicar_creditos()
            self.mundo_processar()
            self.gestao_processar(car, novas, None if novo else antes)
            try:
                mecanicas.bonus_classico(st, novas, self.rivais_ids(), self.tid(), self._receita, self._msg_app,
                                         self._nome_clube, (st.get('dinheiro') or {}).get('orc_transf'))
            except Exception:
                log(traceback.format_exc())
            try:
                medico.cobrar_recuperacao(st, car.date)
            except Exception:
                log(traceback.format_exc())
            self.carreira_processar(car, novo)
            self.assessor_processar(car, novas)
            self.escalacao_processar(car)
            try:
                self.briefing_gravar()
            except Exception:
                log(traceback.format_exc())
            if any(x['status'] == 'pendente' for x in st.get('debitos', [])) or st.get('energia_pend') or st.get('energia_set'):
                self.aplicar_creditos()        # punição do diretor de futebol (verba retirada)
            try:
                self.sincronizar_jogo()
            except Exception:
                log(traceback.format_exc())
            try:
                self.transferencias_no_jogo()
            except Exception:
                log(traceback.format_exc())
            try:
                self.renovacoes_conferir()
                self.renovacoes_no_jogo()
            except Exception:
                log(traceback.format_exc())
            try:
                self.lista_venda_ler()
            except Exception:
                log(traceback.format_exc())
            st['eventos'] = [e for e in st.get('eventos', []) if e['tipo'] != 'kits']
            self.persist()
        self.status['lendo'] = False
        threading.Thread(target=self.atualizar_ingame, daemon=True).start()
        log('save lido:', car.slot_name, car.date, 'patrocínio', st['dinheiro'].get('rec_patrocinio'))

    # ----- imprensa, torcida, diretoria -----
    def mundo_processar(self):
        try:
            self.state['cfg_tecnico'] = CFG.get('tecnico_nome') or 'Técnico'
            mu = mundo.Mundo(self.state, self.clube(), self.tid())
            mu.rivais = set(self.rivais_ids())
            car = self.career
            todas = sumulas.partidas(bytes(car.sf.data)) if car is not None else []
            mu.destaques = mundo.destaques_por_jogo(todas, self.tid(), self.elenco or [])   # 4.40: notas nas redes
            mu.processar(self.engine, lambda i: self.names.get(i, f'Time {i}'))
        except Exception:
            log(traceback.format_exc())
            todas = None
        try:
            car = self.career
            if car is not None and self.elenco:
                feitos = imprensa_jogadores.processar(self.state, todas if todas is not None else sumulas.partidas(bytes(car.sf.data)), self.tid(),
                                                      self.elenco, car.date, vestiario.idolo(self.state))
                if feitos:
                    log('imprensa avaliou os jogadores:', feitos)
        except Exception:
            log(traceback.format_exc())

    def energia_pct(self, pid):
        """Energia estimada como o jogo mostra: base do save + recuperação desde o último jogo do jogador.
        Quem teve a energia definida pelo app (volta de lesão) fica com o valor gravado."""
        base = (getattr(self, 'energia', {}) or {}).get(pid)
        if base is None:
            return None
        b = base * 100 / 255
        uj = (getattr(self, 'ultimo_jogo', {}) or {}).get(pid)
        fx = ((self.state or {}).get('energia_fixa') or {}).get(str(pid))
        fixo = bool(fx and (not uj or uj <= fx))      # voltou de lesão e ainda não jogou
        if base < 255 and uj and getattr(self, 'energia_data', None) and not fixo:
            dias = max(0, (self.energia_data - sim.s2d(uj)).days)
            b += (100 - b) * (1 - 0.45 ** dias)
        return int(round(min(100, b)))

    def caixa_conselho(self, st):
        """Histórico do orçamento (gráfico de Finanças) e metas/eleição do conselho."""
        d = st.get('data')
        orc = (st.get('dinheiro') or {}).get('orc_transf')
        if d and orc is not None:
            h = st.setdefault('caixa_hist', [])
            if h and h[-1][0] == d:
                h[-1] = [d, orc]
            else:
                h.append([d, orc])
            del h[:-160]
        tab = (st.get('tabela') or {}).get('linhas') or []
        pos = next((l['pos'] for l in tab if l['id'] == self.tid()), None)
        jov = 0
        for j in (getattr(self, 'estatisticas', None) or {}).get('jogadores', []):
            el = next((x for x in self.elenco or [] if x['id'] == j.get('id')), None)
            if el and (el.get('idade') or 99) <= 21 and j.get('jogos', 0) >= 10:
                jov += 1
        try:
            rr = rivais.retrospecto(st.get('partidas', []), self.tid(), set(self.rivais_ids()))
            saldo = sum((x.get('V', 0) - x.get('D', 0)) for x in (rr or {}).values())
        except Exception:
            saldo = 0
        mu = mundo.Mundo(st, self.clube(), self.tid())
        for de, ass, txt in conselho.processar(st, pos, jov, mu.m, {'pos': pos, 'saldo_classicos': saldo}):
            self._msg_app(de, ass, txt)

    def imprensa_moral(self, p, mu):
        """A imprensa elogia quem foi muito bem (nota 7,5+) e detona quem foi muito mal (5 ou menos):
        sai a matéria e a moral do jogador muda no app por duas semanas."""
        st = self.state
        tid = self.tid()
        car = self.career
        raw = next((x for x in getattr(self, '_partidas', None) or [] if x['data'] == p['data']
                    and {x['mandante'], x['visitante']} == {p['mandante'], p['visitante']}), None)
        if not raw or not car:
            return
        nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000'))
        nos = raw['escalacao_mandante'] if raw['mandante'] == tid else raw['escalacao_visitante']
        r = random.Random(f"imp|{p['chave']}")
        fontes = ['Globo Esporte', 'Lance!', 'ESPN', 'UOL Esporte', 'Nosso Palestra', 'ge.globo']
        jog = [x for x in nos if x['min'] >= 30 and x.get('nota')]
        for x in sorted(jog, key=lambda x: -x['nota'])[:2]:
            if x['nota'] >= 7.5:
                n = (nj.get(x['id']) or {}).get('nome') or ''
                gestao.moral_ajuste(st, n, 1, p['data'], 'elogiado pela imprensa', 14)
                mu.m.setdefault('noticias', []).append({'data': p['data'], 'tipo': 'elogio', 'destaque': False, 'fonte': r.choice(fontes),
                    'titulo': r.choice([f'{n} é o nome do jogo: nota {x["nota"]:.1f}', f'Show de {n} empolga a torcida',
                                        f'{n} vive grande fase e vira peça-chave'])})
        for x in sorted(jog, key=lambda x: x['nota'])[:2]:
            if x['nota'] <= 5.0:
                n = (nj.get(x['id']) or {}).get('nome') or ''
                gestao.moral_ajuste(st, n, -1, p['data'], 'criticado pela imprensa', 14)
                mu.m.setdefault('noticias', []).append({'data': p['data'], 'tipo': 'critica', 'destaque': False, 'fonte': r.choice(fontes),
                    'titulo': r.choice([f'{n} decepciona e vira alvo de críticas', f'Atuação de {n} preocupa: nota {x["nota"]:.1f}',
                                        f'Torcida pede a saída de {n} do time titular'])})

    def coletiva_fatos(self, p):
        """Fatos do jogo e do momento para a coletiva (gols, notas, lesões, tribunal, propostas, moral...)."""
        st = self.state
        tid = self.tid()
        car = self.career
        nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000')) if car else {}
        nm = lambda i: (nj.get(i) or {}).get('nome') or f'Jogador {i}'
        raw = next((x for x in getattr(self, '_partidas', None) or [] if x['data'] == p['data']
                    and {x['mandante'], x['visitante']} == {p['mandante'], p['visitante']}), None)
        f = {}
        if raw:
            casa = raw['mandante'] == tid
            nos = raw['escalacao_mandante'] if casa else raw['escalacao_visitante']
            eles = raw['escalacao_visitante'] if casa else raw['escalacao_mandante']
            f['nossos_gols'] = [{'nome': nm(x['id']), 'gols': x['gols']} for x in sorted(nos, key=lambda x: -x['gols']) if x['gols']]
            jog = [x for x in nos if x['min'] >= 45 and x.get('nota')]
            if jog:
                pr = min(jog, key=lambda x: x['nota'])
                if pr['nota'] <= 5.5:
                    f['pior'] = {'nome': nm(pr['id']), 'nota': pr['nota']}
            carr = {c['id']: c for c in ((self.museu_view() or {}).get('carrascos') or [])}
            f['carrasco_marcou'] = [{'nome': nm(x['id']), 'gols': carr[x['id']]['gols']} for x in eles
                                    if x['gols'] and x['id'] in carr]
        evs = (st.get('gestao') or {}).get('eventos') or []
        f['lesoes_desgaste'] = [e['jogador'] for e in evs if str(e.get('id', '')).startswith('fad') and e.get('data') == p['data']]
        f['tribunal'] = [x for x in ((st.get('tribunal') or {}).get('processos') or []) if x['status'] == 'aguardando']
        f['ofertas'] = [(self.names or {}).get(o['time_id']) or '' for o in getattr(self, 'ofertas_jogo', None) or []]
        f['ofertas'] = [x for x in f['ofertas'] if x]
        f['moral_baixa'] = [j['nome'] for j in (self.elenco or []) if j.get('moral') == 0][:2]
        md = st.get('matchday') or {}
        cp = md.get('carga_prox') or {}
        if (cp.get('altitude') or 0) >= 2500 and (md.get('logistica') or {}).get('fora'):
            f['altitude'] = cp['altitude']
        # 4.42.4: o próximo jogo DEPOIS desta partida (o matchday ainda podia apontar para o jogo que acabou)
        prox = next((x for x in st.get('proximos') or [] if not x.get('jogada') and x.get('data', '') > p['data']), None)
        if prox:
            f['prox_adv'] = prox['vn'] if int(prox['m']) == int(tid) else prox['mn']
        return f

    def gestao_processar(self, car, novas, antes):
        try:
            st = self.state
            mu = mundo.Mundo(st, self.clube(), self.tid())
            g = gestao.Gestao(st, self.clube(), self.tid())
            nomes = lambda i: self.names.get(i, f'Time {i}')
            if novas and antes:
                ult = sorted(novas, key=lambda p: p['chave'])[-1]
                try:
                    fatos = self.coletiva_fatos(ult)
                except Exception:
                    log(traceback.format_exc())
                    fatos = None
                g.coletiva_nova(ult, nomes, self.rivais_ids(), fatos)
                try:
                    self.imprensa_moral(ult, mu)
                except Exception:
                    log(traceback.format_exc())
                for p in sorted(novas, key=lambda p: p['chave']):
                    medico.lesao_em_jogo(g, p, self.elenco, mu, self.engine)
            if car.date:      # campeonato terminou? título, acesso, rebaixamento (antes da revisão de janeiro)
                g.fim_de_liga(self.engine, mu, st.get('tabela'), car.date)
                g.copas(self.engine, mu, car.date)
            # eventos da semana e revisão de janeiro, para cada semana que passou desde a última leitura
            if antes and car.date:
                d = sim.s2d(antes)
                while d < car.date:
                    d = min(car.date, d + dt.timedelta(days=7))
                    g.semana(d, self.elenco, mu)
                    vestiario.semana(st, d, self.elenco, mu)
                    g.revisao_anual(self.engine, mu, d)
            try:
                d_ = bytes(car.sf.data)
                hist = savedata.historico_transferencias(d_)
                nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000'))
                if nj and st.get('nomes_corrigidos') != 1:
                    # textos guardados antes da 4.9.8 (nomes com acento) ficaram como "Jogador 60168"
                    st['nomes_corrigidos'] = 1
                    n_fix = _trocar_nomes(st, lambda i: (nj.get(i) or {}).get('nome'))
                    if n_fix:
                        log('nomes de jogadores corrigidos em textos antigos:', n_fix)
                self.negocios_save = savedata.negociacoes(d_, self.tid())
                for n_ in self.negocios_save:
                    n_['nome'] = (nj.get(n_['id']) or {}).get('nome') or f"Jogador {n_['id']}"
                g.negocios_lidos(self.negocios_save, hist, st.get('data'))
                try:
                    _f, novos_h = mundo_vivo.transferencias_save(st, hist, self._info_jogadores(), self._nome_clube,
                                                                 self._mv_ctx(), st.get('data'))
                    info_ = self._info_jogadores()
                    mecanicas.dinheiro_de_vendas(st, novos_h, self.tid(),
                                                 lambda i: (nj.get(i) or {}).get('nome') or (info_(i) or {}).get('nome') or f'Jogador {i}',
                                                 self._nome_clube, st.get('data'), self._receita, self._msg_app)
                except Exception:
                    log(traceback.format_exc())
            except Exception:
                hist = None
                log(traceback.format_exc())
            g.elenco_mudou(self.elenco, st.get('data'), hist)
        except Exception:
            log(traceback.format_exc())

    def ao_vivo_evento(self, novos, dados):
        """Chamado pela thread do monitor quando o jogo grava eventos novos (gol, intervalo, fim)."""
        meu = self.tid()
        if meu not in (dados.get('casa'), dados.get('fora')):
            return
        lado_meu = 'casa' if dados.get('casa') == meu else 'fora'
        with LOCK:
            st = self.state
            if not st:
                return
            m = st.setdefault('mundo', {})
            try:
                self._ao_vivo_marcos(novos, dados, lado_meu, m)
            except Exception:
                log(traceback.format_exc())
            for e in novos:
                if e.get('tipo') != 'gol':
                    continue
                nosso = e.get('lado') == lado_meu
                pl = e.get('placar') or dados.get('placar') or [0, 0]
                gp, gc = (pl[0], pl[1]) if lado_meu == 'casa' else (pl[1], pl[0])
                quem = (self.aovivo.jogadores.get(e.get('jogador_id')) or {}).get('nome') if e.get('jogador_id') else None
                # 4.39.3: cada gol com texto próprio (situação do jogo, autor, minuto) e vários torcedores
                adv_id = dados.get('fora') if lado_meu == 'casa' else dados.get('casa')
                chave = f"{st.get('data')}|{adv_id}"
                pj = st.get('aovivo_partida') or {}
                if pj.get('chave') != chave:
                    pj = {'chave': chave, 'gols': {}, 'atras': False, 'frente': False}
                if nosso and quem:
                    pj['gols'][quem] = pj['gols'].get(quem, 0) + 1
                rnd = random.Random(f"gol|{chave}|{gp}|{gc}|{e.get('minuto')}")
                try:
                    posts = vozes.post_gol(st, self.clube(), self._nome_clube(adv_id), CFG.get('tecnico_nome'), nosso,
                                           gp, gc, e.get('minuto', '?'), quem, pj['gols'].get(quem, 0) if quem else 0,
                                           pj['atras'], pj['frente'], rnd)
                except Exception:
                    log(traceback.format_exc())
                    posts = [('@torcida_aovivo', f"{e.get('minuto', '?')}' {gp} x {gc}", 'euforia' if nosso else 'revolta')]
                pj['atras'] = pj['atras'] or gp < gc
                pj['frente'] = pj['frente'] or gp > gc
                st['aovivo_partida'] = pj
                placar = {'gp': gp, 'gc': gc, 'casa': lado_meu == 'casa', 'adv_id': adv_id,
                          'adv': self._nome_clube(adv_id)}
                for autor, txt, humor in posts:
                    m.setdefault('posts', []).append({'data': st.get('data'), 'autor': autor, 'texto': txt,
                                                      'humor': humor, 'aovivo': True, 'placar': placar,
                                                      'curtidas': rnd.randint(30, 4000) if autor != '@torcida_aovivo' else 0,
                                                      'reposts': rnd.randint(1, 400) if autor != '@torcida_aovivo' else 0,
                                                      'respostas': []})
            self.persist()

    # ----- 4.27: intervalo, fim e avisos dentro do jogo -----
    def _ao_vivo_marcos(self, novos, dados, lado_meu, m):
        st = self.state
        pl = dados.get('placar') or [0, 0]
        gp, gc = (pl[0], pl[1]) if lado_meu == 'casa' else (pl[1], pl[0])
        adv_id = dados.get('fora') if lado_meu == 'casa' else dados.get('casa')
        adv = self._nome_clube(adv_id)
        r = random.Random(f"aov|{st.get('data')}|{adv_id}|{gp}{gc}")
        placar = {'gp': gp, 'gc': gc, 'casa': lado_meu == 'casa', 'adv_id': adv_id, 'adv': adv}
        post = lambda txt, humor: m.setdefault('posts', []).append(
            {'data': st.get('data'), 'autor': '@torcida_aovivo', 'texto': txt, 'humor': humor, 'aovivo': True,
             'placar': placar,
             'curtidas': r.randint(40, 2500), 'reposts': r.randint(2, 300), 'respostas': []})
        for e in novos:
            if e.get('tipo') == 'inicio':
                self._energia_inicio = dict(getattr(self, 'energia_viva', None) or {})
                st.pop('intervalo', None)
            elif e.get('tipo') == 'periodo' and not st.get('intervalo_feito') == f"{st.get('data')}|{adv_id}":
                st['intervalo_feito'] = f"{st.get('data')}|{adv_id}"
                st['intervalo'] = {'texto': self._conselho_intervalo(gp, gc, adv, adv_id, lado_meu), 'em': time.time()}
                post(r.choice(['Intervalo. Ganhando, mas não dá pra relaxar!', 'Vamos manter esse ritmo no segundo tempo!'])
                     if gp > gc else r.choice(['Intervalo e empate. Precisa de mais coragem no 2º tempo!', 'Tá faltando criatividade. Mexe, professor!'])
                     if gp == gc else r.choice([f'Perdendo pro {adv} no intervalo. Inaceitável!', 'Professor, precisa mexer AGORA!']),
                     'euforia' if gp > gc else 'neutro' if gp == gc else 'revolta')
            elif e.get('tipo') == 'fim':
                st.pop('intervalo', None)
                try:
                    self._energia_fim_partida(st, lado_meu, adv_id)
                except Exception:
                    log(traceback.format_exc())
                post(r.choice([f'FIM! {gp} x {gc} no {adv}! Que vitória! 💚', f'Três pontos! {gp} x {gc}!']) if gp > gc else
                     r.choice([f'Fim de jogo: {gp} x {gc}. Ficou devendo.', 'Empate com gosto de derrota.']) if gp == gc else
                     r.choice([f'Fim. {gp} x {gc} pro {adv}. Vergonha.', 'Que jogo ruim. Cobrança na reapresentação!']),
                     'euforia' if gp > gc else 'neutro' if gp == gc else 'revolta')
        m['posts'] = m.get('posts', [])[-300:]
        self.avisos_gravar()

    def _energia_fim_partida(self, st, lado_meu, adv_id):
        """4.41: no apito final guarda a energia de verdade de quem jogou (bloco do time na memória, módulo 0.18):
        {data: {'adv', 'jog': {pid: energia %}}}. Quem saiu fica com a energia da hora em que saiu. Usado no
        relatório pós-jogo (comissao) e no risco/sorteio de lesão por desgaste (fadiga)."""
        pj = CFG.get('pasta_jogo')
        e = jogovivo.ler_energia_partida(pj, max_idade=900) if pj else None
        if not e or not st.get('data'):
            return
        lado = 0 if lado_meu == 'casa' else 1
        jog = {str(j['id']): j['energia'] for j in e['lados'].get(lado) or []
               if (j['pos'] < 11 or j['sub']) and 0 < j['energia'] <= 100}
        if not jog:
            return
        # data do jogo = a do calendário (próximo jogo contra esse adversário); o dia do app pode estar atrasado
        prox = next((p for p in st.get('proximos') or [] if adv_id is not None
                     and int(adv_id) in (int(p.get('m') or -1), int(p.get('v') or -1))
                     and abs((sim.s2d(p['data']) - sim.s2d(st['data'])).days) <= 3), None)
        data = prox['data'] if prox else st['data']
        ep = st.setdefault('energia_partidas', {})
        ep[data] = {'adv': adv_id, 'minuto': e.get('minuto'), 'jog': jog}
        for k in sorted(ep)[:-12]:
            ep.pop(k, None)
        log('energia final da partida guardada:', data, len(jog), 'jogadores')

    def energia_em_campo(self, lado_meu=None):
        """4.39: [(energia %, id)] de quem está em campo no nosso time agora (módulo 0.18), do mais cansado ao menos."""
        pj = CFG.get('pasta_jogo')
        e = jogovivo.ler_energia_partida(pj) if pj else None
        if not e:
            return []
        if lado_meu is None:
            tid = int(self.tid() or 0)
            lado = 0 if int(e.get('casa') or -1) == tid else 1 if int(e.get('fora') or -1) == tid else None
        else:
            lado = 0 if lado_meu == 'casa' else 1
        if lado is None:
            return []
        return sorted((j['energia'], j['id']) for j in jogovivo.em_campo(e['lados'].get(lado) or []))

    def _conselho_intervalo(self, gp, gc, adv, adv_id=None, lado_meu=None):
        """Conselho do auxiliar no intervalo: placar, energia (se o jogo mostrar ao vivo) e o perigo do adversário."""
        L = [f"INTERVALO · {gp} x {gc} · o auxiliar:"]
        if gp > gc:
            L.append('Estamos na frente: fechar os espaços e sair no contra-ataque. Cuidado com cartão bobo.')
        elif gp == gc:
            L.append('Empate: dá para arriscar mais. Um meia a mais ou um ponta rápido pode desequilibrar.')
        else:
            L.append('Atrás no placar: subir a marcação e colocar mais um atacante. Não dá para esperar.')
        # 4.39: energia de verdade da partida (bloco do time na memória, módulo 0.18)
        caiu = [(e, p) for e, p in self.energia_em_campo(lado_meu) if e <= 70]
        if caiu:
            nomes = {j['id']: j['nome'] for j in self.elenco or []}
            L.append('Mais cansados: ' + ', '.join(f"{nomes.get(p, p)} ({e}%)" for e, p in caiu[:3]) +
                     '. Pense em trocar quem está abaixo de 50%.')
        ap = ((self.state or {}).get('fadiga') or {}).get('altitude_prox') or {}
        if ap.get('teto') and ap.get('data') == (self.state or {}).get('data'):
            L.append(f"Altitude: o ar pesa no 2º tempo ({ap.get('motivo')}). Troque cedo quem está sem fôlego e "
                     "segure a bola: correr atrás deles aqui custa caro.")
        a = getattr(self, 'analise_adv', None) or {}
        if a.get('perigo') and a.get('adv') == adv_id:
            L.append(f"No {adv}, o perigo continua sendo {a['perigo'][0]['nome']}.")
        return '\n'.join(L)

    def avisos_texto(self):
        st = self.state or {}
        L = []
        it = st.get('intervalo')
        if it and time.time() - it.get('em', 0) < 1800:
            L.append(it['texto'])
        elif self.partida_ao_vivo():
            cans = [(e, p) for e, p in self.energia_em_campo() if e <= 60]
            if cans:
                nomes = {j['id']: j['nome'] for j in self.elenco or []}
                L.append('ENERGIA EM CAMPO · mais cansados: ' +
                         ', '.join(f"{nomes.get(p, p)} {e}%" for e, p in cans[:3]))
        msgs = [x for x in st.get('mensagens', []) if not x.get('lida')]
        if msgs:
            L.append('AVISOS DO APP (' + str(len(msgs)) + ' sem ler):')
            for x in msgs[-4:][::-1]:
                de = str(x.get('de') or x.get('empresa') or '').split(' · ')[0]
                L.append(f"• {de}: {x.get('assunto') or ''}")
        return '\n'.join(L)

    # 4.47: card do auxiliar por cima do PES (core/card_pes.py) sugerindo trocar quem está sem fôlego
    def _card_escrever(self, card):
        card = {'criado': time.time(), 'segundos': 7, 'titulo': 'Auxiliar técnico', **card}
        card['id'] = f"{card['criado']:.3f}|{card.get('pid')}"
        if card.get('pid'):
            try:
                foto_jogador(card['pid'])
                f = os.path.join(DATA, 'fotos', f"{card['pid']}.png")
                card['foto'] = f if os.path.exists(f) else None
            except Exception:
                card['foto'] = None
        tmp = os.path.join(DATA, 'card_pes.json.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(card, f, ensure_ascii=False)
        for _ in range(5):
            try:
                os.replace(tmp, os.path.join(DATA, 'card_pes.json'))
                break
            except PermissionError:
                time.sleep(0.1)
        self.card_processo()

    def card_processo(self):
        """Mantém aberto o processo que desenha o card (reabre se fechou, no máximo 1 vez por minuto)."""
        if os.name != 'nt' or not CFG.get('card_auxiliar', True):
            return
        p = getattr(self, '_card_proc', None)
        if p is not None and p.poll() is None:
            return
        if time.time() - getattr(self, '_card_tent', 0) < 60:
            return
        self._card_tent = time.time()
        self._card_proc = card_pes.iniciar(DATA, log)

    def evento_jogo(self, tipo, texto):
        """4.48: cada coisa que o app mexe no jogo (gravou no save / aplicou no jogo aberto) vira um evento curto que a
        tela mostra com um som próprio. Fica só na memória (últimos 30)."""
        ev = getattr(self, 'eventos_jogo', None)
        if ev is None:
            ev = self.eventos_jogo = []
        n = (ev[-1]['n'] + 1) if ev else int(time.time())
        t = (texto or '').strip()
        ev.append({'n': n, 'tipo': tipo, 'hora': time.strftime('%H:%M:%S'), 'texto': t[:1].upper() + t[1:]})
        del ev[:-30]

    def cards_auxiliar(self):
        """Durante a partida: o auxiliar sugere trocar quem chegou ao jogo com desgaste acumulado (risco VERMELHO no
        departamento físico) quando a energia de verdade cai a 65% ou menos, e qualquer jogador de linha que chegue a
        CARD_ESGOTADO (25%) ou menos. Um card por jogador por partida e no mínimo 25 s entre um card e outro."""
        if not CFG.get('card_auxiliar', True) or not self.partida_ao_vivo():
            return
        st = self.state or {}
        ev = self.aovivo.estado()
        meu = self.tid()
        if not meu or meu not in (ev.get('casa'), ev.get('fora')):
            return
        if (ev.get('minuto') or 0) >= 88:
            return
        lado_meu = 'casa' if ev.get('casa') == meu else 'fora'
        chave = f"{st.get('data')}|{ev.get('casa')}|{ev.get('fora')}"
        C = st.get('cards_partida') or {}
        if C.get('chave') != chave:
            C = {'chave': chave, 'avisados': {}, 'ult': 0}
            st['cards_partida'] = C
        if time.time() - C.get('ult', 0) < 25:
            return
        campo = self.energia_em_campo(lado_meu)
        if not campo:
            return
        antes = ((st.get('fadiga') or {}).get('antes')) or {}
        snap = antes.get(st.get('data')) or (antes[max(antes)] if antes else {})
        el = {j['id']: j for j in self.elenco or []}
        # 4.47.1 (pedido do usuário): só os casos graves. Entra quem o departamento físico já marcou em VERMELHO
        # antes do jogo (desgaste acumulado dos jogos anteriores); cansaço só da partida não gera aviso.
        # Cada jogador aparece uma vez por partida.
        # 4.47.2 (pedido do usuário): também quem chega a 25% ou menos na própria partida, mesmo tendo entrado bem
        # (Piquerez 11/02/2027 entrou verde, terminou com 17% e se lesionou sem card).
        cand = []
        for e, pid in campo:
            if (el.get(pid) or {}).get('pos') == 'GL' or str(pid) in C['avisados']:
                continue
            r = snap.get(str(pid))
            vermelho = isinstance(r, dict) and r.get('nivel') == 'vermelho' and e <= 65
            if not vermelho and e > CARD_ESGOTADO:
                continue
            cand.append((e, pid, vermelho))
        if not cand:
            return
        e, pid, vermelho = min(cand)
        if not vermelho:
            txt = f'Energia {e}%: está no limite físico, risco alto de lesão. Troque agora.'
        else:
            txt = (f'Energia {e}% e já vinha desgastado: risco alto de lesão, troque agora.' if e <= 45 else
                   f'Energia {e}% e já vinha desgastado dos jogos anteriores: risco alto de lesão, sugiro trocar.')
        C['avisados'][str(pid)] = e
        C['ult'] = time.time()
        nome = (el.get(pid) or {}).get('nome') or self._nome(pid)
        self._card_escrever({'pid': pid, 'nome': nome, 'texto': txt, 'energia': e,
                             'lado': 'esq' if lado_meu == 'casa' else 'dir'})
        log('card do auxiliar:', nome, txt)

    def avisos_gravar(self):
        pj = CFG.get('pasta_jogo')
        if not pj or not os.path.isdir(pj) or not CFG.get('avisos_no_jogo', True):
            return
        txt = self.avisos_texto()
        if txt == getattr(self, '_avisos_ult', None):
            return
        pasta = os.path.join(pj, 'GOGOSZ', 'AppCarreira')
        try:
            os.makedirs(pasta, exist_ok=True)
            with open(os.path.join(pasta, 'avisos.txt'), 'w', encoding='utf-8') as f:
                f.write(txt)
            self._avisos_ult = txt
        except OSError:
            pass

    def pessoas(self):
        st = self.state or {}
        return dirigentes.de(self.clube(), self.tid(), st.get('pais') or 'Brasil', st.get('dirigentes_editados'))

    def presidente_processar(self):
        try:
            if self.engine is not None and self.state is not None:
                presidente.Presidente(self.state, self.engine, self.clube(), self.pessoas()).processar()
        except Exception:
            log(traceback.format_exc())

    def diretor(self):
        return diretor.Diretor(self.state, self.engine, self.clube(), self.pessoas())

    def marketing(self):
        return marketing.Marketing(self.state, self.clube(), self.tid(), self.pessoas(), self.engine,
                                   CFG.get('tecnico_nome') or 'Técnico')

    def marketing_view(self):
        try:
            st = self.state
            return self.marketing().view(sim.s2d(st['data']) if st.get('data') else None)
        except Exception:
            log(traceback.format_exc()); return None

    def marketing_processar(self, mu, hoje):
        """Campanhas de cor no 3º/4º uniforme: sugere, encerra e devolve as cores de antes."""
        if not (self.time and self.time.get('preparado')):
            return
        def paleta_de(fam):
            v = next(x for x in kits.VARIANTS if x[2] == fam)
            return estudio.paleta(kits.base_image(APP_DIR, v[0], v[1]))
        self.marketing().processar(mu, hoje, kits.VARIANTS, paleta_de, estudio.PRESETS)
        self.sync_estudio()

    def assessor_processar(self, car, novas):
        """Assessor de imprensa: posts, respostas à torcida, briefing e (talvez) vazamentos."""
        try:
            st = self.state
            ass = assessor.Assessor(st, self.clube(), self.tid(), CFG.get('tecnico_nome') or 'Técnico')
            sums = (self.estatisticas or {}).get('sumulas') or []
            ass.processar(self.engine, novas or [], sums, lambda i: self.names.get(i, f'Time {i}'),
                          sim.d2s(car.date) if car.date else st.get('data'))
        except Exception:
            log(traceback.format_exc())

    def _piloto(self, st, hoje, mu):
        prox = (st.get('proximos') or [None])[0]
        cls = bool(prox) and (prox['v'] if prox['m'] == self.tid() else prox['m']) in set(self.rivais_ids())
        g = gestao.Gestao(st, self.clube(), self.tid())
        dec = lambda pid, ren: gestao_elenco.decidir_renovacao(st, pid, ren, hoje, self.clube(), self.estatisticas,
                                                               self.engine, self.tid())
        feitos = piloto.processar(st, hoje, self.elenco, dec, g, mu, prox, self.tid(), cls,
                                  lambda d, fx: bilheteria.escolher(st, d, fx))
        if feitos:
            log('piloto automático:', feitos)
        piloto.resumo_semana(st, hoje, self._msg_app)

    def _semana_classico(self, st, hoje):
        prox = (st.get('proximos') or [None])[0]
        if not prox:
            return
        adv = prox['v'] if prox['m'] == self.tid() else prox['m']
        nome_adv = self._nome_clube(adv)
        mecanicas.semana_classico(st, prox, self.rivais_ids(), self.tid(), hoje, nome_adv,
                                  rivais.nome_classico(self.clube(), nome_adv), self.clube())

    def rivais_ids(self):
        st = self.state or {}
        return rivais.rivais(self.clube(), self.names, (st.get('gestao') or {}).get('rivais_manual'))

    def carreira_processar(self, car, novo):
        """Estrutura (obras), emprego do técnico, marca, gramado e a carreira do técnico entre clubes."""
        st = self.state
        try:
            mu = mundo.Mundo(st, self.clube(), self.tid())
            estrutura.avancar(st, car.date, mu)
            diretoria.processar(st, self.engine, mu, car.date, self.names)
            self.diretor().processar(mu, car.date, self.names)
            try:
                self.marketing_processar(mu, car.date)
            except Exception:
                log(traceback.format_exc())
            estrutura.registrar_marca(st, car.date)
            medico.processar(st, car.date, mu, self.engine)
            self.mercado_processar(car)
            self.extras_processar(car, mu)
            ingame.condicao_gramado(st, car.date, self.tid(), self.names)
            # cada carreira do jogo tem uma identidade própria: recomeçar no mesmo arquivo com o mesmo clube
            # vira uma passagem nova (o estado anterior foi arquivado) e não apaga a antiga
            if st.pop('carreira_nova', False) and not st.get('carreira_id'):
                st['carreira_id'] = time.strftime('%Y%m%d%H%M%S')
                if tecnico_carreira.tem_chave(DATA, os.path.basename(self.state_path or 'carreira') + '|' + str(self.tid())):
                    st['carreira_id_novo'] = True
            chave = os.path.basename(self.state_path or 'carreira') + '|' + str(self.tid())
            if st.get('carreira_id_novo'):
                chave += '|' + st['carreira_id']
            self.chave_tec = chave
            c, nova = tecnico_carreira.registrar(DATA, chave, st, self.clube(), car.date)
            st['prestigio_tecnico'] = c['prestigio']
            if nova and len(c['passagens']) > 1 and car.date:
                ant = [p for p in c['passagens'] if p['chave'] != chave]
                tits = sum(len(p.get('titulos', [])) for p in ant)
                nv = tecnico_carreira.nivel(c['prestigio'])
                mu.m['noticias'].append({'data': sim.d2s(car.date), 'tipo': 'tecnico_chega', 'destaque': True,
                                         'fonte': 'Globo Esporte', 'titulo': f"{mu.tecnico()} é o novo técnico do {self.clube()}: "
                                         f"{len(ant)} clube(s) na carreira, {tits} título(s) e prestígio de {nv.lower()}"})
        except Exception:
            log(traceback.format_exc())

    def dirigentes_view(self):
        p = self.pessoas()
        try:
            dv = self.diretor().view()
        except Exception:
            log(traceback.format_exc()); dv = None
        return {'presidente': {**p['presidente'], **presidente.Presidente(self.state, self.engine, self.clube(), p).view()}
                if self.engine else p['presidente'],
                'diretor': {**p['diretor'], **(dv or {})}, 'assessor': p['assessor'],
                'marcas_novas': (self.state.get('marcas_novas') or [])[-6:]}

    def _trocou_de_clube(self, troca, st, car):
        """O técnico aceitou no jogo a proposta de outro clube (mesmo save): o app passa a gerir o clube novo.
        O estado do clube antigo fica guardado (passagem encerrada na carreira do técnico); o novo começa do zero,
        com a diretoria recebendo o técnico conforme o prestígio dele."""
        hoje = car.date.isoformat() if car.date else None
        velho = jload(troca['estado_antigo'], {}) if troca.get('estado_antigo') and troca['estado_antigo'] != self.state_path else None
        if velho is not None:
            velho['saida'] = {'data': hoje, 'para': self.clube(), 'para_id': self.tid(), 'motivo': 'aceitou proposta no jogo'}
            jsave(troca['estado_antigo'], velho)
        st['assumiu'] = {'data': hoje, 'de': troca['de'], 'de_id': troca['de_id']}
        hist = st.setdefault('ofertas_tecnico_hist', [])
        hist.append({'data': hoje, 'clube': self.clube(), 'time_id': self.tid(), 'resultado': 'aceita no jogo'})
        st.setdefault('mundo', {}).setdefault('noticias', []).append(
            {'data': hoje, 'tipo': 'bastidores', 'destaque': True, 'fonte': 'Globo Esporte',
             'titulo': f"{CFG.get('tecnico_nome') or 'O técnico'} deixa o {troca['de']} e é o novo treinador do {self.clube()}"})
        st.setdefault('mensagens', []).append({
            'id': f'troca{int(time.time())}', 'data': hoje, 'empresa': '__diretoria__',
            'de': f'Presidente · {self.clube()}', 'assunto': f'Bem-vindo ao {self.clube()}',
            'texto': (f"Seja bem-vindo, professor. O app já mudou tudo para o {self.clube()}: elenco, finanças, "
                      f"patrocínios, diretoria, torcida, mercado e estádio são os do clube novo. A sua passagem pelo "
                      f"{troca['de']} ficou registrada na carreira do técnico. Os uniformes do {troca['de']} continuam "
                      f"como estavam; os do {self.clube()} só mudam quando você aprovar."),
            'tipo': 'diretoria', 'oferta_id': None, 'lida': False})
        self.ofertas_jogo = []
        self._pool_chave = None
        log('o técnico trocou de clube no jogo:', troca['de'], '->', self.clube())

    def ofertas_jogo_view(self):
        st = self.state
        nomes = getattr(self, 'names', None) or {}
        lst = []
        for o in getattr(self, 'ofertas_jogo', None) or []:
            lst.append({**o, 'clube': nomes.get(o['time_id']) or f"Time {o['time_id']}"})
        if st is not None:
            vistas = st.setdefault('ofertas_tecnico_vistas', [])
            for o in lst:
                if o['time_id'] not in vistas:
                    vistas.append(o['time_id'])
                    self._msg_app('Seu empresário', f"Proposta de emprego: {o['clube']}",
                                  f"O {o['clube']} fez uma proposta para você assumir o time. A proposta está no jogo "
                                  f"(Master League > ofertas do técnico); aceitar ou recusar é lá. O app acompanha.")
        return lst

    def carreira_view(self):
        st = self.state or {}
        hoje = sim.s2d(st['data']) if st.get('data') else None
        mu = mundo.Mundo(st, self.clube(), self.tid()) if st else None
        nm = lambda i: self.names.get(i, f'Time {i}')
        ids = self.rivais_ids()
        rr = rivais.retrospecto(st.get('partidas', []), self.tid(), set(ids))
        manual = (st.get('gestao') or {}).get('rivais_manual') or []
        auto = rivais.rivais(self.clube(), self.names, [])
        times = sorted({l['id']: l.get('nome') or nm(l['id']) for l in (st.get('tabela') or {}).get('linhas', [])
                        if l['id'] != self.tid()}.items(), key=lambda x: x[1])
        gr = st.get('gramado') or {}
        cond = gr.get('cond')
        try:
            ret = retro.resumo(st, self.tid(), self.names, set(ids))
        except Exception:
            log(traceback.format_exc()); ret = []
        return {
            'diretoria': diretoria.view(st, mu, hoje) if mu else None,
            'vestiario': vestiario.view(st), 'estrutura': estrutura.view(st, hoje),
            'imprensa': (st.get('gestao') or {}).get('imprensa', 55),
            'rivais': [{'id': i, 'nome': nm(i), 'auto': i in auto, 'classico': rivais.nome_classico(self.clube(), nm(i)),
                        **{k: (rr.get(i) or {}).get(k, 0) for k in ('V', 'E', 'D')}, 'jogos': (rr.get(i) or {}).get('jogos', [])}
                       for i in ids],
            'rivais_manual': manual, 'times_tabela': [{'id': i, 'nome': n} for i, n in times],
            'gramado': {'cond': cond, 'nivel': ingame.nivel_gramado(cond)[0] if cond is not None else None,
                        'hist': gr.get('hist', [])[-30:]},
            'retro': ret, 'tecnico': {**tecnico_carreira.view(tecnico_carreira.carregar(DATA)),
                                      'arquivadas': tecnico_carreira.arquivadas(DATA)},
            'medico': {**self._medico_view(st, hoje), 'sinc': CFG.get('sincronizar_jogo', True)},
            'energia': medico.view_energia(st, self.elenco, getattr(self, 'vivo_lido', None)),
            'ranking': self.ranking_view(),
        }

    def ranking_view(self):
        t = ranking.tabela(self.mapa)
        atual = next((c for c in t if c['id'] == self.tid()), None)
        return {'lista': [{k: c[k] for k in ('id', 'pos', 'nome', 'pais', 'liga', 'valor', 'torcida', 'prestigio',
                                              'nota', 'nivel', 'medido')} for c in t if c['pais'] == 'Brasil' and c['liga'] in ('Série A', 'Série B')
                          or c['nota'] >= 25],
                'atual': atual, 'prestigio_tecnico': (self.state or {}).get('prestigio_tecnico'),
                'pais': (self.state or {}).get('pais')}

    def cores_time(self):
        t = self.time
        if not t:
            return None
        if not t.get('cores'):
            try:
                v = t['variantes'][0]
                t['cores'] = gestao.cores_do_uniforme(kits.base_image(APP_DIR, v[0], v[1]))
                self.times.salvar(t)
            except Exception:
                return None
        return t['cores']

    # ----- escalação do jogo (plano de jogo no save) -----
    def _indisponivel_fn(self, dia):
        """pid -> motivo se o app afastou o jogador nessa data (lesão, indisciplina, problema pessoal)."""
        st = self.state or {}
        g = gestao.Gestao(st, self.clube(), self.tid())

        def f(pid):
            ev = g.afastado(pid, dia) if dia else None
            if not ev:
                return None
            return {'motivo': ev.get('titulo') or ev.get('tipo'), 'tipo': ev.get('tipo'), 'volta': ev.get('volta')}
        return f

    def _posicao_fn(self):
        pos = {j['id']: j.get('pos', '') for j in (self.elenco or [])}
        return lambda pid: pos.get(pid, '')

    def _aptidao_fn(self):
        """4.46: posições que cada jogador sabe fazer (ficha do patch), em siglas do app: {sigla: 1 ou 2}."""
        apt = {}
        for j in self.elenco or []:
            a = {}
            for k, v in (((j.get('ficha') or {}).get('posicoes')) or {}).items():
                s = escalacao.APT_APP.get(k)
                if s and v:
                    a[s] = max(a.get(s, 0), v)
            apt[j['id']] = a
        return lambda pid: apt.get(pid, {})

    def _nome(self, pid):
        for j in self.elenco or []:
            if j['id'] == pid:
                return j['nome']
        return f'Jogador {pid}'

    def escalacao_processar(self, car):
        """Lê o plano de jogo do save; se houver afastado do app entre os relacionados, troca e grava."""
        self._esc_pendente = False
        if car is None:
            return
        try:
            d = bytes(car.sf.data)
            esc = escalacao.ler(d, savedata.team_index(d, car.team_id))
        except Exception:
            log(traceback.format_exc())
            esc = None
        self.escalacao = esc
        if not esc or not CFG.get('escalacao_auto', True) or not car.date:
            return
        todos = self._indisponivel_fn(car.date)
        # 4.18: só mexe UMA vez, quando o app afasta alguém novo (lesão, indisciplina...). Depois disso a escalação
        # é sua: se você mudar no PES, o app não desfaz; quem volta de lesão você escala quando quiser.
        st = self.state
        noelenco = [p for p in esc['vagas'] if p]
        afast_agora = [p for p in noelenco if todos(p)]
        antes_afast = st.get('escalacao_afastados') or []
        st['escalacao_afastados'] = afast_agora
        novos = {p for p in afast_agora if p not in antes_afast}
        trocados = escalacao.goleiro_trocado(esc, self._posicao_fn())
        if not novos and not trocados:
            return
        no_jogo = {j['id'] for j in self.elenco or [] if j.get('afastado_jogo')}
        indisp = lambda pid: todos(pid) or ({'motivo': 'lesionado no jogo'} if pid in no_jogo else None)
        ordem, mud = escalacao.ajustar(esc, indisp, self._posicao_fn(), sair=novos, aptidao=self._aptidao_fn())
        sem = [self._nome(m[2]) for m in mud if isinstance(m, tuple) and m[0] == 'sem']
        if sem:                               # 4.46: ninguém da posição (nem vizinha) para entrar: o técnico escolhe
            self._msg_app('Auxiliar técnico', 'Escalação: falta substituto da posição',
                          f"Não achei no elenco ninguém da mesma posição (nem de posição parecida) para o lugar de "
                          f"{', '.join(sem)}. Não coloquei ninguém fora de posição: escale você na aba Escalação ou no PES.")
        if ordem == esc['ordem']:
            return
        antes = list(esc['ordem'])
        d_antes = bytes(car.sf.data)
        try:
            escalacao.gravar(car, esc, ordem)
            bk = car.write(os.path.join(DATA, 'backups_save'), log, 'escalação ajustada pelo app')
        except Exception as e:
            car.sf.data[esc['off']:esc['off'] + escalacao.TAM] = bytes(antes)
            esc['ordem'] = antes
            self._esc_pendente = True
            self._prox_tentativa = time.time() + 20
            self.status['erro'] = f'Não gravei a escalação agora ({e}). Vou tentar de novo.'
            log('escalação não gravada:', e)
            return
        self.save_mtime = car.mtime
        self.status['erro'] = None
        saem, entram, banco, liberado_txt = {}, [], [], []
        for m in mud:
            if not isinstance(m, tuple):
                continue
            tipo, entrou, saiu, info = m
            if tipo == 'sem':
                continue
            if tipo == 'liberado':
                liberado_txt.append(self._nome(entrou))
                continue
            if info and info.get('motivo') == 'fora de posição':
                entram.append(f'{self._nome(entrou)} no lugar de {self._nome(saiu)} (estava fora de posição, foi para o banco)')
                continue
            if info:
                saem.setdefault(saiu, (info.get('motivo') or 'afastado').lower())
            if tipo == 'entra':
                entram.append(f'{self._nome(entrou)} no lugar de {self._nome(saiu)}')
            else:
                banco.append(self._nome(entrou))
        linhas = []
        if saem:
            linhas.append('fora dos relacionados: ' + ', '.join(f'{self._nome(p)} ({mot})' for p, mot in saem.items()))
        if entram:
            linhas.append('entram no time: ' + ', '.join(entram))
        if banco:
            linhas.append('sobem para o banco: ' + ', '.join(banco))
        if liberado_txt:
            linhas.append('liberados pelo departamento médico (1º dos não relacionados): ' + ', '.join(liberado_txt))
        texto = '; '.join(linhas) or 'jogadores afastados foram tirados dos relacionados'
        hoje = st.get('data')
        st.setdefault('escalacao_hist', []).append({'data': hoje, 'mudancas': linhas,
                                                    'lido_em': time.strftime('%d/%m %H:%M')})
        st['escalacao_hist'] = st['escalacao_hist'][-30:]
        st.setdefault('mensagens', []).append({
            'id': self.engine._id() if self.engine else f'esc{int(time.time())}', 'data': hoje,
            'empresa': '__diretoria__', 'de': 'Comissão técnica', 'assunto': 'Escalação ajustada no plano de jogo',
            'texto': texto[0].upper() + texto[1:] + '.',
            'tipo': 'medico', 'oferta_id': None, 'lida': False})
        aviso = 'Escalação ajustada: ' + texto + '. ' + self._vale_quando()
        if self.vivo_escalacao(d_antes, 'escalação: ' + texto):
            aviso = 'Escalação ajustada: ' + texto + '. Levando ao jogo aberto.'
        self.status['aviso'] = (self.status['aviso'] + ' ' + aviso) if self.status.get('aviso') else aviso
        st['aviso_recarregar'] = True
        log('escalação ajustada no save:', texto, 'backup', bk)

    def escalacao_view(self):
        esc = self.escalacao
        car = self.career
        if not esc or not car:
            return None
        indisp = self._indisponivel_fn(car.date)
        pos = self._posicao_fn()

        def item(s):
            pid = esc['vagas'][s] if s < len(esc['vagas']) else None
            if pid is None:
                return {'vaga': s, 'vazio': True}
            return {'vaga': s, 'id': pid, 'nome': self._nome(pid), 'pos': pos(pid), 'fora': indisp(pid)}
        tit, res, fora = escalacao.grupos(esc['ordem'])
        det, curto = escalacao.nome_formacao(esc.get('formacao'))
        nome_f = det or curto          # o mesmo nome que o jogo mostra no mapinha (ex.: 3-2-3-2)
        return {'titulares': [item(s) for s in tit], 'reservas': [item(s) for s in res], 'formacao_nome': nome_f,
                'fora': [item(s) for s in fora if s < len(esc['vagas']) and esc['vagas'][s] is not None],
                'ordem': esc['ordem'], 'formacao': esc.get('formacao'), 'auto': CFG.get('escalacao_auto', True),
                'hist': (self.state or {}).get('escalacao_hist', [])[-5:][::-1],
                'bola': self._bola_view(esc), 'bola_liberada': 'bola_parada' in CFG.get('gravacoes_confirmadas', []) or self.no_slot_teste()}

    def _bola_view(self, esc):
        b = esc.get('bola')
        if not b:
            return None
        nome = lambda s: self._nome(esc['vagas'][s]) if s is not None and s < len(esc['vagas']) and esc['vagas'][s] else None
        return {'campos': [{'k': k, 'rotulo': r, 'vaga': b.get(k), 'nome': nome(b.get(k))} for k, _, r in escalacao.BOLA_PARADA],
                'sobem': [nome(s) for s in b.get('sobem', []) if nome(s)]}

    def bola_parada_salvar(self, valores):
        car, esc = self.career, self.escalacao
        if not car or not esc or not esc.get('bola'):
            raise ValueError('Ainda não li o capitão e os batedores no save.')
        self.gravacao_liberada('bola_parada')
        if os.path.getmtime(car.path) != car.mtime:
            raise ValueError('O jogo salvou de novo. Espere o app ler o save e tente outra vez.')
        d_antes = bytes(car.sf.data)
        antes = escalacao.gravar_bola_parada(car, esc, valores)
        try:
            car.write(os.path.join(DATA, 'backups_save'), log, 'capitão e batedores')
        except Exception:
            ini = esc['off'] + escalacao.OFF_BOLA
            car.sf.data[ini:ini + 10] = antes
            raise
        self.save_mtime = car.mtime
        esc['bola'] = escalacao.ler_bola_parada(bytes(car.sf.data), esc['off'])
        if self.vivo_escalacao(d_antes, 'capitão e batedores'):
            self.status['aviso'] = 'Capitão e batedores gravados. Levando ao jogo aberto.'
        try:
            self.briefing_gravar()
        except Exception:
            pass
        self.status['aviso'] = 'Escalação: capitão e batedores gravados no save. ' + self._vale_quando()

    def _medico_view(self, st, hoje):
        """Departamento médico. 'no_jogo' (lesão já aplicada no jogo) só aparece se o save ainda tem o jogador
        lesionado: o PES pode ter passado por cima da mensagem."""
        v = medico.view(st, hoje, {j['id'] for j in (self.elenco or [])} or None)
        no_jogo = {j['id']: j['afastado_jogo'] for j in self.elenco or [] if j.get('afastado_jogo')}
        for x in v.get('ativos', []):
            a = no_jogo.get(x.get('jogador_id')) or {}
            if x.get('no_jogo'):
                x['no_jogo'] = {**x['no_jogo'], 'volta': a['volta']} if a.get('motivo') == 'lesao' and a.get('volta') else None
        return v

    def lesao_teste(self, jid, dias):
        """Só no espaço de teste: cria uma lesão no departamento médico do app para testar o 'Aplicar no jogo'
        (as lesões normais dependem do sorteio do treino e dos jogos)."""
        if not self.no_slot_teste():
            raise ValueError('A lesão de teste só existe no espaço de teste (aba Sistema).')
        st = self.state or {}
        hoje = st.get('data')
        j = next((x for x in self.elenco or [] if x['id'] == int(jid)), None)
        if not j or not hoje:
            raise ValueError('Escolha um jogador do elenco.')
        dias = max(1, min(60, int(dias or 7)))
        g = st.setdefault('gestao', {})
        evs = g.setdefault('eventos', [])
        if any(e.get('jogador_id') == j['id'] and e.get('volta', '') > hoje for e in evs):
            raise ValueError(f"{j['nome']} já está no departamento médico.")
        volta = sim.d2s(sim.s2d(hoje) + dt.timedelta(days=dias))
        evs.append({'id': gestao.novo_id(evs, 'ev'), 'data': hoje, 'jogador_id': j['id'], 'jogador': j['nome'],
                    'tipo': 'lesao', 'origem': 'teste', 'titulo': 'Entorse de tornozelo (teste)',
                    'texto': f"Lesão de teste criada no espaço de teste. Volta prevista: {sim.s2d(volta).strftime('%d/%m/%Y')}.",
                    'volta': volta, 'dias': dias})

    def _preparar_lesao(self, car, ev, ids, hoje):
        """Coloca a lesão do app no save em memória (lista de afastados, mensagem do médico e os dias que o jogo
        conta). Devolve o desfazer; quem chama grava."""
        d = bytes(car.sf.data)
        cont = savedata.contratos_clube(d, ids).get(ev['jogador_id'])
        if not cont:
            raise ValueError(f"Não achei o registro de {ev['jogador']} no save.")
        # campeonato do último jogo do clube (o jogador fica fora de todos, mas o jogo anota um)
        comp = 17
        meus = [p for p in getattr(self, '_partidas', None) or [] if self.tid() in (p['mandante'], p['visitante'])
                and p['data'] <= hoje and p.get('escalacao_mandante')]
        if meus:
            comp = max(meus, key=lambda p: p['data'])['torneio'] & 0x3FF
        dia = min(ev['data'], hoje)
        desfazer = savedata.preparar_lesao(car.sf.data, ev['jogador_id'], cont['nreg'], dia, ev['volta'], comp,
                                           codigo=medico.codigo_jogo(ev))
        try:
            dias = self._dias_lesao(car, ev, hoje)
            desfazer += savedata.preparar_dias_lesao(car.sf.data, ev['jogador_id'], dias, self.tid(), cont['nreg'])
        except Exception:
            for o, b in reversed(desfazer):
                car.sf.data[o:o + len(b)] = b
            raise
        return desfazer

    @staticmethod
    def _dias_lesao(car, ev, hoje):
        hoje_jogo = sim.d2s(car.date) if car.date else hoje
        return max(1, (sim.s2d(ev['volta']) - sim.s2d(hoje_jogo)).days)

    def lesao_no_jogo(self, ev_id):
        """Leva uma lesão do departamento médico do app para o jogo (botão do DM)."""
        car = self.career
        st = self.state or {}
        if not car or not st.get('data'):
            raise ValueError('O app ainda não leu o save.')
        ev = next((e for e in (st.get('gestao') or {}).get('eventos', []) if e.get('id') == ev_id), None)
        if not ev or ev.get('tipo') != 'lesao':
            raise ValueError('Essa lesão não existe mais no departamento médico.')
        hoje = st['data']
        if ev['volta'] <= hoje:
            raise ValueError(f"{ev['jogador']} já está liberado pelo departamento médico.")
        noj = next((j.get('afastado_jogo') for j in self.elenco or [] if j['id'] == ev['jogador_id']), None)
        if noj and noj.get('volta') == ev['volta']:
            raise ValueError(f"{ev['jogador']} já está afastado no jogo até essa data.")
        self.gravacao_liberada('lesao_jogo')
        if os.path.getmtime(car.path) != car.mtime:
            raise ValueError('O jogo salvou de novo. Espere o app ler o save e tente outra vez.')
        ids = [j['id'] for j in self.elenco or []]
        d_antes = bytes(car.sf.data)
        desfazer = self._preparar_lesao(car, ev, ids, hoje)
        try:
            car.write(os.path.join(DATA, 'backups_save'), log, f"lesão no jogo: {ev['jogador']}")
        except Exception:
            for o, b in reversed(desfazer):
                car.sf.data[o:o + len(b)] = b
            raise
        self.save_mtime = car.mtime
        self._afastados_jogo(car, None)
        ev['no_jogo'] = {'em': hoje, 'volta': ev['volta']}
        log('lesão gravada no jogo:', ev['jogador'], 'volta', ev['volta'])
        quando = sim.s2d(ev['volta']).strftime('%d/%m/%Y')
        if self.vivo_lote(d_antes, dias={ev['jogador_id']: self._dias_lesao(car, ev, hoje)}, motivo=f"lesão de {ev['jogador']}"):
            self.status['aviso'] = (f"{ev['jogador']} afastado até {quando}: já fica fora no jogo aberto. A mensagem do "
                                    'médico aparece no PES depois que você voltar ao menu principal e carregar a carreira '
                                    '(se salvar antes, o app completa sozinho quando o PES estiver no menu).')
        else:
            self.status['aviso'] = (f"{ev['jogador']} afastado até {quando}: deve aparecer lesionado no plano de jogo, com "
                                    'a mensagem do médico. ' + self._vale_quando())
        self.escalacao_processar(car)

    def sincronizar_jogo(self):
        """Leva ao jogo, sozinho, o que o app decidiu: lesões do departamento médico e a moral (seta de condição)
        mexida por imprensa, coletiva, vestiário etc. Uma gravação só, com cópia de segurança."""
        car, st = self.career, self.state or {}
        if not car or not st.get('data') or not self.elenco or not CFG.get('sincronizar_jogo', True):
            return
        if savedata.TRAVA and savedata.TRAVA(car.path):
            return
        if os.path.getmtime(car.path) != car.mtime or time.time() < getattr(self, '_prox_sinc', 0):
            return
        hoje = st['data']
        g = st.setdefault('gestao', {})
        if not g.get('moral_jogo_desde'):            # efeitos antigos ficam só no app
            g['moral_jogo_desde'] = hoje
            for a in g.get('moral_aj', []):
                a['jogo'] = True
        ids = [j['id'] for j in self.elenco]
        afj = {j['id']: j.get('afastado_jogo') for j in self.elenco}
        try:                                  # dias de lesão que o jogo está contando (vale mesmo sem a mensagem)
            contando = savedata.dias_lesao_jogo(bytes(car.sf.data), ids, self.tid())
        except Exception:
            contando = {}
        lesoes = [e for e in g.get('eventos', []) if e.get('tipo') == 'lesao' and e.get('volta', '') > hoje
                  and e.get('jogador_id') in afj and not (afj[e['jogador_id']] or {}).get('volta') == e['volta']
                  and not ((e.get('no_jogo') or {}).get('volta') == e['volta'] and contando.get(e['jogador_id']))
                  and (e.get('no_jogo_tent') or 0) < 3]
        # 4.45: lesão pela metade (o PES salvou por cima com a carreira aberta: ficou só o contador de dias, sem a
        # vaga na lista de afastados e sem a mensagem do médico). Suspeita da queda de 04/12 na entrada do jogo.
        # Completa quando o PES estiver fechado ou no menu principal (aí o jogo lê o save ao carregar a carreira).
        if not self.game_running() or self.jogo_no_menu():
            for e in g.get('eventos', []):
                aj = afj.get(e.get('jogador_id')) or {}
                if (e.get('tipo') == 'lesao' and e.get('volta', '') > hoje and (e.get('no_jogo') or {}).get('volta')
                        and aj and aj.get('data') is None and contando.get(e['jogador_id'])
                        and (e.get('reparo') or 0) < 2 and e not in lesoes):
                    e['reparo'] = (e.get('reparo') or 0) + 1
                    log('lesão pela metade no save, completando:', e.get('jogador'))
                    lesoes.append(e)
        setas_novas, usados = gestao.moral_para_jogo(st, self.elenco, getattr(self, 'setas_jogo', {}) or {})
        if not lesoes and not setas_novas:
            for a in usados:                  # nada a mudar na seta (já no limite): conta como levado
                a['jogo'] = True
            return
        desfazer, feitas = [], []
        d_antes = bytes(car.sf.data)
        try:
            for ev in lesoes:
                ev['no_jogo_tent'] = (ev.get('no_jogo_tent') or 0) + 1
                try:
                    desfazer += self._preparar_lesao(car, ev, ids, hoje)
                    feitas.append(ev)
                except Exception as e:
                    log('lesão não foi para o jogo:', ev.get('jogador'), e)
            if setas_novas:
                desfazer += savedata.preparar_setas(car.sf.data, setas_novas, self.tid())
            if not desfazer:
                return
            partes = []
            if feitas:
                partes.append('lesão: ' + ', '.join(e['jogador'] for e in feitas))
            if setas_novas:
                partes.append(f'moral de {len(setas_novas)} jogador(es)')
            car.write(os.path.join(DATA, 'backups_save'), log, 'app no jogo: ' + '; '.join(partes))
        except Exception as e:
            for o, b in reversed(desfazer):
                car.sf.data[o:o + len(b)] = b
            log('não levou ao jogo:', e)
            self._prox_sinc = time.time() + 30
            return
        self.save_mtime = car.mtime
        for ev in feitas:
            ev['no_jogo'] = {'em': hoje, 'volta': ev['volta']}
        for a in usados:
            a['jogo'] = True
        nomes = {j['id']: j['nome'] for j in self.elenco}
        for pid, v in setas_novas.items():
            self.setas_jogo[pid] = v
            for j in self.elenco:
                if j['id'] == pid:
                    j['moral'] = v
        self._afastados_jogo(car, None)
        reg = st.setdefault('no_jogo_hist', [])
        reg.append({'data': hoje, 'lesoes': [e['jogador'] for e in feitas],
                    'setas': {nomes.get(p, str(p)): v for p, v in setas_novas.items()}})
        st['no_jogo_hist'] = reg[-60:]
        log('levado ao jogo:', '; '.join(partes))
        self.status['aviso'] = 'Levei ao jogo: ' + '; '.join(partes) + '. ' + self._vale_quando()
        self.state['aviso_recarregar'] = True
        if self.vivo_lote(d_antes, setas_novas, {e['jogador_id']: self._dias_lesao(car, e, hoje) for e in feitas},
                          motivo='; '.join(partes)):
            self.status['aviso'] = 'Levando ao jogo aberto: ' + '; '.join(partes) + '.'
        if feitas:                            # lesionado sai dos relacionados já, sem esperar o próximo save
            self.escalacao_processar(car)


    # ----- jogo aberto: o módulo AppCarreiraJogo.lua aplica na memória (sem recarregar a carreira) -----
    def _aviso_ok(self):
        """Botão Entendi: some com o aviso e não mostra de novo o MESMO texto (os avisos de espera, como 'volte ao
        menu principal', são refeitos a cada poucos segundos e voltavam logo depois do clique)."""
        a = self.status.get('aviso')
        agora = time.time()
        v = {k: t for k, t in (getattr(self, 'avisos_vistos', None) or {}).items() if agora - t < 600}
        if a:
            v[a] = agora                    # o mesmo texto fica escondido por 10 minutos
        self.avisos_vistos = v
        self.status['aviso'] = None

    def _vale_quando(self):
        """4.45: quando vale o que o app acabou de gravar no save (quando não deu para levar ao jogo aberto)."""
        if not self.game_running():
            return 'Vale quando você abrir a carreira no PES.'
        if self.jogo_no_menu():
            return 'Vale quando você carregar a carreira no PES.'
        return ('No PES, volte ao menu principal e carregue a carreira de novo para valer '
                '(não salve antes de recarregar, senão o jogo grava por cima).')

    def jogo_no_menu(self):
        """4.38: PES aberto no MENU PRINCIPAL, sem carreira carregada, e voltou ao menu DEPOIS do último save
        (módulo 0.15: evento context_reset do Sider). Aí gravar o save é seguro: o jogo lê o arquivo ao carregar."""
        e = self.vivo_estado()
        if not e.get('menu') or not self.career:
            return False
        try:
            return e.get('menu_hora', 0) >= os.path.getmtime(self.career.path) - 1
        except OSError:
            return False

    def vivo_estado(self):
        if not CFG.get('pasta_jogo') or not CFG.get('jogo_vivo', True):
            return {'aberto': False, 'pronto': False}
        return jogovivo.estado(CFG['pasta_jogo'])

    def vivo_lote(self, d_antes, setas=None, dias=None, dinheiro=0, motivo='', trocas=None, plano=None, energia=None,
                  contratos=None, bandeiras=None):
        """Põe na fila para o jogo aberto a mesma mudança que acabou de ir para o save. d_antes = save ANTES dela
        (o módulo confere se a carreira aberta é essa). setas/dias: {id: valor}; dinheiro em euros.
        Mudança no save + na memória vale uma vez só: se recarregar, vem do save; se salvar no jogo, vem da memória."""
        e = self.vivo_estado()
        if trocas and not e.get('trocas'):
            trocas = None                     # módulo antigo (0.3) não sabe trocar trechos
        if plano and not e.get('plano'):
            plano = None
        if not e.get('energia'):
            energia = contratos = None
        if not e.get('bandeiras'):
            bandeiras = None
        if not e.get('pronto') or not (setas or dias or dinheiro or trocas or plano or energia or contratos or bandeiras):
            return False
        ids = [j['id'] for j in self.elenco or []]
        cont = savedata.contratos_clube(d_antes, ids)
        sj = savedata.setas_jogo(d_antes, ids, self.tid())
        dj = savedata.dias_lesao_jogo(d_antes, ids, self.tid())
        conf = [[cont[p]['nreg'], p, sj[p], dj.get(p) or 0] for p in ids if p in cont and p in sj]
        fin = savedata.find_finance_block(d_antes)
        orc = struct.unpack_from('<i', d_antes, fin)[0] if fin is not None else None
        nr = lambda m: [[cont[p]['nreg'], p, v] for p, v in (m or {}).items() if p in cont]
        lote = {'sessao': e.get('sessao'), 'conf': conf, 'orc_antes': orc, 'setas': nr(setas), 'dias': nr(dias),
                'dinheiro': int(round((dinheiro or 0) / savedata.UNIT)), 'motivo': motivo, 'criado': time.time(),
                'trocas': [[bytes(a).hex(), bytes(b).hex()] for a, b in (trocas or [])],
                'plano': plano, 'energia': nr(energia),
                'contratos': [[cont[p]['nreg'], p, f, sal] for p, (f, sal) in (contratos or {}).items() if p in cont],
                'bandeiras': [[cont[p]['nreg'], p, off, mask, on] for p, off, mask, on in (bandeiras or []) if p in cont]}
        self.state.setdefault('vivo_fila', []).append(lote)
        self.vivo_conferir()
        return True

    def vivo_escalacao(self, d_antes, motivo):
        """Leva ao jogo aberto o plano de jogo que acabou de ir para o save (escalação, formação, capitão):
        a cópia do bloco do Master League e o plano de 628 B que o jogo usa de verdade (mesma estrutura do EDIT:
        formação ativa 0x1E0 antes da escalação, batedores e capitão logo depois)."""
        car, esc = self.career, self.escalacao
        if not car or not esc:
            return False
        o = esc['off']
        f = o - escalacao.OFF_FORM_ATIVA
        d = bytes(car.sf.data)
        if d_antes[f:o + 0x40] == d[f:o + 0x40]:
            return False
        trechos = [(0, d_antes[o:o + escalacao.TAM], d[o:o + escalacao.TAM]),
                   (-escalacao.OFF_FORM_ATIVA, d_antes[f:f + 3 * escalacao.N_TIT], d[f:f + 3 * escalacao.N_TIT])]
        b0 = o + escalacao.OFF_BOLA
        if d_antes[b0:b0 + 10] != d[b0:b0 + 10]:
            trechos.append((escalacao.OFF_BOLA, d_antes[b0:b0 + 10], d[b0:b0 + 10]))
        if self.vivo_estado().get('formacao'):
            # 0.8: acha o plano de jogo pela tática (a escalação na memória pode estar noutra ordem que a do save)
            plano = {'formacao': [d_antes[f:f + 99].hex(), d[f:f + 33].hex(), d[o:o + escalacao.TAM].hex(),
                                  d[b0:b0 + 10].hex()]}
        else:
            plano = {'ancora': d_antes[o:o + escalacao.TAM].hex(),
                     'trechos': [[rel, a.hex(), b.hex()] for rel, a, b in trechos]}
        return self.vivo_lote(d_antes, motivo=motivo, plano=plano,
                              trocas=[(d_antes[o:o + 0x40], d[o:o + 0x40])])    # cópia do save (só a escalação:
        # um trecho com formação + escalação juntas viraria, ele mesmo, um "plano" falso na memória do Lua)

    # ----- 4.25: o mundo pela tabela de todos os jogadores -----
    def _info_jogadores(self):
        pool = self.pool_mercado() or []
        if getattr(self, '_info_src', None) is not pool:
            self._info, self._info_src = {j['id']: j for j in pool}, pool
        return self._info.get

    def _mv_ctx(self):
        pais = lambda t: mercado.local_do_time(self.mapa, t)[1] if t is not None else None
        return {'meu_tid': self.tid(), 'meu_pais': pais(self.tid()), 'pais_de': pais}

    def mundo_vivo_processar(self, antes=None):
        """Depois de cada leitura da tabela do jogo: transferências do mundo e vitrine."""
        st, T = self.state, getattr(self, 'todos_jogo', None)
        if not st or not T or not st.get('data'):
            return
        info, ctx, hoje = self._info_jogadores(), self._mv_ctx(), st['data']
        feitos = []
        if antes:
            feitos += mundo_vivo.transferencias_vivo(st, {k: v.get('time_id') for k, v in antes.items()},
                                                     {k: v.get('time_id') for k, v in T.items()}, info, self._nome_clube, ctx, hoje)
        obs = [o['id'] for o in (st.get('mercado') or {}).get('observados') or []]
        vit = mundo_vivo.vitrine(st, T, info, self._nome_clube, ctx, hoje, obs)
        for v in vit:
            if v['observado']:
                self._msg_app('Auxiliar técnico', f"{v['nome']} está à venda",
                              f"Professor, o {v['clube']} colocou o {v['nome']} na lista de negociáveis. É um dos que eu "
                              f"observava: agora sai mais barato. Se quiser, indique ao diretor na aba Mercado.")
        if feitos or vit:
            log('mundo ao vivo:', len(feitos), 'transferências,', len(vit), 'na vitrine')

    def _opiniao_proposta(self, pid):
        """4.30: o que diretoria, auxiliar e torcida acham de vender esse jogador (propostas que chegam pelo PES)."""
        el = sorted(self.elenco or [], key=lambda j: -(j.get('cgj') or 0))
        j = next((x for x in el if x['id'] == pid), None)
        if not j:
            return None
        rank = el.index(j) + 1
        idade = j.get('idade') or 25
        try:
            idolo = vestiario.idolo(self.state) or ''
        except Exception:
            idolo = ''
        orc = ((self.state or {}).get('dinheiro') or {}).get('orc_transf') or 0
        aux = ('É titular e peça-chave: só venderia por muito dinheiro.' if rank <= 5 else
               'Está no grupo, mas dá para repor.' if rank <= 14 else 'Joga pouco: a venda não atrapalha o time.')
        dire = ('Boa hora de vender: está com idade alta e o valor só cai.' if idade >= 30 and rank > 5 else
                'O caixa está apertado: a diretoria gostaria de vender.' if orc < 2_000_000 else
                'Jovem e valorizando: a diretoria prefere segurar.' if idade <= 23 else 'A diretoria deixa com você.')
        tor = ('A torcida vai protestar: é o ídolo do time.' if idolo and idolo == j['nome'] else
               'A torcida vai reclamar de perder um titular.' if rank <= 8 else 'A torcida mal vai sentir.')
        return {'auxiliar': aux, 'diretoria': dire, 'torcida': tor}

    def lista_venda_sincronizar(self):
        """4.30: quem você libera para negociação no app entra na LISTA DE TRANSFERÊNCIAS do próprio PES (jogo
        aberto, id+0x11A bit 1); os clubes do jogo passam a fazer propostas. Tirou da lista no app, sai no jogo.
        Vale enquanto o jogo está aberto; salvando no PES, fica no save."""
        st, car = self.state, self.career
        T = getattr(self, 'todos_jogo', None)
        # 4.33: o teste de 03/12 mostrou que só a marca na memória não põe o jogador na lista do PES; desligado até
        # acharmos onde o jogo guarda a lista. E nunca tira do jogo quem você listou lá (antes o app tirava).
        if not st or not car or not T or not CFG.get('lista_venda_no_jogo', False):
            return
        e = self.vivo_estado()
        if not e.get('pronto') or not e.get('bandeiras'):
            return
        meus = {j['id'] for j in self.elenco or []}
        quer = set((st.get('mercado') or {}).get('listados') or []) & meus
        antes = set(st['lista_venda_quer']) if 'lista_venda_quer' in st else set(quer)
        st['lista_venda_quer'] = sorted(quer)
        enviado = {int(k): v for k, v in (st.get('lista_venda_enviado') or {}).items()}
        mud = []
        for pid in meus:
            no_jogo = bool((T.get(pid) or {}).get('transferencia'))
            alvo = pid in quer
            if alvo != (pid in antes):                    # você mudou no app: leva ao jogo
                if no_jogo != alvo:
                    mud.append((pid, 0x11A, 0x02, alvo))
            elif no_jogo and not alvo and enviado.get(pid) is not False:
                pass                                      # listado no próprio jogo: o app não mexe
        if not mud:
            return
        nomes = {j['id']: j['nome'] for j in self.elenco or []}
        if self.vivo_lote(bytes(car.sf.data), bandeiras=mud,
                          motivo='lista de transferências: ' + ', '.join(('+' if on else '-') + nomes.get(p, str(p)) for p, _o, _m, on in mud)):
            st['lista_venda_enviado'] = {**{str(k): v for k, v in enviado.items()}, **{str(p): on for p, _o, _m, on in mud}}
            log('lista de transferências no jogo:', mud)

    def lista_venda_ler(self):
        """4.42.3: depois de um save do PES, quem você tirou da lista de transferências direto no jogo sai também do
        'À venda' do app (senão o app mostraria o jogador à venda e poderia colocá-lo de volta)."""
        st, car = self.state, self.career
        if not st or not car or not self.elenco:
            return
        m = st.get('mercado') or {}
        quer = set(m.get('listados') or [])
        if quer != set(st.get('lista_save_quer') or []):
            return                                   # mudança do app ainda não gravada: espera
        atual = savedata.listas_jogo(bytes(car.sf.data), [j['id'] for j in self.elenco], self.tid())
        sairam = {p for p in quer if p in atual and not atual[p] & savedata.LISTA_TRANSF}
        if sairam:
            m['listados'] = [p for p in m.get('listados') or [] if p not in sairam]
            st['lista_save_quer'] = sorted(set(m['listados']))
            nomes = {j['id']: j['nome'] for j in self.elenco}
            log('tirados da lista no PES:', ', '.join(nomes.get(p, str(p)) for p in sairam))

    def lista_venda_no_save(self):
        """4.42: quem você coloca à venda (ou tira) no app vai para a LISTA DE TRANSFERÊNCIAS do PES pelo save: bit 0
        do byte id+0x76 da ficha do jogador (o mesmo que o jogo grava quando você lista pelo menu Negociações).
        Só leva o que mudou no app; nunca tira quem você listou direto no PES. Grava com o PES fechado ou no menu
        principal (como as transferências). Tipo de gravação 'lista_venda' (espaço de teste até confirmar)."""
        st, car = self.state, self.career
        if not st or not car or not self.elenco:
            return
        meus = {j['id'] for j in self.elenco}
        quer = set((st.get('mercado') or {}).get('listados') or []) & meus
        antes = set(st.get('lista_save_quer') or [])
        if quer == antes:
            return
        try:
            self.gravacao_liberada('lista_venda')
        except ValueError:
            return
        if os.path.getmtime(car.path) != car.mtime or (savedata.TRAVA and savedata.TRAVA(car.path)):
            return
        if self.game_running() and not self.jogo_no_menu():
            self.status['aviso'] = ('Lista de transferências: para entrar no PES, salve a carreira e volte ao menu '
                                    'principal (ou feche o jogo). O app grava sozinho.')
            return
        atual = savedata.listas_jogo(bytes(car.sf.data), sorted(meus), self.tid())
        mud = {}
        for pid in (quer ^ antes):
            alvo = pid in quer
            if pid in atual and bool(atual[pid] & savedata.LISTA_TRANSF) != alvo:
                mud[pid] = (savedata.LISTA_TRANSF, alvo)
        if mud:
            desf = []
            try:
                desf = savedata.preparar_listas(car.sf.data, mud, self.tid())
                nomes = {j['id']: j['nome'] for j in self.elenco}
                txt = ', '.join(('+' if on else '−') + nomes.get(p, str(p)) for p, (_b, on) in mud.items())
                car.write(os.path.join(DATA, 'backups_save'), log, 'lista de transferências: ' + txt)
            except Exception as ex:
                for o, b_ in reversed(desf):
                    car.sf.data[o:o + len(b_)] = b_
                log('lista de transferências não gravada:', ex)
                return
            self.save_mtime = car.mtime
            log('lista de transferências no save:', txt)
            self.status['aviso'] = f'Lista de transferências do PES atualizada ({txt}). Carregue a carreira no jogo.'
        st['lista_save_quer'] = sorted(quer)

    def todos_jogo_atualizar(self, e, pasta):
        """4.21: tabela de TODOS os jogadores do Master League lida da memória (valor de mercado, clube atual,
        contrato, salário, lesão e listas). Pede uma leitura por save novo (ou a cada 15 min) e recarrega o arquivo."""
        if not e.get('todos') or self.partida_ao_vivo():
            return                       # 4.38.3: nada de leitura pesada no meio do jogo
        car = self.career
        chave = (car.path, car.mtime) if car else None
        if getattr(self, '_todos_pedido', None) != chave or time.time() - getattr(self, '_todos_t', 0) > 300:
            self._todos_pedido, self._todos_t = chave, time.time()
            jogovivo.pedir_todos(pasta)
        try:
            mt = os.path.getmtime(os.path.join(jogovivo.pasta(pasta), 'todos_jogadores.bin'))
        except OSError:
            return
        if mt == getattr(self, '_todos_mt', None):
            return
        T = jogovivo.ler_todos(pasta)
        if T and T['jogadores']:
            self._todos_mt = mt
            antes_t = getattr(self, 'todos_jogo', None)
            self.todos_jogo = T['jogadores']
            self._pool_chave = None              # o mercado refaz a lista com os números do jogo
            if self.state is not None:
                self.state['todos_jogo_lido'] = time.strftime('%d/%m %H:%M')
            log('todos os jogadores lidos do jogo aberto:', len(T['jogadores']))
            try:
                self.mundo_vivo_processar(antes_t)
                self.lista_venda_sincronizar()
            except Exception:
                log(traceback.format_exc())

    def vivo_leitura(self):
        """4.19: com o PES aberto, o módulo acha o Master League sozinho (pelo orçamento do save, sem o menu de
        Negociações) e devolve a cada ~5 s setas, dias de lesão, energia, contrato e orçamento de verdade."""
        e = self.vivo_estado()
        car = self.career
        if not e.get('aberto') or not car or car.fin_off is None or not self.elenco:
            return
        pasta = CFG['pasta_jogo']
        chave = (car.path, car.mtime, e.get('sessao'))        # jogo reaberto = dica nova para o módulo
        if getattr(self, '_vivo_chave', None) != chave:
            self._vivo_chave = chave
            d = bytes(car.sf.data)
            g = lambda k: struct.unpack_from('<i', d, car.fin_off + savedata.FIN[k])[0]
            if not e.get('pronto'):
                jogovivo.escrever_dica(pasta, g('orc_transf'), g('orc_transf_2'), g('teto_salario'))
            cont = savedata.contratos_clube(d, [j['id'] for j in self.elenco])
            self._vivo_pares = [(c['nreg'], pid) for pid, c in cont.items()]
        if not e.get('pronto') or not getattr(self, '_vivo_pares', None):
            return
        self.todos_jogo_atualizar(e, pasta)
        jogovivo.pedir_leitura(pasta, self._vivo_pares, car.date)
        try:
            mt = os.path.getmtime(os.path.join(jogovivo.pasta(pasta), 'estado_jogo.txt'))
        except OSError:
            return
        if mt == getattr(self, '_vivo_mt', None):
            return
        self._vivo_mt = mt
        est = jogovivo.ler_estado(pasta)
        if not est or time.time() - est.get('hora', 0) > 30:
            return
        js = est['jogadores']
        for j in self.elenco:
            x = js.get(j['id'])
            if not x:
                continue
            j['moral'] = x['seta']
            j['energia'] = x['energia']
            j['dias_lesao_jogo'] = x['dias']
            j['contrato_ate'] = x['fim']
            j['salario_jogo'] = x['salario']
            if getattr(self, 'setas_jogo', None) is not None:
                self.setas_jogo[j['id']] = x['seta']
        self.moral_data = 'jogo aberto ' + time.strftime('%H:%M:%S')
        if est.get('orc') is not None and self.state is not None:
            self.state.setdefault('dinheiro', {})['orc_transf'] = est['orc'] * savedata.UNIT
        self.vivo_lido = {'hora': est.get('hora'), 'jogadores': len(js), 'data': est.get('data'), 'datas': est.get('datas')}
        self.energia_viva = {pid: x['energia'] for pid, x in js.items()}
        self._energia_programa(car)
        if est.get('data'):
            try:
                self.avanco_vivo(est['data'], car)
            except Exception:
                log(traceback.format_exc())

    def avanco_vivo(self, data_txt, car):
        """4.24: o módulo 0.12 lê a data do jogo na memória. Quando o calendário anda no PES (sem salvar), o app
        anda junto: patrocinadores, diretoria, mercado, comissão, DM e mensagens chegam no dia certo. Os resultados
        dos jogos continuam vindo do save."""
        st = self.state
        if not st or not st.get('data') or not self.engine or not CFG.get('data_ao_vivo', True):
            return
        try:
            nova = dt.date.fromisoformat(data_txt)
        except ValueError:
            return
        atual = sim.s2d(st['data'])
        base_save = car.date or atual
        if nova <= atual or nova < base_save or (nova - base_save).days > 60:
            return
        if time.time() - getattr(self, '_vivo_avanco_t', 0) < 15:
            return                                   # o jogo está passando dias rápido: junta numa volta só
        self._vivo_avanco_t = time.time()

        class _CarNaData:
            def __init__(s, c, d):
                s._c, s.date = c, d

            def __getattr__(s, k):
                return getattr(s._c, k)
        cd = _CarNaData(car, nova)
        self.engine.avancar(nova)
        st['data_vivo'] = {'data': sim.d2s(nova), 'save': sim.d2s(base_save), 'em': time.strftime('%d/%m %H:%M:%S')}
        for f in (self.presidente_processar, lambda: self.carreira_processar(cd, False)):
            try:
                f()
            except Exception:
                log(traceback.format_exc())
        self.aplicar_creditos()
        self.persist()
        log('data do jogo ao vivo:', sim.d2s(nova), '(save em', sim.d2s(base_save) + ')')

    def _energia_programa(self, car):
        """Programa de recuperação (depois de cada jogo) e volta sem ritmo, direto na energia do jogo aberto."""
        st = self.state
        if not st or not getattr(self, 'energia_viva', None):
            return
        meus = [p for p in getattr(self, '_partidas', None) or [] if self.tid() in (p['mandante'], p['visitante'])
                and p.get('escalacao_mandante')]
        ultima = max(meus, key=lambda p: p['data'])['data'] if meus else None
        novos = medico.recuperar_vivo(st, self.energia_viva, ultima)
        pend = {int(k): v for k, v in (st.get('energia_vivo') or {}).items()}
        novos.update({k: v for k, v in pend.items() if k in self.energia_viva})
        if not novos:
            return
        nomes = {j['id']: j['nome'] for j in self.elenco or []}
        if self.vivo_lote(bytes(car.sf.data), energia=novos, motivo='energia: ' + ', '.join(
                f"{nomes.get(p, p)} {self.energia_viva.get(p)}%→{v}%" for p, v in list(novos.items())[:4])):
            st['energia_vivo'] = {}
            log('energia levada ao jogo aberto:', novos)

    def renovacoes_conferir(self):
        """4.42.2: depois que o PES salva de novo, confere se a renovação gravada pelo app continua no save. Se o jogo
        voltou o contrato antigo (salvou com a carreira aberta), volta para a fila; no máximo 2 vezes."""
        car, st = self.career, self.state or {}
        if not car or not st.get('data'):
            return
        rs = [r for r in (st.get('elenco_gestao') or {}).get('renovacoes', [])
              if r.get('status') == 'renovado' and (r.get('no_jogo') or {}).get('fim')
              and not r['no_jogo'].get('conferido') and car.mtime > (r['no_jogo'].get('mtime') or 0) + 1]
        if not rs:
            return
        cont = savedata.contratos_clube(bytes(car.sf.data), [j['id'] for j in self.elenco or []])
        for r in rs:
            c = cont.get(r['id'])
            if not c:
                continue
            if c['fim'] == r['no_jogo']['fim']:
                r['no_jogo']['conferido'] = True
            elif r.get('fim') and c['fim'] == r['fim'] and (r.get('revertida') or 0) < 2:
                r['revertida'] = (r.get('revertida') or 0) + 1
                r.pop('no_jogo', None)
                log('renovação desfeita pelo jogo, vai de novo:', r.get('nome'))

    def renovacoes_no_jogo(self):
        """Renovação acertada pelo diretor vai para o jogo: fim do contrato e salário no save (tabela de contratos
        e ficha do jogador) e, com o PES aberto, na hora."""
        car, st = self.career, self.state or {}
        if not car or not st.get('data') or not gestao_elenco.GRAVAR_NO_SAVE:
            return
        rs = [r for r in (st.get('elenco_gestao') or {}).get('renovacoes', [])
              if r.get('status') == 'renovado' and not r.get('no_jogo') and r.get('anos')]
        if not rs or os.path.getmtime(car.path) != car.mtime:
            return
        if self.game_running() and not self.jogo_no_menu():
            # 4.42.2: com a carreira carregada, o PES monta a tabela de contratos da memória ao salvar e desfazia a
            # renovação gravada pelo app. Espera o jogo ir ao menu principal (ou fechar), como nas transferências.
            self.status['aviso'] = ('Renovação acertada (' + ', '.join(r['nome'] for r in rs) + '): para valer no PES, '
                                    'salve a carreira e volte ao menu principal (ou feche o jogo). O app grava sozinho.')
            return
        d = bytes(car.sf.data)
        ids = [j['id'] for j in self.elenco or []]
        cont = savedata.contratos_clube(d, ids)
        desfazer, feitas = [], {}
        for r in rs:
            c = cont.get(r['id'])
            if not c:
                r['no_jogo'] = {'erro': 'jogador fora do elenco'}
                continue
            if r.get('fim') and c['fim'] != r['fim']:
                r['no_jogo'] = {'erro': 'contrato já mudou no jogo'}
                continue
            y, m, dd = c['fim'].split('-')
            fim = f"{int(y) + int(r['anos'])}-{m}-{dd}"
            sal = int(round(c['salario'] * (1 + (r.get('aumento') or 0) / 100) / 1000) * 1000)
            try:
                desfazer += savedata.preparar_contrato(car.sf.data, r['id'], fim, sal, car.team_id, c['nreg'])
                feitas[r['id']] = (fim, sal, r)
            except Exception as e:
                log('renovação não foi para o save:', r.get('nome'), e)
        if not feitas:
            return
        try:
            car.write(os.path.join(DATA, 'backups_save'), log, 'renovação: ' + ', '.join(x[2]['nome'] for x in feitas.values()))
        except Exception as e:
            for o, b_ in reversed(desfazer):
                car.sf.data[o:o + len(b_)] = b_
            log('renovação não gravada:', e)
            return
        self.save_mtime = car.mtime
        for pid, (fim, sal, r) in feitas.items():
            r['no_jogo'] = {'fim': fim, 'salario': sal, 'em': st.get('data'), 'mtime': car.mtime}
            for j in self.elenco or []:
                if j['id'] == pid:
                    j['contrato_ate'] = fim
        txt = ', '.join(f"{r['nome']} até {sim.s2d(fim).strftime('%d/%m/%Y')}" for fim, sal, r in feitas.values())
        if self.vivo_lote(d, contratos={pid: (fim, sal) for pid, (fim, sal, r) in feitas.items()}, motivo='renovação: ' + txt):
            self.status['aviso'] = f'Renovação gravada: {txt}. Levando ao jogo aberto.'
        else:
            self.status['aviso'] = f'Renovação gravada no save: {txt}. Vale ao carregar a carreira no PES.'
        log('renovação gravada:', txt)

    # ----- 4.30: contrato mexido pelo técnico -----
    def ajustar_salario(self, pid, pct):
        """Punição (-10%) ou aumento por desempenho (+10%): vai para o contrato do save e do jogo aberto."""
        car, st = self.career, self.state
        if not car or not st:
            raise ValueError('Carregue a carreira primeiro.')
        if pct not in (-10, 10):
            raise ValueError('Ajuste inválido.')
        if self.game_running() and not self.jogo_no_menu():
            # 4.42.2: com a carreira carregada o PES desfaz a mudança de contrato quando salva
            raise ValueError('Com a carreira aberta no PES o jogo desfaz a mudança de salário. Salve, volte ao menu '
                             'principal e aperte de novo.')
        j = next((x for x in self.elenco or [] if x['id'] == pid), None)
        if not j:
            raise ValueError('Jogador não está no elenco.')
        g = gestao_elenco._g(st)
        hist = g.setdefault('salarios', [])
        ult = next((h for h in reversed(hist) if h['id'] == pid), None)
        if ult and (sim.s2d(st['data']) - sim.s2d(ult['data'])).days < 30:
            raise ValueError(f"O salário de {j['nome']} já mudou há menos de 30 dias.")
        d0 = bytes(car.sf.data)
        c = savedata.contratos_clube(d0, [x['id'] for x in self.elenco or []]).get(pid)
        if not c:
            raise ValueError('Não achei o contrato dele no save.')
        novo = int(round(c['salario'] * (1 + pct / 100) / 1000) * 1000)
        desf = savedata.preparar_contrato(car.sf.data, pid, c['fim'], novo, car.team_id, c['nreg'])
        try:
            car.write(os.path.join(DATA, 'backups_save'), log, f"salário de {j['nome']} {pct:+d}%")
        except Exception as e:
            for o, b_ in reversed(desf):
                car.sf.data[o:o + len(b_)] = b_
            raise ValueError(f'Não consegui gravar ({e}).')
        self.save_mtime = car.mtime
        ds = st['data']
        if pct < 0:
            gestao.moral_ajuste(st, j['nome'], -2, ds, 'salário reduzido como punição', 30)
            vestiario.mexer(st, -1, f"punição salarial a {j['nome']}", ds)
        else:
            gestao.moral_ajuste(st, j['nome'], 1, ds, 'aumento por desempenho', 30)
        hist.append({'id': pid, 'nome': j['nome'], 'pct': pct, 'de': c['salario'], 'para': novo, 'data': ds})
        g['salarios'] = hist[-40:]
        self.vivo_lote(d0, contratos={pid: (c['fim'], novo // savedata.UNIT)}, motivo=f"salário de {j['nome']} {pct:+d}%")
        self.sincronizar_jogo()
        return {'nome': j['nome'], 'de': c['salario'], 'para': novo}

    def rescindir(self, pid):
        """EXPERIMENTAL (espaço de teste até confirmar, tipo 'rescisao'): o contrato termina amanhã no save; o clube
        paga metade dos salários que faltavam."""
        # teste de 03/12: o contrato terminou na data, mas o PES manteve o jogador (o jogo só libera contrato vencido
        # no fim da temporada). Desligado até termos uma rescisão feita pelo próprio jogo para copiar.
        raise ValueError('A rescisão pelo app ainda não funciona no PES: o jogo só libera o jogador no fim da temporada.')
        self.gravacao_liberada('rescisao')
        car, st = self.career, self.state
        j = next((x for x in self.elenco or [] if x['id'] == pid), None)
        if not car or not st or not j:
            raise ValueError('Jogador não está no elenco.')
        d0 = bytes(car.sf.data)
        c = savedata.contratos_clube(d0, [x['id'] for x in self.elenco or []]).get(pid)
        if not c:
            raise ValueError('Não achei o contrato dele no save.')
        hoje = sim.s2d(st['data'])
        amanha = hoje + dt.timedelta(days=1)
        anos = max(0, (sim.s2d(c['fim']) - hoje).days / 365)
        multa = int(round(c['salario'] * anos * 0.5, -4))
        desf = savedata.preparar_contrato(car.sf.data, pid, sim.d2s(amanha), None, car.team_id, c['nreg'])
        try:
            car.write(os.path.join(DATA, 'backups_save'), log, f"rescisão de {j['nome']}")
        except Exception as e:
            for o, b_ in reversed(desf):
                car.sf.data[o:o + len(b_)] = b_
            raise ValueError(f'Não consegui gravar ({e}).')
        self.save_mtime = car.mtime
        if multa:
            st.setdefault('debitos', []).append({'data': st['data'], 'valor': multa, 'status': 'pendente',
                                                 'motivo': f"rescisão de {j['nome']}", 'origem': 'rescisao'})
            self.aplicar_creditos()
        self.vivo_lote(d0, contratos={pid: (sim.d2s(amanha), c['salario'] // savedata.UNIT)}, motivo=f"rescisão de {j['nome']}")
        st.setdefault('rescisoes', []).append({'id': pid, 'nome': j['nome'], 'data': st['data'], 'multa': multa})
        return {'nome': j['nome'], 'multa': multa}

    def capitao_sugestao(self):
        """Hierarquia: capitão fora dos titulares ou com moral baixa (seta ↓/↘) → o titular mais experiente e
        confiante assume. Grava pelo mesmo caminho do capitão/batedores (tipo bola_parada)."""
        esc = self.escalacao
        if not esc or not esc.get('bola'):
            return None
        vagas, ordem = esc['vagas'], esc['ordem']
        tit_vagas = list(ordem[:escalacao.N_TIT])
        el = {j['id']: j for j in self.elenco or []}
        cv = esc['bola'].get('capitao')
        cap_id = vagas[cv] if cv is not None and cv < len(vagas) else None
        cj = el.get(cap_id)
        tit_ids = {vagas[v] for v in tit_vagas if v is not None and v < len(vagas) and vagas[v]}
        moral = lambda j: j.get('moral') if j.get('moral') is not None else 2
        if cj and cap_id in tit_ids and moral(cj) >= 2:
            return None
        cands = [(v, el[vagas[v]]) for v in tit_vagas if v is not None and v < len(vagas) and vagas[v] in el]
        if not cands:
            return None
        nota = lambda j: (j.get('idade') or 25) * 1.5 + (j.get('cgj') or 70) + moral(j) * 4
        v_novo, novo = max(cands, key=lambda c: nota(c[1]))
        if novo['id'] == cap_id:
            return None
        motivo = ('o plano está sem capitão' if not cj else 'não está entre os titulares' if cap_id not in tit_ids
                  else 'está com a moral baixa')
        return {'atual': (cj or {}).get('nome'), 'novo_id': novo['id'], 'novo': novo['nome'], 'vaga': v_novo,
                'motivo': motivo, 'liberado': 'bola_parada' in CFG.get('gravacoes_confirmadas', []) or self.no_slot_teste()
                or 'bola_parada' in CONFIRMADAS_NO_JOGO}

    def _transf_manual(self, x, tipo, motivo=None):
        """Negócio que o app não grava: o diretor manda nas mensagens o que fazer no menu do PES."""
        st = self.state or {}
        j = x.get('jogador') or x
        nome = j.get('nome', '')
        v = x.get('custo') if tipo in ('compra', 'emprestimo') else x.get('valor')
        x['no_jogo'] = {'manual': True, 'em': st.get('data'), **({'motivo': motivo} if motivo else {})}
        oque = {'compra': 'a compra', 'venda': 'a venda', 'emprestimo': 'o empréstimo',
                'emprestimo_saida': 'o empréstimo'}[tipo]
        txt = f"Acertei {oque} de {nome}" + (f" por {sim.fmt_eur(v)}" if v else '') + '. '
        if motivo:
            txt += f'Não consegui deixar pronto no save ({motivo}). '
        txt += 'Para valer no jogo, faça a proposta (ou aceite a oferta) no menu Negociações do PES' + \
               (' com esse valor.' if v else '.')
        assunto = 'Faça no PES: ' + {'compra': 'contratar', 'venda': 'vender', 'emprestimo': 'pedir emprestado',
                                     'emprestimo_saida': 'emprestar'}[tipo] + ' ' + nome
        if self.engine:
            self.engine.s.setdefault('mensagens', []).append(
                {'id': self.engine._id(), 'data': st.get('data'), 'empresa': '__diretoria__',
                 'de': 'Diretor de futebol · ' + self.clube(), 'assunto': assunto, 'texto': txt,
                 'tipo': 'diretoria', 'oferta_id': None, 'lida': False})

    def _destino_emprestimo(self, d, e, meu_idx):
        """Índice do clube (na tabela do save) que recebe um jogador nosso emprestado: o destino sorteado pela
        diretoria, ou outro da lista de clubes de empréstimo que exista na carreira e tenha vaga no elenco."""
        nomes = [e.get('destino')] + [c for c in gestao_elenco.CLUBES_EMPRESTIMO if c != e.get('destino')]
        for nome in nomes:
            for tid in times.candidatos(nome or '', self.times.mapa)[:3]:
                idx = negocios_ml.indice_do_clube(d, tid)
                if idx is not None and idx != meu_idx and len(negocios_ml.elenco_clube(d, idx)) < 38:
                    return idx, nome
        return None, None

    def transferencias_no_jogo(self):
        """4.37: negócio acertado pelo diretor vira um negócio acertado do próprio PES no save (contrato novo,
        oferta, listas de acertados/chegadas, negócios da temporada, histórico e notícia, como o jogo grava). No dia
        da chegada o jogo troca o jogador de clube. Compras e empréstimos (entrando e saindo); vendas continuam no
        menu do PES. Só no espaço de teste até você marcar 'Funcionou no jogo' (tipo 'transferencia'); só com o PES
        fechado (o jogo trabalha com a cópia da memória e salvaria por cima)."""
        car, st = self.career, self.state or {}
        if not car or not st.get('data'):
            return
        m = mercado._m(st)
        g = gestao_elenco._g(st)
        for n in m['negociacoes']:
            # 4.38.1: recusado só porque o jogador também estava convocado (elenco da seleção): tenta de novo
            if 'exatamente um elenco' in str((n.get('no_jogo') or {}).get('motivo') or ''):
                n.pop('no_jogo', None)
        compras = [n for n in m['negociacoes'] if n['status'] in ('acertada', 'pronta') and not n.get('no_jogo')]
        vendas = [p for p in m['propostas'] if p['status'] in ('aprovada', 'pronta') and not p.get('no_jogo')]
        try:
            self.gravacao_liberada('transferencia')
            liberada = CFG.get('efetivar_transferencias', True)
        except ValueError:
            liberada = False
        # 4.39.1: empréstimo de saída marcado 'antigo' ou 'faça no PES' (de quando a gravação ainda não estava
        # liberada) volta para a fila se o jogador AINDA está no nosso elenco no save e o jogo não tem negócio com ele
        # (ou seja: ninguém fez no PES). Uma vez só por empréstimo.
        no_elenco = {x['id'] for x in self.elenco or []}
        # 4.39.2: empréstimo gravado no save e o jogador já saiu do nosso elenco no jogo → emprestado
        for e in g['emprestimos']:
            if e['status'] in ('acertado', 'pronta') and (e.get('no_jogo') or {}).get('gravado') and no_elenco \
                    and e['id'] not in no_elenco:
                e['status'] = 'emprestado'
                e['saiu'] = st['data']
                log('empréstimo confirmado no save (saiu do elenco):', e['nome'])
        cand =[e for e in g['emprestimos'] if e['status'] in ('acertado', 'pronta') and not e.get('reaberto')
                and ((e.get('no_jogo') or {}).get('antigo') or ((e.get('no_jogo') or {}).get('manual')
                                                                 and not e['no_jogo'].get('motivo')))
                and e['id'] in no_elenco]
        if liberada and cand:
            try:
                no_save = {n['id'] for n in savedata.negociacoes(bytes(car.sf.data))}
            except Exception:
                no_save = None
            for e in cand:
                if no_save is not None and e['id'] not in no_save:
                    e.pop('no_jogo', None)
                    e['reaberto'] = st['data']
                    log('empréstimo de saída volta para a fila (ainda no elenco):', e['nome'])
        saidas = [e for e in g['emprestimos'] if e['status'] in ('acertado', 'pronta') and not e.get('no_jogo')]
        hoje = sim.s2d(st['data'])
        for e in list(saidas):
            # empréstimo acertado há mais de 15 dias e o jogador já não está no elenco: foi feito no PES
            if e.get('resolvido') and (hoje - sim.s2d(e['resolvido'])).days > 15 and not e.get('reaberto') \
                    and no_elenco and e['id'] not in no_elenco:
                e['no_jogo'] = {'antigo': True}
                saidas.remove(e)
        if not (compras or vendas or saidas):
            return
        for p in vendas:
            self._transf_manual(p, 'venda')
        if not liberada:
            for n in compras:
                self._transf_manual(n, 'emprestimo' if n.get('tipo') == 'emprestimo' else 'compra')
            for e in saidas:
                self._transf_manual(e, 'emprestimo_saida')
            self.status['aviso'] = 'Negócio acertado pelo diretor: faça a transferência no menu Negociações do PES (veja as mensagens).'
            return
        if not (compras or saidas) or os.path.getmtime(car.path) != car.mtime:
            return
        if self.game_running() and not self.jogo_no_menu():
            nomes = ', '.join((x.get('jogador') or x)['nome'] for x in compras + saidas)
            self.status['aviso'] = (f'Negócio pronto ({nomes}). Para ele entrar no PES, SALVE a carreira no jogo e volte ao '
                                    'menu principal (ou feche o PES): o app grava no save sozinho e aí você carrega a '
                                    'carreira de novo.')
            return
        d = car.sf.data
        d_antes = bytes(d)
        meu = savedata.team_index(d_antes, car.team_id)
        fim_temp = dt.date(hoje.year if hoje.month < 9 else hoje.year + 1, 8, 31)
        feitos = []
        for n in compras:
            j = n['jogador']
            emp = n.get('tipo') == 'emprestimo'
            try:
                if meu is None:
                    raise negocios_ml.Recusado('clube não achado no save')
                custo = int(n.get('custo') or 0)
                if emp:
                    achado = negocios_ml.clube_do_jogador(d, j['id'], tid=j.get('time_id'))
                    if not achado:
                        raise negocios_ml.Recusado('jogador não está em um clube só')
                    rem, info = negocios_ml.emprestimo(d, meu, j['id'], achado[0], False, custo, fim_temp, hoje)
                else:
                    anos = 1 if (j.get('idade') or 0) >= 32 else 2
                    sal = max(int(n.get('salario') or 0), 30_000)
                    rem, info = negocios_ml.compra(d, meu, j['id'], custo, sal, dt.date(fim_temp.year + anos, 8, 31), hoje,
                                                   de_tid=j.get('time_id'))
                negocios_ml.aplicar(d, rem)
                if custo:
                    car.debitar(custo)
                feitos.append(('emprestimo' if emp else 'compra', n, j, custo, info))
            except negocios_ml.Recusado as ex:
                log('negócio não foi para o save:', j.get('nome'), ex)
                self._transf_manual(n, 'emprestimo' if emp else 'compra', str(ex))
        for e in saidas:
            try:
                if meu is None:
                    raise negocios_ml.Recusado('clube não achado no save')
                outro, nome_dest = self._destino_emprestimo(d, e, meu)
                if outro is None:
                    raise negocios_ml.Recusado('nenhum clube de destino achado na carreira')
                rem, info = negocios_ml.emprestimo(d, meu, e['id'], outro, True, 0, fim_temp, hoje)
                negocios_ml.aplicar(d, rem)
                e['destino'] = nome_dest
                feitos.append(('emprestimo_saida', e, e, 0, info))
            except negocios_ml.Recusado as ex:
                log('empréstimo não foi para o save:', e.get('nome'), ex)
                self._transf_manual(e, 'emprestimo_saida', str(ex))
        if not feitos:
            return
        rot = {'compra': 'compra', 'emprestimo': 'empréstimo (chega)', 'emprestimo_saida': 'empréstimo (sai)'}
        try:
            car.write(os.path.join(DATA, 'backups_save'), log,
                      'transferência: ' + ', '.join(f"{rot[t]} de {j['nome']}" for t, _x, j, _v, _i in feitos))
        except Exception as ex:
            d[:] = d_antes
            log('transferência não gravada:', ex)
            self.status['erro'] = f'Transferência não gravada: {ex}'
            return
        self.save_mtime = car.mtime
        for tipo, x, j, v, info in feitos:
            x['no_jogo'] = {'em': st.get('data'), 'quando': sim.d2s(info['chegada']), 'gravado': True,
                            'oferta': info.get('oferta')}
            if v:
                st.setdefault('debitos', []).append({'data': st.get('data'), 'valor': int(v), 'status': 'aplicado',
                                                     'aplicado_em': st.get('data'), 'origem': 'transferencia',
                                                     'motivo': ('taxa de empréstimo de ' if tipo == 'emprestimo' else 'compra de ') + j['nome']})
        quando = min(i['chegada'] for *_r, i in feitos)
        txt = ', '.join(f"{'sai' if t == 'emprestimo_saida' else 'chega'} {j['nome']}" for t, _x, j, _v, _i in feitos)
        self.status['aviso'] = (f"Negócio gravado no save ({txt}) para {quando.strftime('%d/%m/%Y')}. Carregue a carreira "
                                f"no PES e avance até essa data.")
        if self.engine:          # 4.38.2: também nas mensagens (o aviso do topo pode ser trocado por outro em segundos)
            self.engine.s.setdefault('mensagens', []).append(
                {'id': self.engine._id(), 'data': st.get('data'), 'empresa': '__diretoria__',
                 'de': 'Diretor de futebol · ' + self.clube(), 'assunto': 'Negócio registrado no jogo: ' + txt,
                 'texto': (f"Está tudo registrado no jogo ({txt}). A chegada é em {quando.strftime('%d/%m/%Y')}: carregue "
                           'a carreira no PES e avance até essa data.'),
                 'tipo': 'diretoria', 'oferta_id': None, 'lida': False})
        log('transferências gravadas:', txt)

    def _vivo_pags(self, lote, ok):
        """Parcelas de patrocínio que iam no lote: 'ok' = já estão no orçamento do jogo aberto."""
        alvo = {(a, b, v) for a, b, v in lote.get('pags') or []}
        if not alvo:
            return
        for c in (self.state or {}).get('contratos', []):
            for pg in c.get('pagamentos', []):
                if (c.get('id'), pg.get('data'), pg.get('valor')) in alvo and pg.get('vivo') == 'fila':
                    if ok:
                        pg['vivo'] = 'ok'
                    else:
                        pg.pop('vivo', None)

    def vivo_conferir(self):
        """Manda o próximo lote da fila e lê a resposta do módulo (chamado a cada volta do relógio do app)."""
        st = self.state or {}
        fila = st.get('vivo_fila') or []
        if not fila:
            return
        e = self.vivo_estado()
        lote = fila[0]
        if not e.get('aberto') or e.get('sessao') != lote['sessao'] or time.time() - lote['criado'] > 180:
            log('jogo aberto: fila descartada (jogo fechado ou reaberto); vale ao recarregar a carreira')
            for lt in fila:
                self._vivo_pags(lt, False)
            st['vivo_fila'] = []
            return
        pasta = CFG['pasta_jogo']
        if not lote.get('pid'):
            lote['pid'] = jogovivo.pedir_aplicar(
                pasta, lote['sessao'], lote['conf'], {(n, p): v for n, p, v in lote['setas']},
                {(n, p): v for n, p, v in lote['dias']}, lote['dinheiro'], lote['orc_antes'], lote.get('trocas'),
                lote.get('plano'), {(n, p): v for n, p, v in lote.get('energia') or []},
                {(n, p): (f, sal) for n, p, f, sal in lote.get('contratos') or []}, lote.get('bandeiras'))
            return
        r = jogovivo.resultado(pasta)
        if r.get('atendido') != lote['pid']:
            return
        linhas = r.get('linhas') or []
        if 'plano procurando' in linhas and not any(x.startswith('plano gravados') or x.startswith('formacao gravadas')
                                                    for x in linhas[linhas.index('plano procurando'):]) \
                or ((lote.get('plano') or {}).get('formacao') and not any(x.startswith('formacao gravadas') for x in linhas)
                    and 'plano procurando' in linhas):
            lote.setdefault('esperando_plano', time.time())
            if time.time() - lote['esperando_plano'] < 40:
                return                        # o módulo ainda está procurando o plano de jogo na memória
        fila.pop(0)
        ok = r.get('resultado') == 'ok'
        self._vivo_pags(lote, ok)
        reg = st.setdefault('vivo_hist', [])
        reg.append({'data': st.get('data'), 'hora': time.strftime('%d/%m %H:%M'), 'motivo': lote['motivo'], 'ok': ok,
                    'detalhe': r.get('motivo') or ', '.join(r.get('linhas') or []), 'conferidos': r.get('conferidos')})
        st['vivo_hist'] = reg[-40:]
        if ok:
            log('jogo aberto: aplicado na memória:', lote['motivo'], r.get('linhas'))
            self.evento_jogo('jogo', lote['motivo'])
            self.status['aviso'] = (f"{lote['motivo'][:1].upper()}{lote['motivo'][1:]}: já valeu no jogo aberto. "
                                    'Pode seguir jogando e salvar normalmente; não precisa recarregar a carreira.')
            pl = [x for x in r.get('linhas') or [] if x.startswith('plano gravados')]
            fo = [x for x in r.get('linhas') or [] if x.startswith('formacao gravadas')]
            if (lote.get('plano') or {}).get('formacao') and (not fo or fo[0].endswith('escalacao 0')):
                self.status['aviso'] += (' O plano de jogo não foi achado no jogo aberto: a escalação vale ao recarregar '
                                         'a carreira.')
            if (lote.get('plano') or {}).get('ancora') and (not pl or pl[0].startswith('plano gravados 0/')):
                self.status['aviso'] += (' O plano de jogo da tela do PES não foi achado na memória: a escalação vale '
                                         'ao recarregar a carreira.')
            if any('nao_achei' in x for x in r.get('linhas') or []):
                self.status['aviso'] += (' Uma parte não foi achada no jogo (a escalação mudou lá?): ela vale ao '
                                         'recarregar a carreira.')
            st['aviso_recarregar'] = False
        else:
            log('jogo aberto: recusado:', r.get('motivo'))
            self.status['aviso'] = (f"Não deu para aplicar no jogo aberto ({r.get('motivo')}). Já está no save. "
                                    + self._vale_quando())
        if fila:
            self.vivo_conferir()

    def formacoes_catalogo(self):
        """Todas as formações dos times do patch (lidas do EDIT), em cache até o EDIT mudar."""
        car = self.career
        if not car:
            return []
        edit = os.path.join(os.path.dirname(car.path), 'EDIT00000000')
        cache = os.path.join(DATA, 'formacoes.json')
        try:
            mt = os.path.getmtime(edit)
        except OSError:
            return []
        c = jload(cache, {})
        if c.get('mtime') == mt and c.get('lista'):
            return c['lista']
        from core import pescrypt
        lista = escalacao.catalogo(bytes(pescrypt.decrypt(open(edit, 'rb').read()).data))
        jsave(cache, {'mtime': mt, 'lista': lista})
        return lista

    def formacao_salvar(self, vagas, ordem):
        """Grava formação (posições e funções) e a ordem dos jogadores juntas."""
        car, esc = self.career, self.escalacao
        if not car or not esc:
            raise ValueError('Ainda não li a escalação do save.')
        self.gravacao_liberada('formacao')
        if os.path.getmtime(car.path) != car.mtime:
            raise ValueError('O jogo salvou de novo. Espere o app ler o save e tente outra vez.')
        ordem = [int(x) for x in ordem]
        if sorted(ordem) != sorted(esc['ordem']):
            raise ValueError('Escalação inválida.')
        escalacao.validar(ordem, esc['vagas'], self._indisponivel_fn(car.date))
        antes_o = list(esc['ordem'])
        f = esc['off'] - escalacao.OFF_FORM_ATIVA
        d_antes = bytes(car.sf.data)
        antes_f = escalacao.gravar_formacao(car, esc, vagas)
        try:
            escalacao.gravar(car, esc, ordem)
            car.write(os.path.join(DATA, 'backups_save'), log, 'formação e escalação montadas na tela')
        except Exception:
            car.sf.data[f:f + 3 * escalacao.N_TIT] = antes_f
            car.sf.data[esc['off']:esc['off'] + escalacao.TAM] = bytes(antes_o)
            esc['ordem'] = antes_o
            raise
        self.save_mtime = car.mtime
        esc['formacao'] = escalacao.formacao(bytes(car.sf.data), esc['off'])
        self.status['aviso'] = 'Formação gravada no save. ' + self._vale_quando()
        self.state['aviso_recarregar'] = True
        if self.vivo_escalacao(d_antes, 'formação e escalação'):
            self.status['aviso'] = 'Formação e escalação gravadas no save. Levando ao jogo aberto.'
        log('formação gravada pela tela')

    def escalacao_salvar(self, ordem):
        """Grava no save a escalação montada na tela."""
        car, esc = self.career, self.escalacao
        if not car or not esc:
            raise ValueError('Ainda não li a escalação do save.')
        if os.path.getmtime(car.path) != car.mtime:
            raise ValueError('O jogo salvou de novo. Espere o app ler o save e tente outra vez.')
        ordem = [int(x) for x in ordem]
        if sorted(ordem) != sorted(esc['ordem']):
            raise ValueError('Escalação inválida.')
        escalacao.validar(ordem, esc['vagas'], self._indisponivel_fn(car.date))
        antes = list(esc['ordem'])
        if ordem == antes:
            return False
        d_antes = bytes(car.sf.data)
        try:
            escalacao.gravar(car, esc, ordem)
            car.write(os.path.join(DATA, 'backups_save'), log, 'escalação montada na tela')
        except Exception:
            car.sf.data[esc['off']:esc['off'] + escalacao.TAM] = bytes(antes)
            esc['ordem'] = antes
            raise
        self.save_mtime = car.mtime
        self.status['aviso'] = 'Escalação gravada no save. ' + self._vale_quando()
        self.state['aviso_recarregar'] = True
        if self.vivo_escalacao(d_antes, 'escalação'):
            self.status['aviso'] = 'Escalação gravada no save. Levando ao jogo aberto.'
        log('escalação gravada pela tela')
        return True

    def _fichas(self, car, nomes):
        """Atributos, habilidades, idade, CGJ, salário e rescisão de cada jogador; e o time de juniores."""
        try:
            d = bytes(car.sf.data)
            cres = jogadores.crescimento(d)
            cont = savedata.contratos_clube(d, [j['id'] for j in self.elenco])
            for j in self.elenco:
                f = jogadores.ficha(savedata.FICHAS.get(j['id']))
                if f:
                    j['ficha'] = f
                c = cres.get(j['id']) or {}
                if c:
                    j['idade'], j['cgj'], j['curva'] = c['idade'], c['cgj'], c['curva'][-8:]
                k = cont.get(j['id']) or {}
                if k:
                    j['salario'], j['rescisao'] = k['salario'], k['rescisao']
                    if k.get('fim'):        # o save está sempre em dia; os "Dados do time" só quando salvos no jogo
                        j['contrato_ate'] = k['fim']
            jr = []
            todos = jogadores.juniores(d)
            cgj_atual = {x['id']: x['cgj'] for x in todos}
            for j in self.elenco:          # CGJ atual do jogo (a tabela do clube tem todos)
                if cgj_atual.get(j['id']):
                    j['cgj'] = cgj_atual[j['id']]
            no_elenco = {j['id'] for j in self.elenco}
            for x in todos:
                if x['id'] in no_elenco:          # o resto da tabela do clube é o time de juniores
                    continue
                n = nomes.get(x['id']) or {}
                c = cres.get(x['id']) or {}
                cgj = x['cgj'] or c.get('cgj')
                jr.append({'id': x['id'], 'nome': n.get('nome') or f"Jogador {x['id']}", 'pos': n.get('pos', ''),
                           'idade': c.get('idade'), 'cgj': cgj, 'curva': (c.get('curva') or [])[-8:],
                           'valor': jogadores.valor_estimado(cgj, c.get('idade')),
                           'ficha': jogadores.ficha(savedata.FICHAS.get(x['id']))})
            self.juniores = sorted(jr, key=lambda j: -(j['cgj'] or 0))
        except Exception:
            log(traceback.format_exc())
        self._afastados_jogo(car, nomes)

    def _afastados_jogo(self, car, nomes):
        """Lesionados e suspensos do próprio jogo (lista de afastados + mensagem do médico) e propostas de outros
        clubes que chegaram pela caixa de mensagens do jogo. Só leitura."""
        try:
            d = bytes(car.sf.data)
            hoje = sim.d2s(car.date) if car.date else (self.state or {}).get('data')
            af = {x['id']: x for x in savedata.lesoes_jogo(d, hoje, [j['id'] for j in self.elenco], self.tid())}
            for j in self.elenco:
                j.pop('afastado_jogo', None)
                if j['id'] in af:
                    j['afastado_jogo'] = af[j['id']]
                    if af[j['id']].get('diagnostico') is not None:
                        af[j['id']]['diag_nome'] = medico.NOMES_JOGO.get(af[j['id']]['diagnostico'])
            no_elenco = {j['id']: j['nome'] for j in self.elenco}
            limite = (sim.s2d(hoje) - dt.timedelta(days=21)) if hoje else None
            props = []
            for m in savedata.mensagens_jogo(d):
                if m['tipo'] != 'proposta' or m['clube'] is None or m['id'] not in no_elenco or not m['data']:
                    continue
                if limite and sim.s2d(m['data']) < limite:
                    continue
                props.append({'id': m['id'], 'nome': no_elenco[m['id']], 'data': m['data'], 'clube': m['clube'],
                              'clube_nome': self._nome_clube(m['clube']), 'opiniao': self._opiniao_proposta(m['id'])})
            self.propostas_jogo = props[::-1]
        except Exception:
            self.propostas_jogo = []
            log(traceback.format_exc())

    def pool_mercado(self):
        """Jogadores de todos os clubes da carreira (e os sem clube) para o auxiliar técnico, lidos do save.
        Guardado até o save mudar."""
        car = self.career
        if car is None:
            return []
        chave = (self.save_path, self.save_mtime)
        if getattr(self, '_pool_chave', None) == chave:
            return self._pool
        d = bytes(car.sf.data)
        edit = os.path.join(os.path.dirname(car.path), 'EDIT00000000')
        nomes = savedata.nomes_jogadores(edit) if os.path.exists(edit) else {}
        clubes = savedata.nomes_clubes(d)
        # idade: a ficha tem a idade da base de dados; a diferença para a idade real do elenco (save) dá os anos
        # que se passaram na carreira
        difs = []
        for j in self.elenco or []:
            f = jogadores.ficha(savedata.FICHAS.get(j['id']))
            if f and j.get('idade') and f.get('idade_base'):
                difs.append(j['idade'] - f['idade_base'])
        anos = sorted(difs)[len(difs) // 2] if difs else 0
        stats = {}
        try:
            for p_ in sumulas.partidas(d):
                for x in p_['escalacao_mandante'] + p_['escalacao_visitante']:
                    s_ = stats.setdefault(x['id'], {'jogos': 0, 'titular': 0, 'gols': 0, 'assist': 0, 'amarelos': 0,
                                                    'vermelhos': 0, 'minutos': 0, '_n': []})
                    s_['jogos'] += 1
                    s_['titular'] += x['titular']
                    s_['gols'] += x['gols']
                    s_['assist'] += x['assist']
                    s_['amarelos'] += x['amarelo']
                    s_['vermelhos'] += x['vermelho']
                    s_['minutos'] += x['min']
                    if x['nota'] is not None:
                        s_['_n'].append(x['nota'])
            for s_ in stats.values():
                n_ = s_.pop('_n')
                s_['nota_media'] = round(sum(n_) / len(n_), 2) if n_ else None
        except Exception:
            log(traceback.format_exc())
        cgj_meu = {j['id']: j.get('cgj') for j in (self.elenco or [])}
        # 4.51: o CGJ estimado pelos atributos sai mais alto que o CGJ de verdade; acerta pela diferença no nosso
        # elenco (onde os dois são conhecidos), para os outros clubes ficarem na mesma régua
        dif_cgj = []
        for j in self.elenco or []:
            f = jogadores.ficha(savedata.FICHAS.get(j['id']))
            n = nomes.get(j['id']) or {}
            if f and j.get('cgj'):
                e = mercado.cgj_estimado(f, n.get('pos') or j.get('pos'))
                if e:
                    dif_cgj.append(e - j['cgj'])
        ajuste_cgj = sorted(dif_cgj)[len(dif_cgj) // 2] if len(dif_cgj) >= 10 else 0
        if ajuste_cgj:
            log('mercado: CGJ estimado acertado em', -ajuste_cgj, 'pela comparação com', len(dif_cgj), 'do elenco')
        pool, com_clube = [], set()

        def _cgj_est(f, pos):
            e = mercado.cgj_estimado(f, pos)
            return max(40, e - ajuste_cgj) if e else e

        def jogador(pid, tid, clube):
            n = nomes.get(pid) or {}
            f = jogadores.ficha(savedata.FICHAS.get(pid))
            if not n or not f:
                return None
            pos = n.get('pos') or ''
            idade = (f.get('idade_base') + anos) if f.get('idade_base') else None
            return {'id': pid, 'nome': n.get('nome') or f'Jogador {pid}', 'pos': pos, 'idade': idade,
                    'cgj': cgj_meu.get(pid) or _cgj_est(f, pos), 'time_id': tid, 'clube': clube,
                    'estilo': f.get('estilo'), 'stats': stats.get(pid) or {}, 'aptidoes': f.get('posicoes') or {},
                    'pe': f.get('pe'), 'habilidades': f.get('habilidades') or []}
        for tid, nome in clubes.items():
            if (self.mapa.get(tid) or '').upper().startswith('SELECOES'):
                continue               # seleções repetem jogadores dos clubes
            try:
                ids = savedata.elenco(d, savedata.team_index(d, tid))
            except Exception:
                continue
            for pid in ids:
                if pid in com_clube:
                    continue           # emprestado aparece nos dois elencos: fica o primeiro
                com_clube.add(pid)
                j = jogador(pid, tid, nome)
                if j:
                    pool.append(j)
        for pid in nomes:              # sem clube: estão no banco de dados e em nenhum elenco da carreira
            if pid not in com_clube:
                j = jogador(pid, None, 'Sem clube')
                # quem está no banco do patch e em nenhum elenco da carreira: no jogo, livres de verdade são
                # veteranos ou jogadores de nível baixo (craque jovem sem clube não é crível)
                if j and 60 <= (j['cgj'] or 0) and ((j.get('idade') or 0) >= 31 or j['cgj'] <= 72):
                    pool.append(j)
        T = getattr(self, 'todos_jogo', None)
        if T:
            # números do próprio jogo: clube atual, valor de mercado, contrato, salário, lesão e listas
            reais = []
            for j in pool:
                x = T.get(j['id'])
                if not x:
                    if j.get('time_id') is not None:
                        reais.append(j)
                    continue
                if x['time_id'] is None and j.get('time_id') is not None:
                    j.update(time_id=None, clube='Sem clube')
                elif x['time_id'] is not None and j.get('time_id') is None:
                    continue                     # "sem clube" do banco, mas no jogo tem clube fora da carreira
                j.update(valor_jogo=x['valor'], salario_jogo=x['salario'], contrato_ate=x['fim'], dias_lesao=x['dias'],
                         na_lista=x['transferencia'], emprestavel=x['emprestimo'])
                reais.append(j)
            vistos = {j['id'] for j in reais}
            for pid, x in T.items():             # livres de verdade (o jogo tem ~1.600) que o banco não trazia
                if x['time_id'] is None and pid not in vistos:
                    j = jogador(pid, None, 'Sem clube')
                    if j and (j['cgj'] or 0) >= 60:
                        j.update(valor_jogo=x['valor'], salario_jogo=x['salario'], dias_lesao=x['dias'])
                        reais.append(j)
            pool = reais
        try:
            n_cal = mercado.calibrar_valores(pool, self.mapa)
            log('mercado: valores na régua real da América do Sul para', n_cal, 'jogadores')
        except Exception:
            log(traceback.format_exc())
        self._pool_chave, self._pool = chave, pool
        self._partidas_pool = None
        try:
            self._partidas_pool = sumulas.partidas(d)
        except Exception:
            pass
        log('mercado: jogadores lidos', len(pool))
        return pool

    def mercado_ctx(self, pool=None):
        """Contexto do diretor: orçamento livre, folha salarial livre e a força de cada clube (pelo jogo)."""
        car = self.career
        pool = pool if pool is not None else self.pool_mercado()
        din = (car.money() if car else {}) or {}
        orc = din.get('orc_transf')
        if orc is not None:
            orc = max(0, orc - mercado._comprometido(mercado._m(self.state)))
        teto, folha = din.get('teto_salario'), din.get('salario_anual')
        livre = (teto - folha) if (teto and folha is not None) else None
        hoje = sim.s2d(self.state['data']) if self.state and self.state.get('data') else None
        ctx = mercado.contexto(pool, self.tid(), self.elenco or [], orc, livre, self.mapa, hoje)
        try:
            ctx['rivais'] = set(self.rivais_ids())
        except Exception:
            ctx['rivais'] = set()
        return ctx

    def _capacidade_dir(self):
        """4.50: quanto a diretoria consegue tirar do caixa por temporada (para o plano de verba do diretor)."""
        try:
            from core import diretor as _dir
            return _dir.capacidade(self.state)
        except Exception:
            return None

    def mercado_ligado(self):
        """4.52: contratações, empréstimos, auxiliar e busca de jogadores pelo app (desligado: tudo no PES)."""
        return bool(CFG.get('mercado_app', False))

    def _mercado_desligar(self, hoje):
        """Uma vez: encerra as negociações e pedidos de empréstimo ainda em andamento no app (os já acertados
        continuam até chegar ao jogo) e avisa pelo diretor."""
        st = self.state
        if st.get('mercado_desligado'):
            return
        m = mercado._m(st)
        nomes = []
        for n in m['negociacoes']:
            if n['status'] == 'negociando':
                n['status'], n['motivo'] = 'cancelada', 'mercado do app desligado'
                nomes.append(n['jogador']['nome'])
        for pr in m['propostas']:
            if pr['status'] == 'consulta':
                pr['status'] = 'expirada'
        for e in gestao_elenco._g(st)['emprestimos']:
            if e['status'] == 'negociando':
                e['status'] = 'cancelado'
                nomes.append(e['nome'])
        st['mercado_desligado'] = sim.d2s(hoje) if hoje else True
        txt = ('Professor, a partir de agora as contratações, vendas e empréstimos ficam com você no menu do PES '
               '(Negociações). Comigo fica o dinheiro: remanejar entre transferências e salários e pedir verba extra '
               'ao presidente, em Comercial > Finanças.')
        if nomes:
            txt += '\nEncerrei o que ainda estava em conversa: ' + ', '.join(nomes) + '.'
        acert = [n['jogador']['nome'] for n in m['negociacoes'] if n['status'] in ('acertada', 'pronta')
                 and not (n.get('no_jogo') or {}).get('gravado')]
        if acert:
            txt += '\nO que já estava acertado continua e chega ao elenco normalmente: ' + ', '.join(acert) + '.'
        gestao_elenco._msg(self.engine, sim.d2s(hoje) if hoje else st.get('data'), 'Mercado: agora pelo PES', txt,
                           self.clube())

    def mercado_processar(self, car):
        if not self.mercado_ligado():
            try:
                self._mercado_desligar(car.date)
                gestao_elenco.processar_emprestimos(self.state, car.date, mercado.janela(self.state, car.date),
                                                    self.clube(), self.engine)
            except Exception:
                log(traceback.format_exc())
            return
        try:
            orc = (car.money() or {}).get('orc_transf')
            st_ = {x['id']: x for x in (self.estatisticas or {}).get('jogadores', [])}
            conv = clube_eventos.convocados_recentes(self.state, car.date)
            el = [{**j, 'stats': st_.get(j['id']) or {}, 'convocado': j['id'] in conv} for j in (self.elenco or [])]
            jovens = el + [{**j, 'junior': True} for j in (self.juniores or [])]
            din = car.money() or {}
            mercado.processar(self.state, self.engine, car.date, self.tid(), self.clube(), el, orc, jovens=jovens,
                              salario_livre=din.get('orc_salario'), dinheiro=din, capacidade=self._capacidade_dir())
        except Exception:
            log(traceback.format_exc())
        try:
            pool = self.pool_mercado()
            if pool:
                mercado.observar(self.state, pool, self.mercado_ctx(pool), self.elenco or [], car.date,
                                 getattr(self, '_partidas_pool', None) or [], self.tid(), self.engine, self.clube())
        except Exception:
            log(traceback.format_exc())

    def extras_processar(self, car, mu):
        """Comissão técnica, gestão do elenco, eventos do clube e prêmios (um bloco protegido por vez)."""
        st, hoje, clube, eng = self.state, car.date, self.clube(), self.engine
        el, est = self.elenco or [], self.estatisticas
        nomes_cl = self.names or {}
        d = bytes(car.sf.data)
        try:
            todas = sumulas.partidas(d)
        except Exception:
            log(traceback.format_exc())
            todas = []
        passos = [
            lambda: gestao_elenco.registrar_historico(st, est, el, hoje),
            lambda: comissao.relatorio_pos_jogo(st, est, el, clube, eng, nomes_cl),
            lambda: comissao.avaliar_prelecoes(st, st.get('partidas', []), self.tid(), clube, eng),
            lambda: comissao.avaliar_metas(st, est, hoje, clube, eng, mu),
            lambda: comissao.propor_metas(st, est, el, hoje, clube, eng),
            lambda: setattr(self, 'base_rec', comissao.recomendar_base(st, self.juniores, el, hoje, clube, eng)),
            lambda: gestao_elenco.base_conferir(st, el, hoje, clube, eng),
            lambda: gestao_elenco.checar_contratos(st, el, hoje, clube, eng),
            lambda: gestao_elenco.checar_insatisfacao(st, el, est, hoje, clube, mu, eng,
                                                      {x.get('jogador') for x in medico.view(st, hoje).get('ativos', [])}),
            lambda: gestao_elenco.cobrar_promessas(st, est, hoje, clube, eng),
            lambda: gestao_elenco.processar_emprestimos(st, hoje, mercado.janela(st, hoje), clube, eng,
                                                        {j['id']: j['stats'] for j in (getattr(self, '_pool', None) or [])}),
            lambda: clube_eventos.vencer_pedidos(st, hoje, clube, mu, eng),
            lambda: clube_eventos.checar_caixa(st, car.money(), el, hoje, clube, eng, vestiario.idolo(st)),
            lambda: clube_eventos.lembrete_planejamento(st, hoje, clube, eng),
            lambda: clube_eventos.relatorio_prioridades(st, self.pool_mercado(), self.tid(), el, hoje,
                                                        mercado.janela(st, hoje), clube, eng),
            lambda: clube_eventos.checar_sequencia(st, hoje, clube, mu),
            lambda: clube_eventos.checar_convocacao(st, est, el, hoje, clube, mu, eng),
            lambda: mecanicas.registrar_formados(st, self.juniores, (gestao_elenco._g(st).get('base') or {})),
            lambda: mecanicas.empresario(st, el, hoje, self._msg_app, clube,
                                         lambda n, d, ds, mot, dias: gestao.moral_ajuste(st, n, d, ds, mot, dias)),
            lambda: self._semana_classico(st, hoje),
            lambda: self._piloto(st, hoje, mu),
        ]
        for f in passos:
            try:
                f()
            except Exception:
                log(traceback.format_exc())
        try:
            prox = (st.get('proximos') or [None])[0]
            nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000'))
            self.analise_adv = comissao.analise_adversario(todas, prox, self.tid(), nj, nomes_cl)
        except Exception:
            log(traceback.format_exc())
            self.analise_adv = None
        try:
            self.tribunal_dossie(st, todas, nomes_cl, hoje, car)
        except Exception:
            log(traceback.format_exc())
        try:
            self.briefing_gravar()
        except Exception:
            log(traceback.format_exc())
        try:
            nj = savedata.nomes_jogadores(os.path.join(os.path.dirname(car.path), 'EDIT00000000'))
            idades = {j['id']: j.get('idade') for j in (getattr(self, '_pool', None) or []) if j.get('idade')}
            idades.update({j['id']: j.get('idade') for j in el if j.get('idade')})
            self.premios = premios.calcular(todas, self.tid(), nj, nomes_cl, idades)
            for c in premios.noticiar(st, self.premios, clube, lambda n: mu.m['noticias'].append(n)):
                gestao.moral_ajuste(st, c['nome'], 1, c['data'], 'craque da rodada', 10)
        except Exception:
            log(traceback.format_exc())
            self.premios = None

    def extras_view(self):
        st = self.state
        if st is None:
            return {}
        hoje = sim.s2d(st['data']) if st.get('data') else None
        out = {}
        try:
            c = comissao._c(st)
            prox = (st.get('proximos') or [None])[0]
            chave = f"{prox['data']}|{prox['m']}|{prox['v']}" if prox else None
            out['comissao'] = {'relatorios': c['relatorios'][-6:][::-1], 'analise': getattr(self, 'analise_adv', None),
                               'proximo': prox, 'tons': comissao.TONS,
                               'prelecao': next((p for p in c['prelecoes'] if p['chave'] == chave), None),
                               'prelecoes': [p for p in c['prelecoes'] if p.get('avaliada') and p.get('texto')][-5:][::-1],
                               'metas': [m for m in c['metas'] if m['status'] == 'ativa'],
                               'metas_passadas': [m for m in c['metas'] if m['status'] != 'ativa'][-6:][::-1],
                               'base': getattr(self, 'base_rec', []) or []}
            ge_ = gestao_elenco._g(st)
            out['comissao']['base_emprestaveis'] = gestao_elenco.base_emprestaveis(
                self.juniores, {b['id'] for b in out['comissao']['base']}, ge_)
            out['comissao']['base_decisoes'] = ge_.get('base') or {}
        except Exception:
            log(traceback.format_exc())
        try:
            out['gestao_elenco'] = gestao_elenco.view(st, self.elenco or [], self.estatisticas, hoje)
        except Exception:
            log(traceback.format_exc())
        try:
            out['clube_eventos'] = clube_eventos.view(st)
        except Exception:
            log(traceback.format_exc())
        out['premios'] = getattr(self, 'premios', None)
        try:
            out['capitao_sugestao'] = self.capitao_sugestao()
        except Exception:
            log(traceback.format_exc())
        try:
            out['piloto'] = piloto.view(st)
        except Exception:
            log(traceback.format_exc())
        try:
            out['mecanicas'] = mecanicas.view(st)
        except Exception:
            log(traceback.format_exc())
        try:
            out['mundo_vivo'] = self.mundo_vivo_view(st, hoje)
        except Exception:
            log(traceback.format_exc())
        return out

    def mundo_vivo_view(self, st, hoje):
        T = getattr(self, 'todos_jogo', None)
        chave = (id(T), st.get('data'), getattr(self, '_pool_chave', None), id(self.elenco))
        if getattr(self, '_mvv_chave', None) == chave:
            return self._mvv
        info = self._info_jogadores()
        v = mundo_vivo.view(st)
        a = getattr(self, 'analise_adv', None) or {}
        prox = (st.get('proximos') or [None])[0]
        adv = a.get('adv') if a else (prox['v'] if prox and prox['m'] == self.tid() else prox['m'] if prox else None)
        v['tem_jogo'] = bool(T)
        v['lido_em'] = st.get('todos_jogo_lido')
        if T:
            v['desfalques'] = mundo_vivo.desfalques(T, adv, info)
            v['adv_nome'] = self._nome_clube(adv) if adv is not None else None
            if hoje:
                cv = mundo_vivo.contratos_vencendo(T, info, hoje, self.tid(), mundo_vivo.fim_da_temporada(hoje), n=80)
                ctx = self.mercado_ctx()
                ok = []
                for c in cv:
                    j = info(c['id'])
                    if not j or not mercado.viabilidade(j, ctx)[0]:
                        continue                     # fora do alcance do clube: nem aparece
                    c['clube'] = c.get('clube') or self._nome_clube(c['time_id'])
                    c['custo'] = mercado.custo_estimado(j, ctx)[0]
                    ok.append(c)
                v['contratos_vencendo'] = ok[:15]
        din = (self.career.money() if self.career else {}) or {}
        v['patrimonio'] = mundo_vivo.patrimonio_folha(self.elenco or [], T, lambda j: mercado.valor_momento(info(j['id']) or j)[0],
                                                      din.get('teto_salario'), din.get('salario_anual'))
        self._mvv_chave, self._mvv = chave, v
        return v

    def mercado_view(self):
        st = self.state
        if st is None:
            return None
        try:
            din = st.get('dinheiro') or {}
            v = mercado.view(st, sim.s2d(st['data']) if st.get('data') else None, din.get('orc_transf'),
                             din.get('orc_salario'), din, self._capacidade_dir(), self.elenco)
            v['efetivar'] = 'nao' if not CFG.get('efetivar_transferencias', True) else 'sim' if 'transferencia' in CFG.get('gravacoes_confirmadas', []) else \
                'teste' if self.no_slot_teste() else 'nao'
            v['no_teste'] = bool(self.no_slot_teste())
            if getattr(self, '_pool', None) is not None:
                if getattr(self, '_filtros_chave', None) != self._pool_chave:
                    self._filtros = mercado.filtros_busca(self._pool, self.mapa)
                    self._filtros_chave = self._pool_chave
                v['filtros'] = self._filtros
            else:
                v['filtros'] = None
            v['estilos'] = [e for e in jogadores.ESTILOS if e]
            v['habilidades'] = list(jogadores.HABILIDADES)
            return v
        except Exception:
            log(traceback.format_exc())
            return None

    def elenco_view(self):
        st = self.state or {}
        el = [dict(j) for j in (self.elenco or [])]
        try:
            gestao.moral_efetiva(st, el, sim.s2d(st['data']) if st.get('data') else None)
        except Exception:
            log(traceback.format_exc())
        return el

    def _logos_vigentes(self):
        from PIL import Image
        st = self.state or {}
        ativos = sorted([c for c in st.get('contratos', []) if c['status'] in ('ativo', 'assinado')],
                        key=lambda c: -c.get('valor', 0))
        logos, patro = [], None
        for c in ativos:
            lp = self.logos.path(c['empresa'])
            if os.path.exists(lp) and c['empresa'] not in [n for n, _ in logos]:
                im = Image.open(lp)
                logos.append((c['empresa'], im))
                if c['slot'] == 'peito':
                    patro = im
        if patro is None and logos:
            patro = logos[0][1]
        return logos, patro

    def atualizar_ingame(self, forcar=False):
        """Faixas, gramado e bandeirinhas do estádio do clube atual (refeito só quando algo muda)."""
        if not CFG.get('visuais_jogo', True) or self.state is None or not self.tid():
            return
        try:
            from PIL import Image
            with LOCK:      # lê o estado com a trava: a leitura do save pode estar mexendo nele
                return self._atualizar_ingame(forcar, Image)
        except Exception:
            log(traceback.format_exc())

    def _atualizar_ingame(self, forcar, Image):
        if True:
            st = self.state
            if st is None:
                return
            cond = (st.get('gramado') or {}).get('cond', 75)
            gram = ingame.nivel_gramado(cond)
            hoje = sim.s2d(st['data']) if st.get('data') else None
            ids = set(self.rivais_ids())
            plano = ingame.plano_faixas(st, self.clube(), hoje, CFG.get('tecnico_nome') or 'Técnico',
                                        vestiario.idolo(st), [self.names.get(i) for i in ids])
            logos, patro = self._logos_vigentes()
            mestre = next((c['empresa'] for c in st.get('contratos', []) if c['status'] in ('ativo', 'assinado')
                           and c['slot'] == 'peito'), None)
            cores = self.cores_time() or []
            assin = [self.tid(), cores, mestre, plano['modo'], plano['motivo'].split(' (')[0], plano['fracao'],
                     sorted(plano['vars'].items()), list(gram), 2]
            if not forcar and st.get('ingame_assin') == assin:
                return
            ingame.instalar_modulo(CFG.get('pasta_jogo', ''), os.path.join(DATA, 'backups_save'), log)
            eb = self.escudo_png()
            esc = Image.open(io.BytesIO(eb)) if eb else None
            res = ingame.gerar(CFG.get('pasta_jogo', ''), self.tid(), self.clube(), cores, esc, patro, plano, gram, log)
            res['gramado_cond'] = cond
            res['em'] = st.get('data')
            st['ingame'] = res
            st['ingame_assin'] = assin
            log('visual do estádio atualizado:', res)
            self.persist()

    def cena_jpg(self, humor):
        """Foto da coletiva com o agasalho nas cores do clube e o painel dos patrocinadores vigentes."""
        if not cena.disponiveis(DATA):
            return None
        try:
            from PIL import Image
            st = self.state or {}
            cores = self.cores_time() or ['#1f6b3a', '#ffffff']
            def sat(h):
                c = [int(h.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]
                return max(c) - min(c)
            cor1 = max(cores, key=sat) if max(sat(c) for c in cores) >= 40 else cores[0]
            cor2 = next((c for c in cores if c != cor1), '#ffffff')
            eb = self.escudo_png()
            esc = Image.open(io.BytesIO(eb)) if eb else None
            ativos = sorted([c for c in st.get('contratos', []) if c['status'] in ('ativo', 'assinado')],
                            key=lambda c: -c.get('valor', 0))
            logos, patro = [], None
            for c in ativos:
                lp = self.logos.path(c['empresa'])
                if os.path.exists(lp) and c['empresa'] not in [n for n, _ in logos]:
                    im = Image.open(lp)
                    logos.append((c['empresa'], im))
                    if c['slot'] == 'peito':
                        patro = im
            if patro is None and logos:
                patro = logos[0][1]
            return cena.compor(DATA, humor, cor1, cor2, esc, patro, logos, self.clube())
        except Exception:
            log(traceback.format_exc())
            return None

    def escudo_png(self):
        """Escudo do clube recortado do uniforme (caixa achada na detecção), com o tecido transparente."""
        t = self.time
        if not t:
            return None
        p = os.path.join(DATA, f"escudo3_{t.get('id', self.tid())}.png")
        if not os.path.exists(p) and not t.get('variantes'):
            return None                     # uniformes do clube ainda não preparados
        if not os.path.exists(p):
            try:
                from PIL import Image
                v = t['variantes'][0]
                if not os.path.exists(kits.base_path(APP_DIR, v[0], v[1])):
                    return None             # base do uniforme ainda não copiada (preparo em andamento)
                img = kits.base_image(APP_DIR, v[0], v[1]).convert('RGB').convert('RGBA')
                x0, y0, x1, y1 = [int(c) for c in (kits.ESCUDO.get(v[0]) or [1098, 1105, 1222, 1232])]
                x0, y0, x1, y1 = x0 - 12, y0 - 12, x1 + 12, y1 + 12
                cr = img.crop((x0, y0, x1, y1))
                m = estudio._mascara_logo(cr)
                out = Image.new('RGBA', cr.size, (0, 0, 0, 0))
                out.paste(cr, (0, 0), m)
                bb = out.getbbox()
                (out.crop(bb) if bb else out).save(p)
            except Exception:
                log(traceback.format_exc())
                return None
        return open(p, 'rb').read()

    def _taxa_transf(self):
        """'Taxa de transferência' da tela Saldo da conta do jogo: vendas menos compras da temporada (começa no meio
        do ano), pelos valores lidos do save. Conferido em 24/01/2027: −€ 29.180.000, igual ao jogo."""
        st = self.state or {}
        if not st.get('data'):
            return None
        d = sim.s2d(st['data'])
        ini = f'{d.year if d.month >= 6 else d.year - 1}-06-01'
        trs = [t for t in (st.get('gestao') or {}).get('transferencias', []) if t.get('fonte') == 'save' and t['data'] >= ini]
        return sum((t['valor'] if t['tipo'] == 'saida' else -t['valor']) for t in trs)

    def _nome_clube(self, tid):
        if tid is None:
            return ''
        nm = (getattr(self, 'nomes_clubes_save', None) or {}).get(tid) or (self.names or {}).get(tid) or ''
        return nm if any(c.islower() for c in nm) else nm.title()

    def gestao_view(self):
        st = self.state or {}
        g = st.get('gestao') or {}
        hoje = sim.s2d(st['data']) if st.get('data') else None
        evs = []
        for e in g.get('eventos', [])[-20:][::-1]:
            evs.append({**e, 'ativo': bool(hoje and sim.s2d(e['data']) <= hoje < sim.s2d(e['volta']))})
        return {'coletivas': g.get('coletivas', [])[-8:][::-1], 'eventos': evs,
                'transferencias': [{**t, 'clube_nome': self._nome_clube(t.get('clube'))}
                                   for t in g.get('transferencias', [])[-60:][::-1]],
                'negocios': [{**n, 'compra': n.get('para') == self.tid(),
                              'clube_nome': self._nome_clube(n['de'] if n.get('para') == self.tid() else n['para'])}
                             for n in (g.get('negocios') or {}).values()
                             if n.get('etapa') in ('negociando', 'acertado') and n.get('visto') == st.get('data')],
                'propostas_jogo': getattr(self, 'propostas_jogo', None) or [],
                'prancheta': g.get('prancheta', {}),
                'revisoes': g.get('revisoes', [])[-5:][::-1],
                'rostos': tecnico.listar(os.path.join(DATA, 'tecnico')), 'cena': cena.disponiveis(DATA),
                'tecnico_nome': CFG.get('tecnico_nome') or 'Técnico'}

    # ----- dinheiro no jogo -----
    def verificar_creditos(self, car):
        money = car.money()
        if not money:
            return
        oi = self.state.get('orc_inicial')
        if oi and oi.get('status') == 'aplicado':
            if money['orc_transf'] == oi.get('antes') and oi.get('antes') != oi['valor']:
                oi['status'] = 'pendente'    # o jogo gravou por cima antes de recarregar
            elif sim.d2s(car.date) != oi.get('em'):
                oi['status'] = 'confirmado'
        z = self.state.get('zerar_pat')
        if z and z.get('status') == 'aplicado':
            creditou = any(pg['status'] in ('creditado', 'confirmado') for c in self.state.get('contratos', [])
                           for pg in c['pagamentos'])
            if money['rec_patrocinio'] <= 0 or creditou:
                z['status'] = 'confirmado'
            elif money['rec_patrocinio'] >= z.get('valor', 0) > 0:
                z['status'] = 'pendente'     # o jogo gravou por cima antes de recarregar
        for c in self.state.get('contratos', []):
            for pg in c['pagamentos']:
                if pg['status'] != 'creditado':
                    continue
                if pg.get('vivo') == 'fila':
                    continue                      # ainda indo para o jogo aberto: espera a resposta do módulo
                if pg.get('vivo') == 'ok':
                    pg['status'] = 'confirmado'   # entrou no orçamento do jogo aberto; o save do jogo já traz
                    continue
                if money['rec_patrocinio'] >= pg['esperado'] - 100:
                    pg['status'] = 'confirmado'
                    log('crédito confirmado no jogo:', c['empresa'], pg['valor'])
                elif money['rec_transmissao'] >= pg.get('ref_transmissao', 0):
                    # o jogo gravou por cima sem recarregar: aplica de novo
                    pg['status'] = 'pendente'
                    self.state.setdefault('avisos', []).append(
                        'O jogo salvou antes de você recarregar a carreira. Vou creditar o patrocínio de novo.')
                else:
                    pg['status'] = 'confirmado'  # virou a temporada

    def _cotacao_do_jogo(self, st, car):
        """3.9.0 passou a usar a cotação do jogo (R$ 4,30 por euro em vez de 6,20). Os contratos que já existiam
        foram fechados na cotação antiga: sobe o valor deles na mesma proporção e paga a diferença das
        parcelas já recebidas (o dinheiro entra no save no próximo crédito)."""
        if st.get('cotacao_jogo'):
            return
        st['cotacao_jogo'] = 4.3
        f = 6.2 / 4.3
        hoje = sim.d2s(car.date) if car.date else st.get('data')
        n, extra = 0, 0
        for c in st.get('contratos', []):
            if c.get('status') not in ('ativo', 'assinado'):
                continue
            antigo = c['valor']
            c['valor'] = int(round(antigo * f, -4))
            n += 1
            novos = []
            for pg in c.get('pagamentos', []):
                if pg.get('status') == 'agendado':
                    pg['valor'] = int(round(pg['valor'] * f, -4))
                elif pg.get('status') in ('confirmado', 'creditado') and pg.get('tipo') != 'multa':
                    dif = int(round(pg['valor'] * f, -4)) - pg['valor']
                    if dif > 0 and hoje:
                        novos.append({'data': hoje, 'valor': dif, 'status': 'pendente', 'tipo': 'ajuste'})
                        extra += dif
            c['pagamentos'].extend(novos)
        if n:
            log(f'contratos atualizados para a cotação do jogo: {n} contrato(s), diferença a creditar {extra}')
            st.setdefault('avisos', []).append(
                f'{n} contrato(s) de patrocínio atualizados para os valores reais na cotação do jogo. '
                f'A diferença das parcelas já pagas entra no save no próximo crédito.')

    FIN_CHAVES = ('orc_transf', 'orc_salario', 'rec_transmissao', 'rec_patrocinio', 'rec_socios', 'rec_bilheteria',
                  'salario_anual')

    def _mov_app(self, texto, campos):
        """Guarda o que o próprio app mexeu no dinheiro do save, para separar do que o jogo fez entre dois saves."""
        if self.state is None:
            return
        self.state.setdefault('fin_app_pend', []).append(
            {'data': self.state.get('data'), 'texto': texto, 'campos': {k: int(v) for k, v in campos.items() if v}})

    def _fin_delta(self, st, car):
        """Compara o dinheiro deste save com o do save anterior: o que entrou e saiu, separando o que foi o app."""
        novo = st.get('dinheiro') or {}
        base = st.get('fin_base')
        data = sim.d2s(car.date) if car.date else None
        if base and base.get('mtime') == car.mtime:
            return
        if base:
            mud = {k: novo[k] - base[k] for k in self.FIN_CHAVES
                   if novo.get(k) is not None and base.get(k) is not None and novo[k] != base[k]}
            app = st.pop('fin_app_pend', [])
            app_tot = {}
            for m in app:
                for k, v in m['campos'].items():
                    app_tot[k] = app_tot.get(k, 0) + v
            jogo = {k: mud.get(k, 0) - app_tot.get(k, 0) for k in set(mud) | set(app_tot)}
            jogo = {k: v for k, v in jogo.items() if v}
            if mud or app:
                st.setdefault('fin_saves', []).append({'de': base.get('data'), 'ate': data, 'lido': time.strftime('%d/%m %H:%M'),
                                                      'mud': mud, 'app': app, 'jogo': jogo})
                st['fin_saves'] = st['fin_saves'][-40:]
        st['fin_base'] = {'data': data, 'mtime': car.mtime, **{k: novo.get(k) for k in self.FIN_CHAVES}}

    def aplicar_creditos(self):
        if so_leitura.ATIVO:          # 5.0: nada vai para o save (pendências ficam guardadas na ficha do app)
            return
        pend = self.engine.pagamentos_pendentes()
        multas = [m for m in self.state.get('multas', []) if m['status'] == 'pendente']
        z = self.state.get('zerar_pat')
        zerar = bool(z and z.get('status') == 'pendente')
        oi = self.state.get('orc_inicial')
        definir = bool(oi and oi.get('status') == 'pendente')
        debs = [x for x in self.state.get('debitos', []) if x['status'] == 'pendente']
        ener_pend = {int(k): v for k, v in (self.state.get('energia_pend') or {}).items()}
        ener_set = {int(k): v for k, v in (self.state.get('energia_set') or {}).items()}
        ener = {**ener_pend, **ener_set}
        if (not pend and not multas and not zerar and not definir and not debs and not ener) or self.career is None or self.career.fin_off is None:
            return
        car = self.career
        d_antes = bytes(car.sf.data)
        total = 0; total_multa = 0
        orc_antes = car.money().get('orc_transf', 0)
        if definir and orc_antes == oi['valor']:
            oi.update(status='confirmado', antes=orc_antes, em=self.state['data'])
            definir = False
            if not pend and not multas and not zerar and not debs and not ener:
                return
        if definir:
            antes2 = car.money().get('orc_transf_2', 0)
            car.definir_orcamento(oi['valor'])
        zerado = car.zerar_patrocinio() if zerar else 0
        if zerar and not zerado and not pend and not multas and not debs and not ener:
            z.update(status='confirmado', valor=0)       # já estava zerado: nada a gravar
            return
        for c, pg in pend:
            car.credit_sponsor(pg['valor'])
            total += pg['valor']
        for m in multas:
            car.credit_sponsor(-m['valor'])
            total_multa += m['valor']
        total_deb = 0
        movidos = []
        for x in debs:
            car.debitar(x['valor'])
            total_deb += x['valor']
            if x.get('para_salario'):
                try:                     # 4.50: parte da verba extra entra na folha de salários
                    car.redistribuir(x['para_salario'])
                    movidos.append(x)
                except (ValueError, RuntimeError) as e:
                    log('verba para salários não remanejada:', e)
        ener_antes = car.definir_energia(ener_pend) if ener_pend else {}
        for k_, v_ in (car.definir_energia(ener_set, so_sobe=False) if ener_set else {}).items():
            ener_antes.setdefault(k_, v_)
        try:
            bk = car.write(os.path.join(DATA, 'backups_save'), log, 'dinheiro (patrocínio, multas, gastos)')
        except Exception as e:
            self.status['erro'] = str(e)
            log('não gravou o crédito:', e)
            if 'Bad file descriptor' in str(e) or 'No such file' in str(e):
                self.status['erro'] = ('O Windows bloqueou a gravação do save. Libere o Python em Segurança do Windows > '
                                       'Proteção contra ransomware > Permitir um aplicativo pelo Acesso controlado a pastas.')
            self._prox_tentativa = time.time() + 20
            # desfaz na memória o que foi somado (a próxima tentativa soma de novo)
            for c, pg in pend:
                car.credit_sponsor(-pg['valor'])
            for m in multas:
                car.credit_sponsor(m['valor'])
            for x in movidos:
                car.redistribuir(-x['para_salario'])
            for x in debs:
                car.debitar(-x['valor'])
            if ener_antes:
                car.definir_energia_bruta(ener_antes)
            if zerado:
                car.desfazer_zerar(zerado, orc_antes)
            if definir:
                import struct as _st
                _st.pack_into('<i', car.sf.data, car.fin_off + savedata.FIN['orc_transf'], orc_antes // savedata.UNIT)
                _st.pack_into('<i', car.sf.data, car.fin_off + savedata.FIN['orc_transf_2'], antes2 // savedata.UNIT)
            return
        self.save_mtime = car.mtime
        self.status['erro'] = None
        for c, pg in pend:
            self._mov_app(f"patrocínio {c.get('empresa', '')}", {'orc_transf': pg['valor'], 'rec_patrocinio': pg['valor']})
        for m in multas:
            self._mov_app(f"multa de rescisão ({m.get('empresa', '')})", {'orc_transf': -m['valor'], 'rec_patrocinio': -m['valor']})
        for x in debs:
            ps = x.get('para_salario') if x in movidos else 0
            self._mov_app(x.get('motivo') or 'gasto do app', {'orc_transf': -x['valor'] - (ps or 0), 'orc_salario': ps or 0})
        if zerado:
            self._mov_app('patrocínio original do jogo zerado', {'rec_patrocinio': -zerado})
        money = car.money()
        hoje = self.state['data']
        for c, pg in pend:
            if not total:
                break
            pg['status'] = 'creditado'
            pg['esperado'] = money['rec_patrocinio']
            pg['ref_transmissao'] = money['rec_transmissao']
            pg['creditado_em'] = hoje
            self.engine.msg('pagamento', c['empresa'], hoje, posicao=sim.pos_txt(c['slot']),
                            valor=sim.fmt_eur(pg['valor']))
        for m in multas:
            m['status'] = 'aplicada'; m['aplicada_em'] = hoje
        for x in debs:
            x['status'] = 'aplicado'; x['aplicado_em'] = hoje
        if ener:
            self.state['energia_pend'] = {}
            self.state['energia_set'] = {}
            fixa = self.state.setdefault('energia_fixa', {})
            for pid in ener_set:
                fixa[str(pid)] = self.state.get('data')
            for pid, v in ener.items():
                if hasattr(self, 'energia') and pid in self.energia:
                    self.energia[pid] = v if pid in ener_set else max(self.energia[pid], v)
            for j in self.elenco or []:
                if j['id'] in (getattr(self, 'energia', {}) or {}):
                    j['energia'] = self.energia_pct(j['id'])
            log('energia gravada no save:', len(ener_antes), 'jogadores')
        if zerar:
            z.update(status='aplicado' if zerado else 'confirmado', valor=zerado, em=hoje)
        self.state['dinheiro'] = money
        partes = []
        if definir:
            oi.update(status='aplicado', antes=orc_antes, em=hoje)
            partes.append(f'o dinheiro de transferências do clube foi definido em {sim.fmt_eur(oi["valor"])} '
                          f'(antes: {sim.fmt_eur(orc_antes)}) para o início da carreira')
        if zerado:
            partes.append(f'a receita de patrocínio que veio com a carreira ({sim.fmt_eur(zerado)}) foi zerada '
                          'para os novos patrocinadores começarem do zero (o orçamento de transferências não foi alterado)')
        if total:
            partes.append(f'{sim.fmt_eur(total)} de patrocínio foram colocados no save')
        if total_multa:
            partes.append(f'{sim.fmt_eur(total_multa)} de multa de rescisão foram descontados')
        saiu = sum(x['valor'] for x in debs if x['valor'] > 0)
        entrou = -sum(x['valor'] for x in debs if x['valor'] < 0)
        if saiu:
            origens = {x.get('origem') for x in debs if x['valor'] > 0}
            de_onde = ('por decisão da diretoria' if 'diretor' in origens else 'pela contratação' if 'transferencia' in origens
                       else 'pela rescisão' if 'rescisao' in origens else 'para as obras de estrutura')
            partes.append(f'{sim.fmt_eur(saiu)} saíram do orçamento de transferências {de_onde}')
        if entrou:
            na_folha = sum(x['para_salario'] for x in movidos if x['valor'] < 0)
            if na_folha:
                partes.append(f'{sim.fmt_eur(entrou)} de verba extra da diretoria entraram no clube: '
                              f'{sim.fmt_eur(entrou - na_folha)} nas transferências e {sim.fmt_eur(na_folha)} na folha de salários')
            else:
                partes.append(f'{sim.fmt_eur(entrou)} de verba extra da diretoria entraram no orçamento de transferências')
        if not partes:
            return
        partes[0] = partes[0][0].upper() + partes[0][1:]
        self.status['aviso'] = ' e '.join(partes) + '. ' + self._vale_quando()
        self.state['aviso_recarregar'] = True
        log('dinheiro gravado no save:', '; '.join(partes), '| backup', bk)
        delta = money.get('orc_transf', 0) - orc_antes
        if delta and self.vivo_lote(d_antes, dinheiro=delta, motivo='dinheiro do clube'):
            self.status['aviso'] = ' e '.join(partes) + '. Levando também ao jogo aberto.'
            # 4.33: o jogo aberto recebe só o orçamento; quando ele salvar, a receita de patrocínio do save fica a antiga.
            # Sem esta marca o app achava que o crédito se perdeu e creditava de novo a cada save (dinheiro infinito).
            for c, pg in pend:
                pg['vivo'] = 'fila'
            self.state['vivo_fila'][-1]['pags'] = [[c.get('id'), pg.get('data'), pg.get('valor')] for c, pg in pend]


    # ----- uniformes -----
    def contratos_visiveis(self):
        return [c for c in self.state.get('contratos', []) if c['status'] == 'ativo']

    @staticmethod
    def assinatura(cs):
        return json.dumps(sorted([[c['id'], c['slot'], c['empresa'], c.get('escala'), c.get('inclinacao'),
                                   c.get('dx', 0), c.get('dy', 0), json.dumps(c.get('ajustes') or {}, sort_keys=True),
                                   sorted((c.get('cores') or {}).items())] for c in cs]), ensure_ascii=False)

    def sync_estudio(self):
        kits.ESTUDIO.clear()
        kits.ESTUDIO.update((self.state or {}).get('estudio') or {})

    def kits_pendentes(self):
        if self.state is None or not self.time or not self.time.get('preparado'):
            return []
        atual = self.contratos_visiveis()
        aplicado = self.state.get('kits_aplicados')
        if aplicado is None:
            return [f"primeira aplicação: deixar os {len(kits.VARIANTS)} uniformes do {self.clube()} sem os patrocínios "
                    "originais (confira a limpeza na aba Uniformes antes de aplicar)"]
        if aplicado == 'teste':
            return ['voltar ao normal depois do teste (contratos que ainda não começaram saem do uniforme)']
        mud_est = json.dumps(self.state.get('estudio') or {}, sort_keys=True) != \
            json.dumps(self.state.get('estudio_aplicado') or {}, sort_keys=True)
        desenho = [] if self.state.get('kits_desenho', 1) == kits.VERSAO_DESENHO else \
            [kits.NOTA_DESENHO.get(kits.VERSAO_DESENHO, 'logos redesenhados')]
        ja = set(self.state.get('kits_variantes') or [v[0] for v in kits.VARIANTS if not v[0].startswith('g')])
        novos = [v for v in kits.VARIANTS if v[0] not in ja]
        if novos:
            gol = [v for v in novos if kits.e_goleiro(v[2])]
            desenho = desenho + ([f"uniformes de goleiro ({len(gol)}) recebem os patrocínios"] if gol else []) + \
                ([f"{len(novos) - len(gol)} uniforme(s) novo(s) recebem os patrocínios"] if len(novos) > len(gol) else [])
        if self.assinatura(atual) == aplicado:
            return (['cores, estrelas ou número do Estúdio de uniformes'] if mud_est else []) + desenho
        antes = {c[0]: c for c in json.loads(aplicado)}
        mud = []
        for c in atual:
            if c['id'] not in antes:
                mud.append(f"entra {c['empresa']} ({kits.SLOTS.get(c['slot'], {}).get('nome', c['slot'])})")
            elif antes[c['id']] != json.loads(self.assinatura([c]))[0]:
                mud.append(f"ajuste no logo da {c['empresa']}")
        ids = {c['id'] for c in atual}
        for cid, c in antes.items():
            if cid not in ids:
                mud.append(f"sai {c[2]} ({kits.SLOTS.get(c[1], {}).get('nome', c[1])})")
        return (mud or ['atualização dos uniformes']) + desenho

    def aplicar_kits(self):
        if so_leitura.ATIVO:
            raise ValueError(so_leitura.MOTIVO)
        if self.kit_thread and self.kit_thread.is_alive():
            raise ValueError('Os uniformes já estão sendo gravados. Aguarde terminar.')
        if not self.time or not self.time.get('preparado'):
            raise ValueError('Os uniformes do clube ainda estão sendo preparados. Aguarde terminar.')
        cs = json.loads(json.dumps(self.contratos_visiveis()))
        sig = self.assinatura(cs)
        self.sync_estudio()
        est = json.loads(json.dumps(self.state.get('estudio') or {}))

        def prog(i, n, v):
            self.status['kits_prog'] = [i, n]
            self.status['kits_msg'] = f'Gravando uniforme {min(i + 1, n)} de {n}...' if i < n else 'Concluído'

        def run():
            self.status['kits'] = 'trabalhando'
            try:
                kits.install(APP_DIR, self.time['pasta'], cs, self.logos.load, log, prog)
                with LOCK:
                    self.state['kits_aplicados'] = sig
                    self.state['kits_desenho'] = kits.VERSAO_DESENHO
                    self.state['kits_variantes'] = sorted(v[0] for v in kits.VARIANTS)
                    self.state['kits_arquivos'] = self._kits_assinatura_disco()
                    self.state['estudio_aplicado'] = est
                    self.persist()
                self.status['kits'] = 'ok'
                self.status['kits_msg'] = time.strftime('Uniformes aplicados às %H:%M:%S')
            except Exception as e:
                self.status['kits'] = 'erro'
                self.status['kits_msg'] = f'Erro ao gravar uniformes: {e}'
                log(traceback.format_exc())
            self.status['kits_prog'] = None

        self.kit_thread = threading.Thread(target=run, daemon=True)
        self.kit_thread.start()

    def _kits_assinatura_disco(self):
        out = {}
        for variant, fname, _ in kits.VARIANTS:
            f = os.path.join(self.time['pasta'], variant, fname + '.ftex')
            try:
                out[variant] = [os.path.getsize(f), int(os.path.getmtime(f))]
            except OSError:
                out[variant] = None
        return out

    def kits_conferir(self):
        """Se outro programa (o instalador do patch) trocou as texturas que o app gravou, grava de novo."""
        if so_leitura.ATIVO:
            return
        if time.time() < getattr(self, '_kits_conf_t', 0):
            return
        self._kits_conf_t = time.time() + 60
        st = self.state or {}
        ant = st.get('kits_arquivos')
        if not ant and st.get('kits_aplicados') and self.time and self.time.get('preparado') and \
                not (self.kit_thread and self.kit_thread.is_alive()):
            # versões antigas não guardavam os arquivos: grava uma vez (o patch 4.7 sobrescreveu os uniformes)
            log('uniformes: conferência inicial, gravando de novo todas as variações')
            try:
                self.aplicar_kits()
            except Exception:
                log(traceback.format_exc())
            return
        if not ant or not self.time or not self.time.get('preparado') or (self.kit_thread and self.kit_thread.is_alive()):
            return
        if st.get('kits_aplicados') not in (None, 'teste') and st.get('kits_desenho', 1) < kits.VERSAO_DESENHO:
            # correção no desenho dos logos (ex.: manga direita): grava de novo uma vez, sozinho
            log('uniformes:', kits.NOTA_DESENHO.get(kits.VERSAO_DESENHO, 'desenho novo'), '- gravando de novo')
            self.status['aviso'] = 'Uniformes: ' + kits.NOTA_DESENHO.get(kits.VERSAO_DESENHO, 'desenho corrigido') + \
                '. O app está gravando de novo todas as variações.'
            try:
                self.aplicar_kits()
            except Exception:
                log(traceback.format_exc())
            return
        agora = self._kits_assinatura_disco()
        trocados = [v for v, a in ant.items() if a and agora.get(v) and agora[v] != a]
        if trocados:
            log('uniformes trocados por outro programa (patch?):', ', '.join(trocados), '- gravando de novo')
            self.status['aviso'] = ('O patch substituiu os uniformes do clube; o app está gravando de novo os patrocínios '
                                    'em todas as variações.')
            try:
                self.aplicar_kits()
            except Exception:
                log(traceback.format_exc())

    def time_view(self):
        t = self.time
        if not t:
            return None
        return {'id': t['id'], 'nome': t['nome'], 'preparado': bool(t.get('preparado')),
                'prep': self.times.prep.get(t['id']), 'n_uniformes': len(t['variantes']),
                'aprendidos': [k for k, v in t['slots'].items() if v.get('aprendido')]}

    def resultados_completos(self, car):
        """Partidas do clube: o histórico curto do save (só os jogos que você jogou) mais as súmulas da temporada,
        que também têm os jogos simulados. Um jogo que já está no histórico do app não entra de novo."""
        res = list(car.results or [])
        try:
            vistos = {(r['torneio'], r['mandante'], r['visitante']) for r in res}
            ja = {}
            for p in (self.state or {}).get('partidas', []):
                ja.setdefault((p['torneio'], p['mandante'], p['visitante']), []).append(p.get('data') or '')
            for i, m in enumerate(sumulas.do_time(bytes(car.sf.data), car.team_id or self.tid())):
                k = (m['torneio'], m['mandante'], m['visitante'])
                if k in vistos:
                    continue
                dj = sim.s2d(m['data'])
                if any(d and dj - dt.timedelta(days=1) <= sim.s2d(d[:10]) <= dj + dt.timedelta(days=200)
                       for d in ja.get(k, [])):
                    continue
                res.append({**m, 'offset': 10 ** 12 + i, 'data_jogo': m['data']})
        except Exception:
            log(traceback.format_exc())
        return res

    def estatisticas_view(self):
        e = self.estatisticas
        if not e:
            return None
        nm = lambda i: self.names.get(i, f'Time {i}')
        jog = [{**j, 'pendurado': [nome_torneio(t, 'copa') for t in j.get('pendurado', [])]} for j in e.get('jogadores', [])]
        return {**e, 'jogadores': jog, 'sumulas': [{**p, 'mandante_nome': nm(p['mandante']), 'visitante_nome': nm(p['visitante']),
                                  'torneio_nome': nome_torneio(p['torneio'], f"Torneio {p['torneio']}")}
                                 for p in e['sumulas']]}

    # ----- visão para a interface -----
    def view(self):
        st = self.state or {}
        eng = self.engine
        nm = lambda i: self.names.get(i, f'Time {i}')
        partidas = []
        for p in st.get('partidas', [])[-10:]:
            partidas.append({**p, 'mandante_nome': nm(p['mandante']), 'visitante_nome': nm(p['visitante']),
                             'torneio_nome': nome_torneio(p['torneio'], 'Copa')})
        empresas = []
        for n, e in sorted(st.get('empresas', {}).items()):
            empresas.append({'nome': n, **e, 'global': sim.e_global(n, e), 'ref': sim.REFERENCIAS.get(n)})
        return {
            'pronto': self.state is not None, 'versao': VERSAO,
            'mercado_app': self.mercado_ligado(),
            'eventos_jogo': (getattr(self, 'eventos_jogo', None) or [])[-12:],
            'config': {'problemas': config_status(), 'pasta_jogo': CFG.get('pasta_jogo', ''),
                       'pasta_saves': CFG.get('pasta_saves', ''), 'pasta_logos': CFG.get('pasta_logos', ''),
                       'tecnico_nome': CFG.get('tecnico_nome', ''), 'primeira': not CFG.get('configurado')},
            'clube': self.clube() if (self.time or self.state is not None or CFG.get('clube')) else '', 'time': self.time_view(),
            'moeda': {'cod': sim.MOEDA['cod'], 'simbolo': sim.moeda()[0], 'taxa': sim.moeda()[1],
                      'opcoes': {k: v[0] for k, v in sim.MOEDAS.items()}}, 'elenco': self.elenco_view(), 'mercado': self.mercado_view(), **self.extras_view(), 'moral_data': self.moral_data, 'data': st.get('data'), 'data_vivo': (st.get('data_vivo') or {}).get('data') == st.get('data') and (st.get('data_vivo') or {}).get('save') != st.get('data'), 'dinheiro': st.get('dinheiro', {}), 'taxa_transf': self._taxa_transf(),
            'atratividade': eng.atratividade() if eng else None, 'forma': eng.forma() if eng else '',
            'partidas': partidas[::-1], 'tabela': st.get('tabela'),
            'linha_tempo': [{**p, 'mandante_nome': nm(p['mandante']), 'visitante_nome': nm(p['visitante']),
                             'torneio_nome': nome_torneio(p['torneio'], f"Torneio {p['torneio']}")}
                            for p in st.get('partidas', [])[-30:]],
            'gestao': self.gestao_view(), 'cores': self.cores_time(), 'carreira': self.carreira_view(),
            'ofertas': [o for o in st.get('ofertas', []) if o['status'] in ('aberta', 'aguardando')],
            'ofertas_hist': [o for o in st.get('ofertas', []) if o['status'] not in ('aberta', 'aguardando')][-20:][::-1],
            'contratos': st.get('contratos', []),
            'mensagens': st.get('mensagens', [])[-60:][::-1],
            'ingame': st.get('ingame'), 'empresas': empresas, 'empresas_removidas': st.get('empresas_removidas', []),
            'empresas_sem_logo': self.logos.sem_imagem([e['nome'] for e in empresas]),
            'redistrib': st.get('redistrib', [])[-6:][::-1],
            'slots': [{'id': k, **{kk: vv for kk, vv in kits.SLOTS[k].items() if kk != 'lugares'}} for k in kits.SLOT_ORDER],
            'livres': eng.slots_livres(eng.hoje()) if eng and eng.hoje() else [],
            'familias': kits.FAMILIAS if self.time else {},
            'save': st.get('save_info'), 'jogo_aberto': self.game_running(), 'gravacao': self.estado_gravacao(),
            'reabrir_pes': bool(self.vivo_estado().get('reabrir')),
            'status': {**self.status, 'aviso': None} if time.time() - (getattr(self, 'avisos_vistos', None) or {}).get(self.status.get('aviso') or '', 0) < 600 else self.status, 'avisos': st.pop('avisos', []) if st else [],
            'kits_pendentes': self.kits_pendentes(), 'multas': st.get('multas', []),
            'fin_hist': st.get('fin_hist', [])[-60:],
            'fin_saves': st.get('fin_saves', [])[-15:][::-1],
            'proximos': st.get('proximos', [])[:8],
            'juniores': self.juniores,
            'mundo': mundo.Mundo(st, self.clube(), self.tid()).view() if st else None, 'jornalistas': imprensa.lista(),
            'assessor': assessor.Assessor(st, self.clube(), self.tid(), CFG.get('tecnico_nome') or 'Técnico').view() if st else None,
            'zerar_pat': st.get('zerar_pat'),
            'dirigentes': self.dirigentes_view() if st else None,
            'marketing': self.marketing_view() if st else None,
            'estatisticas': self.estatisticas_view(), 'matchday': self.matchday_view(), 'tribunal': self.tribunal_view(), 'dossie': self.dossie_view(), 'bilheteria': self.bilheteria_view(), 'museu': self.museu_view(), 'ofertas_jogo': self.ofertas_jogo_view(), 'assumiu': (self.state or {}).get('assumiu'), 'clube_real': financas_clubes.clube(self.tid()) if self.tid() else None, 'planos_salvos': (self.state or {}).get('planos_salvos', []), 'conselho': conselho.view(self.state) if self.state else None, 'caixa_hist': (self.state or {}).get('caixa_hist', [])[-60:],
            'escalacao': self.escalacao_view() if st else None,
            'multa_estimada': {c['id']: eng.multa_rescisao(c) for c in st.get('contratos', [])
                               if c['status'] == 'ativo'} if eng and eng.hoje() else {},
        }


A = App()


def watcher():
    while True:
        try:
            A.tick()
        except Exception:
            log(traceback.format_exc())
        time.sleep(3)


def atualizar_logos():
    """Lê a pasta de logos: empresas novas entram no app; imagens trocadas ou sem cópia limpa são refeitas
    com o fundo transparente."""
    with LOGOS_LOCK:
        novos = A.logos.scan()
        atualizados = list(A.logos.atualizados)
        renomeados = dict(A.logos.renomeados)
    if (novos or renomeados) and A.engine:
        with LOCK:
            for velho, novo_nome in renomeados.items():
                A.engine.renomear_empresa(velho, novo_nome)
            A.engine.sync_empresas([(n['nome'], n['pasta']) for n in novos])
            A.persist()
    if novos:
        log('logos novos:', [n['nome'] for n in novos])
    if atualizados:
        log('logos refeitos:', atualizados)
    return novos, atualizados


def copia_watcher():
    """Cópia do save para análise a distância (core/copia_remota.py): confere a cada minuto."""
    while True:
        try:
            copia_remota.enviar(DATA, A.save_path, A.state_path, VERSAO, pasta_jogo=CFG.get('pasta_jogo'))
        except Exception:
            log(traceback.format_exc())
        time.sleep(60)


def logos_watcher():
    while True:
        try:
            atualizar_logos()
        except Exception:
            log(traceback.format_exc())
        time.sleep(20)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode('utf-8')
        elif isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', 'no-store')
        if getattr(self, '_cookie', None):
            self.send_header('Set-Cookie', f'k={self._cookie}; Path=/; Max-Age=31536000; SameSite=Lax')
        self.send_header('Content-Length', str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, OSError):
            pass   # a janela fechou ou recarregou no meio da resposta: não é erro

    def _permitido(self, q=None):
        """4.28: no PC (127.0.0.1) tudo vale. Pela rede de casa (celular) só com o código do link."""
        ip = (self.client_address or ('',))[0]
        if ip in ('127.0.0.1', '::1', '::ffff:127.0.0.1'):
            return True
        tok = CFG.get('celular_token')
        if not CFG.get('celular') or not tok:
            return False
        if (q or {}).get('k') == tok:
            self._cookie = tok
            return True
        ck = self.headers.get('Cookie') or ''
        return any(c.strip() == f'k={tok}' for c in ck.split(';'))

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        livres = ('/sw.js', '/offline.html', '/icone-192.png', '/icone-512.png', '/apple-touch-icon.png', '/icone.png', '/favicon.ico')
        if u.path not in livres and not self._permitido(q):
            if u.path in ('/', '/index.html'):
                return self.send(403, PAGINA_CODIGO.replace('__ERRO__', 'Código errado. Confira no PC.' if q.get('k') else ''),
                                 'text/html; charset=utf-8')
            return self.send(403, {'erro': 'Acesso pela rede só com o código do celular (Sistema > Celular).'})
        try:
            if u.path.startswith('/web/') and u.path.endswith('.js'):
                p = os.path.join(APP_DIR, 'web', os.path.basename(u.path))
                if os.path.exists(p):
                    return self.send(200, open(p, 'rb').read(), 'text/javascript; charset=utf-8')
            if u.path in ('/', '/index.html'):
                return self.send(200, open(os.path.join(APP_DIR, 'web', 'index.html'), 'rb').read(), 'text/html; charset=utf-8')
            if u.path == '/api/saves':
                return self.send(200, {'saves': A.listar_saves(), 'atual': A.save_path})
            if u.path == '/api/versao':
                return self.send(200, {'versao': VERSAO})
            if u.path == '/api/celular':
                return self.send(200, celular_info())
            if u.path == '/api/atualizacao':
                try:
                    return self.send(200, checar_atualizacao())
                except Exception as e:
                    return self.send(200, {'atual': VERSAO, 'tem': False, 'erro': str(e)})
            if u.path == '/manifest.webmanifest':
                cl = A.clube() if A.state else ''
                return self.send(200, {
                    'name': 'Carreira PES 21' + (f' · {cl}' if cl else ''), 'short_name': 'Carreira',
                    'description': 'App de Carreira do PES 2021 no celular', 'lang': 'pt-BR',
                    'start_url': '/' + (f"?k={CFG.get('celular_token')}" if CFG.get('celular_token') and
                                        (self.client_address or ('',))[0] not in ('127.0.0.1', '::1') else ''),
                    'scope': '/', 'display': 'standalone', 'orientation': 'portrait',
                    'background_color': '#050A07', 'theme_color': '#050A07',
                    'icons': [{'src': '/icone-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any maskable'},
                              {'src': '/icone-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'}]},
                    'application/manifest+json; charset=utf-8')
            if u.path == '/sw.js':
                return self.send(200, open(os.path.join(APP_DIR, 'web', 'sw.js'), 'rb').read(), 'text/javascript; charset=utf-8')
            if u.path == '/offline.html':
                return self.send(200, open(os.path.join(APP_DIR, 'web', 'offline.html'), 'rb').read(), 'text/html; charset=utf-8')
            if u.path in ('/icone-192.png', '/icone-512.png', '/apple-touch-icon.png'):
                f = 'icone-512.png' if '512' in u.path else 'icone-192.png'
                return self.send(200, open(os.path.join(APP_DIR, 'web', f), 'rb').read(), 'image/png')
            if u.path in ('/icone.ico', '/icone.png', '/favicon.ico'):
                f = 'icone.png' if u.path.endswith('png') else 'icone.ico'
                return self.send(200, open(os.path.join(APP_DIR, 'web', f), 'rb').read(),
                                 'image/png' if f.endswith('png') else 'image/x-icon')
            if u.path == '/api/formacoes':
                with LOCK:
                    return self.send(200, {'lista': A.formacoes_catalogo()})
            if u.path == '/api/sistema':
                with LOCK:
                    return self.send(200, A.sistema_view())
            if u.path == '/api/aovivo':
                return self.send(200, {**A.aovivo.estado(A.names), 'meu': A.tid()})
            if u.path == '/api/estado':
                with LOCK:
                    return self.send(200, A.view())
            if u.path.startswith('/foto/') and u.path.endswith('.png'):
                try:
                    pid = int(os.path.basename(u.path)[:-4])
                except ValueError:
                    return self.send(404, {'erro': 'id'})
                b = foto_jogador(pid)
                return self.send(200, b, 'image/png') if b else self.send(404, {'erro': 'sem foto'})
            if u.path.startswith('/retro/') and u.path.endswith('.png'):
                with LOCK:
                    st = A.state or {}
                    ano = int(os.path.basename(u.path)[:-4])
                    s_ = next((x for x in retro.resumo(st, A.tid(), A.names, set(A.rivais_ids())) if x['ano'] == ano), None)
                if not s_:
                    return self.send(404, {'erro': 'temporada não encontrada'})
                from PIL import Image as _I
                eb = A.escudo_png()
                png = retro.capa(s_, A.clube(), _I.open(io.BytesIO(eb)) if eb else None, A.cores_time(),
                                 CFG.get('tecnico_nome') or 'Técnico')
                return self.send(200, png, 'image/png')
            if u.path.startswith('/tecnico/cena/'):
                humor = os.path.basename(unquote(u.path))[:-4]
                b = A.cena_jpg(humor)
                return self.send(200, b, 'image/jpeg') if b else self.send(404, {'erro': 'sem cena'})
            if u.path.startswith('/tecnico/'):
                nome = os.path.basename(unquote(u.path[9:]))
                p = os.path.join(DATA, 'tecnico', nome)
                if os.path.exists(p) and nome.lower().endswith('.png'):
                    return self.send(200, open(p, 'rb').read(), 'image/png')
                return self.send(404, {'erro': 'sem imagem'})
            if u.path.startswith('/escudo/') and u.path.endswith('.png'):
                try:
                    tid_ = int(os.path.basename(u.path)[:-4])
                except ValueError:
                    return self.send(404, {'erro': 'id'})
                b = escudos.png(DATA, CFG.get('pasta_jogo', ''), A.mapa, tid_, log)
                return self.send(200, b, 'image/png') if b else self.send(404, {'erro': 'sem escudo'})
            if u.path == '/api/campeonatos':
                with LOCK:
                    return self.send(200, {'comps': A.campeonatos, 'proximos': (A.state or {}).get('proximos', []),
                                           'meu': A.tid()})
            if u.path == '/escudo.png':
                b = A.escudo_png()
                if not b and A.time:        # uniformes ainda não preparados: usa o escudo do patch, como dos outros
                    try:
                        b = escudos.png(DATA, CFG.get('pasta_jogo', ''), A.mapa, A.time['id'], log)
                    except Exception:
                        b = None
                return self.send(200, b, 'image/png') if b else self.send(404, {'erro': 'sem escudo'})
            if u.path.startswith('/logo/'):
                nome = unquote(u.path[6:])
                if nome.lower().endswith('.png'):
                    nome = nome[:-4]
                p = A.logos.path(nome)
                if os.path.exists(p):
                    return self.send(200, open(p, 'rb').read(), 'image/png')
                return self.send(404, {'erro': 'logo'})
            if u.path == '/api/estudio':
                fam = q.get('familia') or next(iter(kits.FAMILIAS), None)
                if not fam:
                    return self.send(404, {'erro': 'nenhum uniforme detectado ainda'})
                variant, fname, _ = next(v for v in kits.VARIANTS if v[2] == fam)
                A.sync_estudio()
                pal = estudio.paleta(kits.base_image(APP_DIR, variant, fname))
                return self.send(200, {'paleta': pal, 'cfg': (A.state or {}).get('estudio', {}).get(fam),
                                       'presets': estudio.PRESETS, 'familias': kits.FAMILIAS})
            if u.path == '/api/estudio/previa':
                fam = q.get('familia') or next(iter(kits.FAMILIAS), None)
                if not fam:
                    return self.send(404, {'erro': 'nenhum uniforme detectado ainda'})
                variant, fname, _ = next(v for v in kits.VARIANTS if v[2] == fam)
                A.sync_estudio()
                cfg = json.loads(q['cfg']) if q.get('cfg') else None
                with LOCK:
                    cs = json.loads(json.dumps([c for c in (A.state or {}).get('contratos', [])
                                                if c['status'] in ('ativo', 'assinado')]))
                img = kits.compose(APP_DIR, variant, fname, fam, cs, A.logos.load, estudio_cfg=cfg)
                out = io.BytesIO()
                kits.preview(img, int(q.get('w', 640))).save(out, 'JPEG', quality=88)
                return self.send(200, out.getvalue(), 'image/jpeg')
            if u.path in ('/api/numero', '/api/numero/previa'):
                fam = q.get('familia') or next(iter(kits.FAMILIAS), None)
                if not fam:
                    return self.send(404, {'erro': 'nenhum uniforme detectado ainda'})
                variant, fname, _ = next(v for v in kits.VARIANTS if v[2] == fam)
                kd = (A.time or {}).get('pasta') or ''
                bd = kits.BASE['dir'] or os.path.join(APP_DIR, 'data', 'kits_base')
                nome = numeros.costas(kd, variant) if kd else None
                if not nome:
                    if u.path == '/api/numero':
                        return self.send(200, {'tem': False})
                    return self.send(404, {'erro': 'sem textura de número'})
                img = numeros._ler(numeros.original(kd, bd, variant, nome))
                orig = numeros.cor_dominante(img)
                cfg = json.loads(q['cfg']) if q.get('cfg') else (A.state or {}).get('estudio', {}).get(fam)
                cfg = dict(cfg or {}, ativo=True)
                pal = estudio.paleta(kits.base_estudio(APP_DIR, variant, fname, cfg))
                camisa = pal[0]['cor'] if pal else '#333333'
                cor = q.get('cor') or cfg.get('cor_numero') or orig
                if u.path == '/api/numero':
                    c = numeros.contraste(cor, camisa)
                    return self.send(200, {'tem': True, 'original': orig, 'atual': cor, 'camisa': camisa,
                                           'contraste': float(c), 'aviso': bool(c < 2.0), 'sugestao': numeros.sugestao(camisa)})
                if cor.lower() != (orig or '').lower():
                    img = numeros.recolorir(img, cor)
                out = io.BytesIO()
                numeros.dez(img, camisa, int(q.get('h', 110))).save(out, 'PNG')
                return self.send(200, out.getvalue(), 'image/png')
            if u.path == '/api/preview':
                fam = q.get('familia') or next(iter(kits.FAMILIAS), None)
                if not fam:
                    return self.send(404, {'erro': 'nenhum uniforme detectado ainda'})
                variant, fname, _ = next(v for v in kits.VARIANTS if v[2] == fam)
                with LOCK:
                    cs = json.loads(json.dumps([c for c in (A.state or {}).get('contratos', [])
                                                if c['status'] in ('ativo', 'assinado')]))
                if q.get('cand'):
                    cand = json.loads(q['cand'])
                    cs = [c for c in cs if c['slot'] != cand['slot'] and c.get('id') != cand.get('id')] + [cand]
                img = kits.compose(APP_DIR, variant, fname, fam, cs, A.logos.load)
                out = io.BytesIO()
                kits.preview(img, int(q.get('w', 520))).save(out, 'JPEG', quality=88)
                return self.send(200, out.getvalue(), 'image/jpeg')
            if u.path == '/api/time/revisao':
                t = A.time
                if not t:
                    return self.send(200, {'familias': {}})
                return self.send(200, {'familias': t['familias'], 'prep': A.times.prep.get(t['id']),
                                       'itens': {f: A.times.itens_revisao(t, f) for f in t['familias']},
                                       'preparado': bool(t.get('preparado')), 'nome': t['nome'],
                                       'legado': bool(t.get('legado'))})
            if u.path == '/api/time/imagem':
                # textura inteira (1024px): 'original' com as caixas ou 'limpa' (base do app)
                t = A.time
                fam = q.get('familia') or next(iter(t['familias']))
                variant, fname, _ = A.times.principal(t, fam)
                if q.get('tipo') == 'limpa':
                    from core import ftex
                    p = kits.base_path(APP_DIR, variant, fname)
                    if not os.path.exists(p):
                        return self.send(404, {'erro': 'ainda não limpo'})
                    img = ftex.read(p).convert('RGB').resize((1024, 1024))
                else:
                    p = os.path.join(A.times.dir(t['id']), f'revisao_{fam}.jpg')
                    if not os.path.exists(p):
                        return self.send(404, {'erro': 'ainda não detectado'})
                    img = __import__('PIL.Image', fromlist=['Image']).open(p)
                out = io.BytesIO()
                img.save(out, 'JPEG', quality=86)
                return self.send(200, out.getvalue(), 'image/jpeg')
            if u.path == '/api/copia':
                return self.send(200, copia_remota.publico(DATA))
            if u.path == '/api/clubes_financas':
                from core import financas_clubes
                if q.get('time_id'):
                    return self.send(200, {'clube': financas_clubes.clube(q['time_id'])})
                return self.send(200, {'clubes': financas_clubes.todos()})
            if u.path == '/api/valor_justo':
                with LOCK:
                    if not q.get('empresa') or not q.get('slot'):
                        return self.send(400, {'erro': 'faltou empresa ou posição'})
                    return self.send(200, {'valor': A.engine.valor_justo(q['empresa'], q['slot'])})
            return self.send(404, {'erro': 'não encontrado'})
        except Exception as e:
            log(traceback.format_exc())
            return self.send(500, {'erro': str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        if not self._permitido():
            return self.send(403, {'erro': 'Acesso pela rede só com o link do celular.'})
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n) or b'{}')
        if so_leitura.ATIVO and (u.path in SO_LEITURA_ROTAS or u.path.startswith('/api/escalacao')):
            return self.send(409, {'erro': so_leitura.MOTIVO})
        if so_leitura.ATIVO and u.path == '/api/diretor/pedido' and body.get('tipo') in ('mover', 'aporte'):
            return self.send(409, {'erro': 'No GOGOSZ Ultimate a verba é remanejada no próprio jogo (Gestão Financeira → '
                                           'Realocação). Em modo só leitura o app não mexe no dinheiro do save.'})
        if u.path == '/api/celular':
            ativo = bool(body.get('ativo'))
            CFG['celular'] = ativo
            if ativo and not CFG.get('celular_token'):
                CFG['celular_token'] = codigo_celular()
            if body.get('novo_codigo'):
                CFG['celular_token'] = codigo_celular()
            jsave(os.path.join(DATA, 'config.json'), CFG)
            threading.Timer(1.0, reiniciar).start()
            return self.send(200, {'ok': True, 'reiniciando': True})
        if u.path == '/api/atualizar':
            try:
                n = atualizar()
            except Exception as e:
                return self.send(500, {'erro': f'Não consegui atualizar: {e}'})
            self.send(200, {'ok': True, 'arquivos': n})
            reiniciar()
            return
        if u.path == '/api/save/escolher':
            caminho = body.get('caminho', '')
            if not os.path.exists(caminho):
                return self.send(400, {'erro': 'Esse save não existe mais.'})
            with LOCK:
                A.persist()
                CFG['save_escolhido'] = caminho
                CFG['save_escolhido_em'] = time.time()
                jsave(os.path.join(DATA, 'config.json'), CFG)
                A.save_path = None; A.save_mtime = None; A.state = None; A.state_path = None
                A.engine = None; A.career = None
            log('save escolhido:', caminho)
            return self.send(200, {'ok': True})
        if u.path.startswith('/api/time/'):
            try:
                with LOCK:
                    t = A.time
                    if not t:
                        raise ValueError('O app ainda está lendo o save.')
                    if A.times.prep.get(t['id'], {}).get('rodando'):
                        raise ValueError('A preparação dos uniformes ainda está rodando. Aguarde.')
                    if t.get('legado'):
                        raise ValueError('Os uniformes deste clube foram preparados à mão numa versão anterior do app.')
                    fam = body.get('familia')
                    d = (t.get('deteccao') or {}).get(fam) if fam else None
                    if u.path == '/api/time/marcar':
                        fora = set(d.get('desmarcados', []))
                        if body.get('chave', '').startswith('extra:'):
                            i = int(body['chave'].split(':')[1])
                            if not body.get('marcado') and 0 <= i < len(d['extras']):
                                d['extras'].pop(i)
                        elif body.get('marcado'):
                            fora.discard(body['chave'])
                        else:
                            fora.add(body['chave'])
                        d['desmarcados'] = sorted(fora)
                    elif u.path == '/api/time/extra':
                        c = [int(max(0, min(2048, v))) for v in body['caixa']]
                        x0, x1 = sorted((c[0], c[2])); y0, y1 = sorted((c[1], c[3]))
                        if x1 - x0 < 6 or y1 - y0 < 6:
                            raise ValueError('Área muito pequena.')
                        d.setdefault('extras', []).append([x0, y0, x1, y1])
                    elif u.path == '/api/time/limpar':
                        A.preparar_time()
                    elif u.path == '/api/time/detectar':
                        A.preparar_time(so_detectar=True)
                    else:
                        return self.send(404, {'erro': 'não encontrado'})
                    A.times.salvar(t)
                return self.send(200, {'ok': True})
            except ValueError as e:
                return self.send(400, {'erro': str(e)})
            except Exception as e:
                log(traceback.format_exc())
                return self.send(500, {'erro': str(e)})
        if u.path == '/api/moeda':
            cod = body.get('cod')
            if cod not in sim.MOEDAS:
                return self.send(400, {'erro': 'moeda desconhecida'})
            sim.MOEDA['cod'] = cod
            CFG['moeda'] = cod
            jsave(os.path.join(DATA, 'config.json'), CFG)
            return self.send(200, {'ok': True})
        if u.path == '/api/config/detectar':
            return self.send(200, {'jogo': detectar_jogo(), 'saves': detectar_saves()})
        if u.path == '/api/config/escolher':
            try:
                import tkinter as tk
                from tkinter import filedialog
                r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)
                p = filedialog.askdirectory(title=body.get('titulo') or 'Escolha a pasta',
                                            initialdir=body.get('inicial') or None)
                r.destroy()
            except Exception as e:
                return self.send(400, {'erro': f'Não consegui abrir a janela de pastas ({e}). Cole o caminho no campo.'})
            return self.send(200, {'pasta': os.path.normpath(p) if p else ''})
        if u.path.startswith(('/api/comissao/', '/api/elenco/', '/api/clube/')):
            if A.state is None:
                return self.send(400, {'erro': 'Carregue uma carreira primeiro.'})
            hoje = sim.s2d(A.state['data']) if A.state.get('data') else None
            st, clube, eng = A.state, A.clube(), A.engine
            try:
                with LOCK:
                    mu = mundo.Mundo(st, clube, A.tid())
                    if u.path == '/api/comissao/prelecao':
                        prox_ = (st.get('proximos') or [None])[0]
                        comissao.prelecao(st, prox_, body.get('tom'), st.get('data'))
                        try:
                            tit_ = [x['nome'] for x in ((A.escalacao_view() or {}).get('titulares') or []) if x.get('nome')]
                            adv_ = prox_['v'] if prox_['m'] == A.tid() else prox_['m']
                            ef_ = comissao.prelecao_efeito(st, prox_, body.get('tom'), tit_, A.tid(),
                                                           adv_ in set(A.rivais_ids()), st.get('data'))
                            if ef_:
                                A.sincronizar_jogo()
                        except Exception:
                            log(traceback.format_exc())
                    elif u.path == '/api/elenco/renovar':
                        if body.get('indicar'):
                            gestao_elenco.indicar_renovacao(st, int(body['id']), A.elenco or [], hoje)
                        gestao_elenco.decidir_renovacao(st, int(body['id']), bool(body.get('renovar')), hoje, clube,
                                                        A.estatisticas, eng, A.tid())
                        A.renovacoes_no_jogo()
                    elif u.path == '/api/elenco/base':
                        if body.get('acao') == 'emprestar' and not A.mercado_ligado():
                            return self.send(400, {'erro': 'Empréstimos agora são feitos no PES (Negociações).'})
                        gestao_elenco.base_decidir(st, int(body['id']), body.get('acao'), A.juniores or [], hoje, clube, eng)
                    elif u.path == '/api/elenco/emprestar':
                        if not A.mercado_ligado():
                            return self.send(400, {'erro': 'Empréstimos agora são feitos no PES (Negociações).'})
                        gestao_elenco.emprestar(st, int(body['id']), A.elenco or [], hoje, clube, eng)
                    elif u.path == '/api/elenco/insatisfeito':
                        gestao_elenco.responder_insatisfeito(st, int(body['id']), body.get('acao'), hoje, clube, eng)
                    elif u.path == '/api/elenco/salario':
                        r_ = A.ajustar_salario(int(body['id']), int(body.get('pct')))
                        A.persist()
                        return self.send(200, {'ok': True, 'salario': r_})
                    elif u.path == '/api/elenco/rescindir':
                        r_ = A.rescindir(int(body['id']))
                        A.persist()
                        return self.send(200, {'ok': True, 'rescisao': r_})
                    elif u.path == '/api/elenco/conversar':
                        r_ = gestao_elenco.conversar(st, int(body['id']), body.get('tipo'), A.elenco or [], A.estatisticas, hoje, clube)
                        A.persist()
                        return self.send(200, {'ok': True, 'conversa': r_})
                    elif u.path == '/api/clube/prioridades':
                        clube_eventos.definir_prioridades(st, body.get('posicoes') or [], hoje)
                    elif u.path == '/api/clube/pedido_venda':
                        clube_eventos.responder_pedido_venda(st, bool(body.get('aceitar')), hoje, clube, mu, eng)
                    else:
                        return self.send(404, {'erro': 'não encontrado'})
                    A.persist()
            except ValueError as e:
                return self.send(400, {'erro': str(e)})
            return self.send(200, {'ok': True})
        if u.path.startswith('/api/mercado/'):
            if A.state is None:
                return self.send(400, {'erro': 'Carregue uma carreira primeiro.'})
            hoje = sim.s2d(A.state['data']) if A.state.get('data') else None
            if not A.mercado_ligado() and u.path in ('/api/mercado/varrer', '/api/mercado/buscar', '/api/mercado/indicar',
                                                     '/api/mercado/listar', '/api/mercado/responder'):
                return self.send(400, {'erro': 'Mercado do app desligado: contratações, vendas e empréstimos no PES.'})
            try:
                with LOCK:
                    if u.path == '/api/mercado/varrer':
                        pos = [p for p in body.get('posicoes', []) if p in mercado.POSICOES]
                        if not pos:
                            return self.send(400, {'erro': 'Escolha pelo menos uma posição.'})
                        pool = A.pool_mercado()
                        mercado.varrer(A.state, pos, pool, A.tid(), A.elenco or [], hoje, ctx=A.mercado_ctx(pool))
                    elif u.path == '/api/mercado/buscar':
                        pool = A.pool_mercado()
                        mercado.buscar(A.state, pool, A.mercado_ctx(pool), body.get('filtros') or {}, A.tid())
                    elif u.path == '/api/mercado/indicar':
                        mercado.indicar(A.state, int(body['id']), hoje, A.tid(), A.clube(), A.engine, ctx=A.mercado_ctx(),
                                        emprestimo=bool(body.get('emprestimo')))
                    elif u.path == '/api/mercado/acertar_teste':
                        if not CFG.get('efetivar_transferencias', True):
                            return self.send(400, {'erro': 'Transferência pelo app desligada: faça o negócio no menu do PES.'})
                        if not A.no_slot_teste():
                            return self.send(400, {'erro': 'Só no espaço de teste.'})
                        mercado.acertar_agora(A.state, body['id'], hoje, A.tid(), A.engine, A.clube())
                        A.transferencias_no_jogo()
                    elif u.path == '/api/mercado/listar':
                        lst = mercado._m(A.state).setdefault('listados', [])
                        pid_ = int(body['id'])
                        if body.get('on') and pid_ not in lst:
                            lst.append(pid_)
                        elif not body.get('on') and pid_ in lst:
                            lst.remove(pid_)
                        A.lista_venda_sincronizar()
                        A.lista_venda_no_save()
                    elif u.path == '/api/mercado/cancelar':
                        mercado.cancelar(A.state, body['id'])
                    elif u.path == '/api/mercado/responder':
                        if body.get('aprovar') and body.get('revenda'):
                            pr = next((x for x in mercado._m(A.state)['propostas'] if x['id'] == body['id']
                                       and x['status'] == 'consulta'), None)
                            if pr:
                                mecanicas.pedir_revenda(A.state, pr)
                        mercado.responder(A.state, body['id'], bool(body.get('aprovar')), hoje, A.clube(), A.engine)
                    else:
                        return self.send(404, {'erro': 'não encontrado'})
                    A.persist()
            except ValueError as e:
                return self.send(400, {'erro': str(e)})
            return self.send(200, {'ok': True, 'mercado': A.mercado_view()})
        if u.path == '/api/copia':
            c = copia_remota.ler_cfg(DATA)
            if 'repo' in body:
                c['repo'] = (body.get('repo') or '').strip().strip('/').replace('https://github.com/', '')
            if (body.get('token') or '').strip():
                c['token'] = body['token'].strip()
            if 'ativo' in body:
                c['ativo'] = bool(body['ativo'])
            if c.get('ativo') and c.get('token') and c.get('repo'):
                try:
                    t = copia_remota.testar(c['token'], c['repo'])
                except Exception as e:
                    t = {'ok': False, 'erro': str(e)}
                if not t['ok']:
                    return self.send(400, {'erro': t['erro']})
            copia_remota.salvar_cfg(DATA, c)
            if body.get('enviar_agora'):
                threading.Thread(target=copia_remota.enviar, args=(DATA, A.save_path, A.state_path, VERSAO, True, CFG.get('pasta_jogo')),
                                 daemon=True).start()
            return self.send(200, copia_remota.publico(DATA))
        if u.path == '/api/config':
            jogo = (body.get('pasta_jogo') or '').strip().strip('"')
            saves = (body.get('pasta_saves') or '').strip().strip('"')
            logos = (body.get('pasta_logos') or '').strip().strip('"')
            if not _jogo_ok(jogo):
                return self.send(400, {'erro': 'Não achei o PES2021.exe nessa pasta do jogo.'})
            if not _saves_em(saves):
                return self.send(400, {'erro': 'Não achei saves do Master League nessa pasta (ela deve ter subpastas com "save\\ML...").'})
            mudou_saves = saves != CFG.get('pasta_saves')
            CFG.update(pasta_jogo=jogo, pasta_saves=saves, configurado=True)
            if logos:
                CFG['pasta_logos'] = logos
            nome = (body.get('tecnico_nome') or '').strip()[:40]
            if nome:
                CFG['tecnico_nome'] = nome
            if mudou_saves:
                CFG.pop('save_escolhido', None)
            jsave(os.path.join(DATA, 'config.json'), CFG)
            aplicar_so_leitura()
            try:
                competicoes.carregar(CFG.get('pasta_jogo'))
            except Exception:
                pass
            self.send(200, {'ok': True})
            reiniciar()
            return
        if u.path == '/api/logos/atualizar':
            try:
                novos, atual = atualizar_logos()
            except Exception as e:
                log(traceback.format_exc())
                return self.send(500, {'erro': f'Não consegui ler a pasta de logos: {e}'})
            with LOCK:
                nomes = list(((A.state or {}).get('empresas') or {}).keys())
            return self.send(200, {'novas': [n['nome'] for n in novos], 'atualizadas': atual,
                                   'sem_imagem': A.logos.sem_imagem(nomes),
                                   'pasta': A.logos.logos_dir, 'pasta_existe': os.path.isdir(A.logos.logos_dir)})
        if u.path == '/api/logos/enviar':
            import base64
            nome = (body.get('nome') or '').strip()
            dados = body.get('dados') or ''
            if not nome or not dados:
                return self.send(400, {'erro': 'Faltou a empresa ou a imagem.'})
            try:
                raw = base64.b64decode(dados.split(',', 1)[-1])
                with LOGOS_LOCK:
                    A.logos.definir(nome, raw)
            except Exception as e:
                log(traceback.format_exc())
                return self.send(400, {'erro': f'Não consegui usar essa imagem ({e}).'})
            return self.send(200, {'ok': True})
        if u.path == '/api/aviso/ok':          # 4.45: sem esperar a trava (antes o botão demorava com o app ocupado)
            A._aviso_ok()
            return self.send(200, {'ok': True})
        if u.path == '/api/sair':
            self.send(200, {'ok': True})
            log('App encerrado pelo usuário')
            threading.Timer(0.5, lambda: os._exit(0)).start()
            return
        try:
            with LOCK:
                eng = A.engine
                if eng is None:
                    raise ValueError('O app ainda está lendo o save. Aguarde alguns segundos.')
                if u.path == '/api/oferta/aceitar':
                    c = eng.aceitar(body['id'])
                    vis = body.get('visual') or {}
                    for k in ('escala', 'inclinacao', 'dx', 'dy'):
                        if k in vis:
                            c[k] = float(vis[k])
                    if vis.get('ajustes'):
                        c['ajustes'] = vis['ajustes']
                    if vis.get('cores'):
                        c['cores'].update(vis['cores'])
                    A.aplicar_creditos()
                    A.mundo_processar()
                    A.persist()
                    return self.send(200, {'ok': True, 'contrato': c})
                if u.path == '/api/oferta/recusar':
                    eng.recusar(body['id']); A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/oferta/pedir_mais':
                    eng.pedir_mais(body['id'], int(body['pct']), body.get('clausulas'), body.get('anos'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/procurar':
                    o = eng.procurar(body['empresa'], body['slot'], int(body['valor']), int(body['anos']),
                                     body.get('clausulas'))
                    A.persist(); return self.send(200, {'ok': True, 'oferta': o})
                if u.path == '/api/contrato/visual':
                    fams = list(kits.FAMILIAS) if body.get('todos') else [body.get('familia')]
                    for c in A.state['contratos']:
                        if c['id'] == int(body['id']):
                            base = kits.ajuste(c, body.get('familia') or next(iter(kits.FAMILIAS)))
                            for k in ('escala', 'inclinacao', 'dx', 'dy'):
                                if k in body:
                                    base[k] = float(body[k])
                            for f in fams:
                                if f:
                                    c.setdefault('ajustes', {})[f] = dict(base)
                            if body.get('cores'):
                                c['cores'].update(body['cores'])
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/estudio/salvar':
                    cfg = body.get('cfg') or {}
                    cfg['ativo'] = True
                    A.state.setdefault('estudio', {})[body['familia']] = cfg
                    A.sync_estudio(); A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/estudio/remover':
                    (A.state.get('estudio') or {}).pop(body['familia'], None)
                    A.sync_estudio(); A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/tecnico/foto':
                    import base64
                    dados = base64.b64decode(body['dados'].split(',')[-1])
                    humor = body.get('humor') if body.get('humor') in tecnico.HUMORES else 'neutro'
                    nome = tecnico.salvar(os.path.join(DATA, 'tecnico'), humor, dados)
                    return self.send(200, {'ok': True, 'nome': nome})
                if u.path == '/api/tecnico/apagar':
                    tecnico.apagar(os.path.join(DATA, 'tecnico'), body['nome'])
                    return self.send(200, {'ok': True})
                if u.path == '/api/tecnico/nova_carreira':
                    nome = (body.get('nome') or '').strip()[:40]
                    if nome:
                        CFG['tecnico_nome'] = nome
                        jsave(os.path.join(DATA, 'config.json'), CFG)
                        if A.state is not None:
                            A.state['cfg_tecnico'] = nome
                    chave = getattr(A, 'chave_tec', None)
                    st = A.state or {}
                    tecnico_carreira.zerar(DATA, chave, st.get('data'))
                    if chave and st:
                        c, _ = tecnico_carreira.registrar(DATA, chave, st, A.clube(), None)
                        st['prestigio_tecnico'] = c['prestigio']
                        A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/tecnico/nome':
                    CFG['tecnico_nome'] = (body.get('nome') or '').strip()[:40] or 'Técnico'
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    A.state['cfg_tecnico'] = CFG['tecnico_nome']
                    return self.send(200, {'ok': True})
                if u.path == '/api/ingame/atualizar':
                    A.atualizar_ingame(forcar=True)
                    return self.send(200, {'ok': True, 'ingame': (A.state or {}).get('ingame')})
                if u.path == '/api/tecnico/cena_zip':
                    import base64
                    dados = base64.b64decode(body['dados'].split(',', 1)[-1])
                    return self.send(200, {'ok': True, 'humores': cena.importar_zip(DATA, dados)})
                if u.path == '/api/marketing/responder':
                    if A.state is None:
                        return self.send(400, {'erro': 'O app ainda não leu o save da carreira.'})
                    try:
                        hoje = sim.s2d(A.state['data']) if A.state.get('data') else None
                        mu = mundo.Mundo(A.state, A.clube(), A.tid())
                        A.marketing().responder(body['id'], bool(body.get('aprovar')), mu, hoje)
                        A.sync_estudio(); A.persist()
                    except ValueError as e:
                        return self.send(400, {'erro': str(e)})
                    return self.send(200, {'ok': True})
                if u.path in ('/api/diretor/pedido', '/api/diretor/responder'):
                    car = A.career
                    if car is None or car.fin_off is None:
                        return self.send(400, {'erro': 'O app ainda não leu o save da carreira.'})
                    d = A.diretor()
                    try:
                        if u.path == '/api/diretor/pedido':
                            p = d.pedir(body['tipo'], int(body['valor']))
                            if body['tipo'] == 'aporte' and int(body.get('para_salario') or 0) > 0:
                                p['para_salario'] = int(body['para_salario'])   # 4.50: parte da verba vai para a folha
                        else:
                            p = d.responder(bool(body.get('aceitar')))
                        if p['status'] == 'aceito':
                            valor = (p.get('acordo') or {}).get('valor', p['valor'])
                            if p['tipo'] == 'mover':
                                novo = car.redistribuir(valor)
                                car.write(os.path.join(DATA, 'backups_save'), log, 'orçamento redistribuído')
                                A.save_mtime = car.mtime
                                A.state['dinheiro'] = car.money()
                                A.state.setdefault('redistrib', []).append({'data': A.state.get('data'), 'valor': valor, **novo})
                                A._mov_app('remanejamento transferências → salários' if valor > 0 else 'remanejamento salários → transferências',
                                           {'orc_transf': -valor, 'orc_salario': valor})
                                A.status['aviso'] = 'Remanejamento gravado no save. ' + A._vale_quando()
                            else:
                                deb = {'data': A.state.get('data'), 'valor': -valor, 'motivo': 'verba extra da diretoria',
                                       'status': 'pendente', 'origem': 'diretor'}
                                ps = min(int(p.get('para_salario') or 0), valor)
                                if ps > 0:
                                    deb['para_salario'] = ps
                                    deb['motivo'] = f"verba extra da diretoria ({sim.fmt_eur(ps)} para os salários)"
                                A.state.setdefault('debitos', []).append(deb)
                                A.aplicar_creditos()
                    except ValueError as e:
                        A.persist()
                        return self.send(400, {'erro': str(e)})
                    A.persist()
                    return self.send(200, {'ok': True, 'pedido': p})
                if u.path == '/api/dirigentes/nome':
                    ed = A.state.setdefault('dirigentes_editados', {})
                    nome = (body.get('nome') or '').strip()[:60]
                    if body.get('cargo') not in ('presidente', 'diretor'):
                        return self.send(400, {'erro': 'Cargo inválido.'})
                    if nome:
                        ed[body['cargo']] = nome
                    else:
                        ed.pop(body['cargo'], None)
                    A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/orcamento/redistribuir':
                    car = A.career
                    if car is None or car.fin_off is None:
                        return self.send(400, {'erro': 'O app ainda não leu o save da carreira.'})
                    valor = int(body['valor'])
                    try:
                        novo = car.redistribuir(valor)
                        car.write(os.path.join(DATA, 'backups_save'), log, 'orçamento redistribuído')
                    except (ValueError, RuntimeError) as e:
                        return self.send(400, {'erro': str(e)})
                    A.save_mtime = car.mtime
                    A.state['dinheiro'] = car.money()
                    A.state.setdefault('redistrib', []).append({'data': A.state.get('data'), 'valor': valor, **novo})
                    A._mov_app('remanejamento transferências → salários' if valor > 0 else 'remanejamento salários → transferências',
                               {'orc_transf': -valor, 'orc_salario': valor})
                    A.persist()
                    return self.send(200, {'ok': True, **novo})
                if u.path == '/api/empresa/remover_sem_imagem':
                    st = A.state
                    rem = st.setdefault('empresas_removidas', [])
                    vig = {c['empresa'] for c in st.get('contratos', []) if c['status'] in ('ativo', 'assinado')}
                    tirar = [n for n in A.logos.sem_imagem(list(st.get('empresas', {}))) if n not in vig]
                    for nome in tirar:
                        if nome not in rem:
                            rem.append(nome)
                        st['empresas'].pop(nome, None)
                        for o in st.get('ofertas', []):
                            if o.get('empresa') == nome and o['status'] in ('aberta', 'aguardando'):
                                o['status'] = 'cancelada'
                    A.persist()
                    return self.send(200, {'removidas': tirar, 'mantidas_por_contrato': sorted(
                        n for n in A.logos.sem_imagem(list(st.get('empresas', {}))) if n in vig)})
                if u.path in ('/api/empresa/remover', '/api/empresa/restaurar'):
                    st = A.state
                    nome = body['nome']
                    rem = st.setdefault('empresas_removidas', [])
                    if u.path.endswith('remover'):
                        if any(c['empresa'] == nome and c['status'] in ('ativo', 'assinado') for c in st.get('contratos', [])):
                            return self.send(400, {'erro': 'Essa empresa tem contrato vigente. Rescinda antes de remover.'})
                        if nome not in rem:
                            rem.append(nome)
                        st.get('empresas', {}).pop(nome, None)
                        for o in st.get('ofertas', []):
                            if o.get('empresa') == nome and o['status'] in ('aberta', 'aguardando'):
                                o['status'] = 'cancelada'
                    else:
                        if nome in rem:
                            rem.remove(nome)
                        A.engine.sync_empresas([(nome, '')])
                    A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/reportagem':
                    st = A.state or {}
                    linhas = (st.get('tabela') or {}).get('linhas') or []
                    meu = next((l for l in linhas if l.get('id') == A.tid()), None)
                    ctx = {'clube': A.clube(), 'tecnico': CFG.get('tecnico_nome') or 'Técnico',
                           'pos': meu['pos'] if meu else None, 'torcida': (st.get('mundo') or {}).get('torcida', 50),
                           'jogador': (st.get('elenco_nomes') or ['o camisa 10'])[0]}
                    return self.send(200, imprensa.reportagem(body.get('noticia') or {}, ctx))
                if u.path == '/api/rede/postar':
                    mu = mundo.Mundo(A.state, A.clube(), A.tid())
                    ctx = mu.contexto_tecnico()
                    i = int(body['i'])
                    n_ctx = len(mundo.POSTS_TECNICO[ctx])
                    bom = mu.post_tecnico(ctx if i < n_ctx else 'geral', i if i < n_ctx else i - n_ctx,
                                          A.state.get('data') or '2026-01-01')
                    A.persist()
                    return self.send(200, {'ok': True, 'bom': bom})
                if u.path == '/api/coletiva/responder':
                    mu = mundo.Mundo(A.state, A.clube(), A.tid())
                    tom = gestao.Gestao(A.state, A.clube(), A.tid()).responder(
                        body['id'], int(body['pergunta']), int(body['resposta']), mu)
                    A.persist()
                    return self.send(200, {'ok': True, 'tom': tom})
                if u.path == '/api/diretoria/sondagem':
                    mu = mundo.Mundo(A.state, A.clube(), A.tid())
                    diretoria.responder_sondagem(A.state, eng, mu, bool(body.get('aceitar')))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/diretoria/continuar':
                    diretoria.continuar(A.state, mundo.Mundo(A.state, A.clube(), A.tid()))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/diretoria/demissao_ativa':
                    diretoria._e(A.state)['demissao_ativa'] = bool(body.get('ativo'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/estrutura/investir':
                    if not A.state.get('data'):
                        raise ValueError('O app ainda não leu a data da carreira.')
                    o = estrutura.investir(A.state, body.get('depto'), sim.s2d(A.state['data']))
                    A.aplicar_creditos(); A.persist()
                    return self.send(200, {'ok': True, 'obra': o})
                if u.path == '/api/medico/tratar':
                    medico.tratar(A.state, body.get('id'), sim.s2d(A.state['data']))
                    A.aplicar_creditos(); A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/gramado/investir':
                    if not A.state.get('data'):
                        raise ValueError('O app ainda não leu a data da carreira.')
                    r_ = estrutura.investir_gramado(A.state, body.get('acao'), sim.s2d(A.state['data']))
                    A.aplicar_creditos(); A.persist()
                    threading.Thread(target=A.atualizar_ingame, kwargs={'forcar': True}, daemon=True).start()
                    return self.send(200, {'ok': True, **{k: r_[k] for k in ('nome', 'custo')}})
                if u.path == '/api/empresa/global':
                    e_ = eng.s['empresas'].get(body.get('nome'))
                    if not e_:
                        raise ValueError('Empresa não encontrada.')
                    e_['global'] = bool(body.get('global'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/vestiario/capitao':
                    vestiario.definir_capitao(A.state, body.get('nome') or None, A.state.get('data'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/rivais':
                    A.state.setdefault('gestao', {})['rivais_manual'] = [int(x) for x in body.get('ids') or []]
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/escalacao/capitao':
                    sg = A.capitao_sugestao()
                    if not sg:
                        return self.send(400, {'erro': 'Não há troca de capitão a fazer.'})
                    A.bola_parada_salvar({'capitao': sg['vaga']})
                    vestiario.definir_capitao(A.state, sg['novo'], A.state.get('data'))
                    gestao.moral_ajuste(A.state, sg['novo'], 1, A.state.get('data'), 'ganhou a braçadeira', 21)
                    if sg.get('atual'):
                        gestao.moral_ajuste(A.state, sg['atual'], -1, A.state.get('data'), 'perdeu a braçadeira', 21)
                    A.persist(); return self.send(200, {'ok': True, 'capitao': sg['novo']})
                if u.path == '/api/escalacao/bola':
                    A.bola_parada_salvar({k: v for k, v in (body.get('valores') or {}).items() if v is not None})
                    cap = (A.escalacao or {}).get('bola', {}).get('capitao')
                    if cap is not None:
                        vestiario.definir_capitao(A.state, A._nome(A.escalacao['vagas'][cap]), A.state.get('data'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/tribunal/defesa':
                    pr = tribunal.julgar(A.state, body.get('id'), body.get('estrategia'), A.state.get('proximos') or [],
                                         A.state.get('data'))
                    A._msg_app('Departamento jurídico', f"Julgamento: {pr['jogador']}", f"{pr['jogador']}: {pr['resultado']}.")
                    if pr.get('custo'):
                        A.aplicar_creditos()
                    A.persist(); return self.send(200, {'ok': True, 'processo': pr})
                if u.path == '/api/medico/recuperacao':
                    if not A.state or not A.state.get('data'):
                        raise ValueError('O app ainda não leu o save.')
                    medico.contratar_recuperacao(A.state, body.get('nivel', 0), sim.s2d(A.state['data']))
                    A.aplicar_creditos()
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/dm/no_jogo':
                    with LOCK:
                        A.lesao_no_jogo(body.get('id'))
                        A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/sistema/memoria':
                    if not CFG.get('pasta_jogo'):
                        return self.send(400, {'erro': 'Pasta do jogo não configurada.'})
                    jogovivo.pedir_copia(CFG['pasta_jogo'])
                    return self.send(200, {'ok': True})
                if u.path == '/api/dm/lesao_teste':
                    with LOCK:
                        A.lesao_teste(body.get('jogador'), body.get('dias'))
                        A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/dm/cancelar':
                    ev_ = A.state.setdefault('gestao', {}).setdefault('eventos', [])
                    alvo = next((e for e in ev_ if e.get('id') == body.get('id') and str(e.get('id', '')).startswith('fad')), None)
                    if not alvo:
                        return self.send(400, {'erro': 'Só dá para cancelar lesão por desgaste criada pelo app.'})
                    ev_.remove(alvo)
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/card/teste':     # 4.47: mostra um card de exemplo por cima do PES
                    tit = ((A.escalacao_view() or {}).get('titulares') or [])
                    j = next((x for x in tit if x.get('pos') != 'GL'), None) or {}
                    lado = 'dir' if body.get('lado') == 'dir' else 'esq'
                    A._card_escrever({'pid': j.get('id'), 'nome': j.get('nome') or 'Jogador', 'energia': 48,
                                      'texto': 'Energia 48%: perdendo o fôlego, pense na troca. (teste)', 'lado': lado})
                    return self.send(200, {'ok': True, 'aberto': bool(janela_pes._janela(*janela_pes._api())) if os.name == 'nt' else False})
                if u.path == '/api/planos':
                    P = A.state.setdefault('planos_salvos', [])
                    if body.get('acao') == 'apagar':
                        P[:] = [x for x in P if x['nome'] != body.get('nome')]
                    else:
                        nome = str(body.get('nome') or '').strip()[:40]
                        if not nome or len(body.get('ids') or []) < 11 or len(body.get('formacao') or []) != 11:
                            return self.send(400, {'erro': 'Dê um nome e monte o time antes de salvar.'})
                        P[:] = [x for x in P if x['nome'] != nome] + [{'nome': nome, 'ids': [int(i) if i else None for i in body['ids'][:23]],
                                'formacao': body['formacao'], 'rotulo': str(body.get('rotulo') or '')[:20],
                                'criado': A.state.get('data')}]
                        del P[:-12]
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/conselho/meta':
                    conselho.escolher(A.state, body.get('meta'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/museu/aposentar':
                    museu.aposentar(A.state, int(body.get('numero')), str(body.get('nome') or '')[:60])
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/olheiros':
                    res_ = olheiros.buscar(A.pool_mercado(), body.get('missao'), A.tid(), body.get('pos') or None)
                    return self.send(200, {'lista': res_})
                if u.path == '/api/logistica':
                    md = A.state.get('matchday') or {}
                    prox, L = md.get('proximo'), md.get('logistica') or {}
                    tipo = body.get('tipo')
                    if not prox or not L.get('fora') or tipo not in (L.get('opcoes') or {}):
                        return self.send(400, {'erro': 'Só para o próximo jogo fora de casa.'})
                    lg = A.state.setdefault('logistica', {})
                    ant = lg.get(prox['data'])
                    if ant != tipo:
                        km = L.get('km') or 0
                        valor = fadiga.custo_logistica(km, tipo) - (fadiga.custo_logistica(km, ant) if ant else 0)
                        lg[prox['data']] = tipo
                        A.state.setdefault('debitos', []).append({'data': A.state.get('data'), 'valor': valor, 'status': 'pendente',
                                                                  'motivo': f"viagem: {fadiga.LOGISTICA[tipo]['nome'].lower()}", 'origem': 'logistica'})
                        if tipo == 'aclimatacao':
                            gestao.moral_ajuste(A.state, '*', -1, A.state.get('data'), 'semana fora para aclimatação', 7)
                        A.aplicar_creditos(); A.matchday_atualizar()
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/piloto':
                    piloto.configurar(A.state, body)
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/socios/campanha':
                    c = bilheteria.campanha(A.state, body.get('tipo'), A.state.get('data'))
                    A.aplicar_creditos(); A.persist()
                    return self.send(200, {'ok': True, 'campanha': c})
                if u.path == '/api/bilheteria':
                    md = A.state.get('matchday') or {}
                    prox = md.get('proximo')
                    if not prox or int(prox['m']) != int(A.tid()):
                        return self.send(400, {'erro': 'Só para o próximo jogo em casa.'})
                    bilheteria.escolher(A.state, prox['data'], body.get('faixa'))
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/fadiga/forca':
                    CFG['forca_no_jogo'] = bool(body.get('ligado'))
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    A.matchday_atualizar(); A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/dossie/carta':
                    d = getattr(A, 'dossie', None)
                    if not d or body.get('carta') not in dossie.CARTAS:
                        return self.send(400, {'erro': 'Sem próximo adversário ou carta inválida.'})
                    D = A.state.setdefault('dossie', {}).setdefault('cartas_escolhidas', [])
                    D[:] = [c for c in D if c['data'] != d['data']] + [{'data': d['data'], 'carta': body['carta'], 'adv': d['adv']}]
                    del D[:-20]
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/sistema/restaurar':
                    A.restaurar_backup(body.get('id'))
                    return self.send(200, {'ok': True})
                if u.path == '/api/sistema/backup':
                    threading.Thread(target=fazer_backup_jogo, daemon=True).start()
                    return self.send(200, {'ok': True})
                if u.path == '/api/sistema/pes_sem_borda_admin':
                    CFG['pes_sem_borda'] = True
                    CFG['pes_sem_borda_admin'] = True
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    return self.send(200, {'ok': janela_pes.iniciar_ajudante(DATA)})
                if u.path == '/api/sistema/pes_sem_borda':
                    CFG['pes_sem_borda'] = bool(body.get('ativo'))
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    r = janela_pes.tirar_borda() if CFG['pes_sem_borda'] else {'ok': True}
                    return self.send(200, {**r, 'ligado': CFG['pes_sem_borda']})
                if u.path == '/api/sistema/slot_teste':
                    A.criar_slot_teste(body.get('destino'))
                    return self.send(200, {'ok': True})
                if u.path == '/api/sistema/slot_principal':
                    A.voltar_slot_principal()
                    return self.send(200, {'ok': True})
                if u.path == '/api/sistema/confirmar':
                    tipo = body.get('tipo')
                    if tipo not in ('bola_parada', 'lesao_jogo', 'transferencia', 'rescisao', 'lista_venda'):
                        raise ValueError('Tipo de gravação desconhecido.')
                    conf = CFG.setdefault('gravacoes_confirmadas', [])
                    if body.get('ok', True) and tipo not in conf:
                        conf.append(tipo)
                    if not body.get('ok', True) and tipo in conf:
                        conf.remove(tipo)
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    return self.send(200, {'ok': True})
                if u.path == '/api/escalacao':
                    mudou = A.escalacao_salvar(body.get('ordem') or [])
                    A.persist(); return self.send(200, {'ok': True, 'mudou': mudou})
                if u.path == '/api/escalacao/formacao':
                    A.formacao_salvar(body.get('vagas') or [], body.get('ordem') or [])
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/escalacao/auto':
                    CFG['escalacao_auto'] = bool(body.get('auto'))
                    jsave(os.path.join(DATA, 'config.json'), CFG)
                    if CFG['escalacao_auto'] and A.career is not None:
                        A.escalacao_processar(A.career)
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/prancheta':
                    g = gestao.Gestao(A.state, A.clube(), A.tid())
                    pos = {str(k): [round(float(v[0]), 1), round(float(v[1]), 1)] for k, v in (body.get('pos') or {}).items()}
                    g.g['prancheta'] = pos
                    A.persist()
                    return self.send(200, {'ok': True})
                if u.path == '/api/mensagens/lidas':
                    for m in A.state['mensagens']:
                        m['lida'] = True
                    A.persist(); return self.send(200, {'ok': True})
                if u.path == '/api/kits/testar':
                    # grava só o uniforme escolhido com os contratos ativos + assinados, para conferir no jogo
                    fam = body.get('familia') or next(iter(kits.FAMILIAS))
                    variant, fname, _ = next(v for v in kits.VARIANTS if v[2] == fam)
                    cs = json.loads(json.dumps([c for c in A.state.get('contratos', []) if c['status'] in ('ativo', 'assinado')]))
                    if body.get('cand'):
                        cand = body['cand']
                        cs = [c for c in cs if c['slot'] != cand['slot']] + [cand]
                    img = kits.compose(APP_DIR, variant, fname, fam, cs, A.logos.load)
                    from core import ftex
                    ftex.write(img, kits.base_path(APP_DIR, variant, fname),
                               os.path.join(A.time['pasta'], variant, fname + '.ftex'))
                    A.state['kits_aplicados'] = 'teste'
                    A.persist()
                    return self.send(200, {'ok': True, 'uniforme': variant})
                if u.path == '/api/kits/aplicar':
                    A.aplicar_kits(); return self.send(200, {'ok': True})
                if u.path == '/api/contrato/rescindir':
                    multa = eng.rescindir(body['id'])
                    A.aplicar_creditos(); A.mundo_processar(); A.persist()
                    return self.send(200, {'ok': True, 'multa': multa})
                if u.path == '/api/empresa':
                    e = A.state['empresas'].get(body.get('nome'))
                    if not e:
                        raise ValueError('Essa empresa não está na lista.')
                    if body.get('porte') in sim.PORTE_FATOR:
                        e['porte'] = body['porte']
                    A.persist(); return self.send(200, {'ok': True})
            return self.send(404, {'erro': 'não encontrado'})
        except ValueError as e:
            return self.send(400, {'erro': str(e)})
        except Exception as e:
            log(traceback.format_exc())
            return self.send(500, {'erro': str(e)})


def _versao():
    try:
        return open(os.path.join(APP_DIR, 'versao.txt'), encoding='utf-8').read().strip()
    except OSError:
        return '0'


VERSAO = _versao()
REPO = 'yannespza/Carreira-PES21'
RAMO = 'ultimate'   # 5.0: a versão do GOGOSZ Ultimate atualiza só por este ramo (a 4.x fica na main)
ARQUIVOS_CODIGO = ('app.py', 'versao.txt', 'Abrir App.bat', 'Instalar.bat', 'Ler nomes dos jogadores.bat', 'LEIA-ME.txt', 'core/', 'web/', 'recursos/')


def _vtuple(v):
    try:
        return tuple(int(x) for x in v.split('.'))
    except ValueError:
        return (0,)


def _ultimo_commit():
    """Pergunta ao GitHub qual é o commit mais novo (sem o cache de alguns minutos dos arquivos 'raw').
    A API do GitHub só aceita 60 perguntas por hora de cada internet (04/12: o limite acabou e o app não atualizava);
    se ela recusar, devolve None e quem chamou usa o caminho sem a API."""
    import urllib.request
    req = urllib.request.Request(f'https://api.github.com/repos/{REPO}/commits/{RAMO}',
                                 headers={'Accept': 'application/vnd.github.sha', 'User-Agent': 'CarreiraPES21'})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.read().decode().strip()
    except Exception as e:
        log('GitHub (API) não respondeu, usando o caminho sem a API:', e)
        return None


_ATU_CACHE = {'t': 0, 'r': None}


def checar_atualizacao(forcar=False):
    """4.48.1: a resposta fica guardada 15 min (todas as telas abertas, PC e celular, usam a mesma) e, sem a API,
    lê o versao.txt direto da página do GitHub."""
    import urllib.request
    if not forcar and _ATU_CACHE['r'] and time.time() - _ATU_CACHE['t'] < 900:
        r = dict(_ATU_CACHE['r'])
        r.update(atual=VERSAO, tem=_vtuple(r['nova']) > _vtuple(VERSAO))
        return r
    sha = _ultimo_commit()
    url = (f'https://raw.githubusercontent.com/{REPO}/{sha}/versao.txt' if sha else
           f'https://raw.githubusercontent.com/{REPO}/{RAMO}/versao.txt?t={int(time.time())}')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'CarreiraPES21'}), timeout=8) as r:
        nova = r.read().decode().strip()
    res = {'atual': VERSAO, 'nova': nova, 'tem': _vtuple(nova) > _vtuple(VERSAO), 'sha': sha}
    _ATU_CACHE.update(t=time.time(), r=res)
    return res


def atualizar():
    """Baixa a versão nova do GitHub, guarda a atual em data/versoes e troca só os arquivos de código."""
    import urllib.request, zipfile, shutil
    sha = _ultimo_commit()
    url = f'https://github.com/{REPO}/archive/' + (f'{sha}.zip' if sha else f'refs/heads/{RAMO}.zip')
    with urllib.request.urlopen(url, timeout=60) as r:
        blob = r.read()
    z = zipfile.ZipFile(io.BytesIO(blob))
    raiz = z.namelist()[0].split('/')[0] + '/'
    bk = os.path.join(DATA, 'versoes', VERSAO)
    os.makedirs(bk, exist_ok=True)
    n = 0
    for nome in z.namelist():
        rel = nome[len(raiz):]
        if not rel or rel.endswith('/') or not rel.startswith(ARQUIVOS_CODIGO):
            continue
        dst = os.path.join(APP_DIR, *rel.split('/'))
        if os.path.exists(dst):
            os.makedirs(os.path.dirname(os.path.join(bk, rel)), exist_ok=True)
            shutil.copy2(dst, os.path.join(bk, rel))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, 'wb') as f:
            f.write(z.read(nome))
        n += 1
    # código que saiu do projeto (ex.: core/ia.py): sai do PC também (guardado no backup da versão)
    novos = {nome[len(raiz):] for nome in z.namelist()}
    pasta_core = os.path.join(APP_DIR, 'core')
    for arq in os.listdir(pasta_core) if os.path.isdir(pasta_core) else []:
        rel = 'core/' + arq
        if arq.endswith('.py') and rel not in novos:
            os.makedirs(os.path.join(bk, 'core'), exist_ok=True)
            try:
                shutil.move(os.path.join(pasta_core, arq), os.path.join(bk, rel))
                log('arquivo antigo removido:', rel)
            except OSError:
                pass
    # guarda só as 5 versões anteriores mais recentes
    try:
        pv = os.path.join(DATA, 'versoes')
        vs = sorted(os.listdir(pv), key=lambda v: os.path.getmtime(os.path.join(pv, v)))
        for v in vs[:-5]:
            shutil.rmtree(os.path.join(pv, v), ignore_errors=True)
    except OSError:
        pass
    log('atualizado do GitHub:', n, 'arquivos; versão anterior guardada em', bk)
    return n


def codigo_celular():
    """Código de 6 números para o celular entrar (fácil de digitar)."""
    import secrets
    return f'{secrets.randbelow(10 ** 6):06d}'


PAGINA_CODIGO = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Carreira PES 21</title>
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#050A07;color:#ECF5EE;
font-family:system-ui,sans-serif;text-align:center;padding:24px;box-sizing:border-box}h1{color:#8CFF2E;font-size:26px;margin:0 0 10px}
p{color:#8EA394;font-size:15px;line-height:1.4}input{font-size:30px;letter-spacing:8px;text-align:center;width:220px;padding:10px;
border-radius:12px;border:1px solid #2a3a2e;background:#0B1510;color:#ECF5EE;margin:14px 0}button{background:#8CFF2E;color:#071300;
border:0;border-radius:12px;padding:14px 28px;font-weight:700;font-size:16px}.e{color:#ff6b6b}</style></head>
<body><form onsubmit="location.href='/?k='+encodeURIComponent(this.k.value.trim());return false"><h1>Carreira PES 21</h1>
<p>Digite o código que aparece no PC em<br><b>App de Carreira &gt; Sistema &gt; Celular</b>.</p>
<input name="k" inputmode="numeric" autocomplete="off" placeholder="000000" autofocus><p class="e">__ERRO__</p>
<button>Entrar</button><p style="font-size:13px">Só precisa fazer isso uma vez neste celular.</p></form></body></html>'''


def ip_da_rede():
    import socket
    try:
        so = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        so.connect(('10.255.255.255', 1))          # não envia nada: só descobre a placa de rede usada
        ip = so.getsockname()[0]
        so.close()
        return ip
    except OSError:
        return None


def celular_info():
    srv = getattr(A, 'server', None)
    escutando = bool(srv and srv.server_address[0] == '0.0.0.0')
    ip = ip_da_rede()
    url = f"http://{ip}:{PORT}/?k={CFG.get('celular_token')}" if ip and CFG.get('celular_token') else None
    return {'ativo': bool(CFG.get('celular')), 'escutando': escutando, 'url': url if escutando else None, 'ip': ip,
            'codigo': CFG.get('celular_token') if escutando else None, 'endereco': f'{ip}:{PORT}' if ip else None}


_BACKUP = {'rodando': False}


def fazer_backup_jogo():
    """Cópia de tudo que o app precisa (app, saves e o que ele pôs na pasta do jogo) numa pasta nova do mesmo disco."""
    if _BACKUP['rodando']:
        return
    _BACKUP['rodando'] = True
    try:
        pasta_saves = CFG.get('pasta_saves') or (os.path.dirname(A.save_path) if getattr(A, 'save_path', None) else None)
        r = backup_jogo.fazer(APP_DIR, DATA, CFG.get('pasta_jogo'), pasta_saves, CFG, log)
        CFG['backup_ultimate'] = r
        jsave(os.path.join(DATA, 'config.json'), CFG)
    except Exception:
        log(traceback.format_exc())
    finally:
        _BACKUP['rodando'] = False


def reiniciar():
    subprocess.Popen([sys.executable, os.path.join(APP_DIR, 'app.py'), '--reiniciar'], cwd=APP_DIR)
    threading.Timer(0.3, lambda: os._exit(0)).start()


def abrir_janela(url):
    """Abre o app numa janela própria (modo aplicativo do Edge/Chrome); se não achar, usa o navegador."""
    cands = [os.path.expandvars(p) for p in (
        r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe',
        r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe',
        r'%ProgramFiles%\Google\Chrome\Application\chrome.exe',
        r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe',
        r'%LocalAppData%\Google\Chrome\Application\chrome.exe')]
    perfil = os.path.join(DATA, 'janela')
    for exe in cands:
        if os.path.exists(exe):
            try:
                subprocess.Popen([exe, f'--app={url}', '--window-size=1440,900', f'--user-data-dir={perfil}',
                                  '--no-first-run', '--no-default-browser-check'])
                return
            except OSError:
                pass
    webbrowser.open(url)


def ja_aberto(url):
    import urllib.request
    try:
        urllib.request.urlopen(url + 'api/versao', timeout=1)
        return True
    except Exception:
        return False


def main():
    os.makedirs(DATA, exist_ok=True)
    tec = os.path.join(DATA, 'tecnico')
    if not os.path.isdir(tec):
        os.makedirs(tec, exist_ok=True)
        open(os.path.join(tec, 'LEIA-ME.txt'), 'w', encoding='utf-8').write(
            'Coloque aqui fotos do seu rosto em PNG com estes nomes:\n'
            '  feliz.png    - depois de vitória ou resposta animada na coletiva\n'
            '  neutro.png   - empate ou resposta comedida\n'
            '  irritado.png - derrota ou resposta dura\n'
            'O app mostra a expressão certa na sala de imprensa.\n')
    url = f'http://127.0.0.1:{PORT}/'
    if '--reiniciar' in sys.argv:     # depois de atualizar: espera a versão antiga liberar a porta
        for _ in range(40):
            if not ja_aberto(url):
                break
            time.sleep(0.25)
    elif ja_aberto(url):          # o app já está rodando: só abre a janela de novo
        if '--sem-navegador' not in sys.argv:
            abrir_janela(url)
        return
    log('App iniciado, versão', VERSAO)
    try:
        savedata.limpar_backups(os.path.join(DATA, 'backups_save'))
    except Exception:
        log(traceback.format_exc())
    # a pasta de logos é lida pela verificação automática logo em seguida (num PC novo isso leva um tempo,
    # e a janela do app não precisa esperar)
    threading.Thread(target=watcher, daemon=True).start()
    threading.Thread(target=logos_watcher, daemon=True).start()
    threading.Thread(target=copia_watcher, daemon=True).start()
    threading.Thread(target=janela_pes.vigiar, args=(CFG, log), daemon=True).start()
    janela_pes.preparar(DATA)
    if not CFG.get('backup_ultimate'):
        threading.Thread(target=lambda: (time.sleep(25), fazer_backup_jogo()), daemon=True).start()   # 4.36: uma vez
    try:
        A.card_processo()                     # 4.47: card do auxiliar por cima do PES
    except Exception:
        log(traceback.format_exc())
    if os.name == 'nt' and CFG.get('pes_sem_borda') and CFG.get('pes_sem_borda_admin'):
        try:
            janela_pes.iniciar_ajudante(DATA)
        except Exception:
            log(traceback.format_exc())
    class Servidor(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # conexões que a janela do app fecha no meio não são erro; o resto vai para o log
            exc = sys.exc_info()[1]
            if isinstance(exc, (ConnectionError, OSError)):
                return
            log(traceback.format_exc())

    if CFG.get('celular') and len(str(CFG.get('celular_token') or '')) != 6:
        CFG['celular_token'] = codigo_celular()          # 4.31.1: código curto de 6 números
        jsave(os.path.join(DATA, 'config.json'), CFG)
    host = '0.0.0.0' if CFG.get('celular') and CFG.get('celular_token') else '127.0.0.1'
    try:
        srv = Servidor((host, PORT), H)
    except OSError:
        srv = Servidor(('127.0.0.1', PORT), H)
    A.server = srv
    print('\n  App de Carreira rodando em', url, '\n')
    # 4.17.2: a porta mudou (8765 → 8775). A janela aberta antes da atualização recarrega no endereço antigo, que
    # não responde mais: na primeira vez com a porta nova o app abre uma janela nova (feche a antiga).
    porta_arq = os.path.join(DATA, 'porta.txt')
    try:
        porta_antes = open(porta_arq, encoding='utf-8').read().strip()
    except OSError:
        porta_antes = ''
    try:
        with open(porta_arq, 'w', encoding='utf-8') as f:
            f.write(str(PORT))
    except OSError:
        pass
    mudou_porta = porta_antes != str(PORT)
    if '--sem-navegador' not in sys.argv and ('--reiniciar' not in sys.argv or mudou_porta):
        threading.Timer(0.8, lambda: abrir_janela(url)).start()
    srv.serve_forever()


if __name__ == '__main__':
    main()
