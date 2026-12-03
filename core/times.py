"""Cada carreira pode ser com um clube diferente: acha o clube do save, os uniformes dele no kitserver,
prepara bases limpas (sem patrocínio) e aprende onde ficam os patrocínios no molde do uniforme."""
import os, re, json, copy, shutil, unicodedata, threading, traceback
from PIL import Image
from . import ftex, detector, kits, limpeza

VERSAO_LIMPEZA = 2       # detecção nova: times preparados com a versão antiga são refeitos

# posições calibradas no jogo (molde GUITAKITMAKER, conferido no Palmeiras) – usadas quando o uniforme
# do clube não tem patrocínio naquela posição para servir de referência
PADRAO = copy.deepcopy(kits.SLOTS)
ORDEM_PADRAO = list(kits.SLOT_ORDER)
VARIANTES_PALMEIRAS = [v for v in kits.VARIANTS if not v[0].startswith('g')]   # goleiro entra por _goleiro_palmeiras
FAMILIAS_PALMEIRAS = {k: v for k, v in kits.FAMILIAS.items() if not kits.e_goleiro(k)}

# posições extras que o app passa a vender quando o uniforme original do clube tinha patrocínio nelas
EXTRAS = {
    'acima_peito': 'frente', 'gola': 'frente', 'laterais_frente': 'frente',
    'costas_baixo': 'costas', 'costas_laterais': 'costas',
}
ORDEM_TODAS = ['peito', 'acima_peito', 'barra', 'gola', 'laterais_frente', 'mangas', 'costas', 'costas_baixo',
               'costas_laterais', 'calcao', 'calcao_tras']
# tamanho máximo dos logos nas posições pequenas (a caixa achada pode juntar detalhes vizinhos)
LIMITE = {'acima_peito': (120, 55), 'gola': (110, 70)}
# índice da área de busca do detector -> índice do lugar calibrado (as mangas estão em outra ordem)
MAPA_LUGAR = {'mangas': {0: 1, 1: 0, 2: 3, 3: 2}}


def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Z0-9]', '', s.upper())


def ler_map(pasta_jogo):
    mapa = {}
    p = os.path.join(pasta_jogo, 'GOGOSZ', 'kitserver', 'map.txt')
    try:
        for line in open(p, encoding='utf-8-sig', errors='replace'):
            m = re.match(r'\s*(\d+)\s*,\s*"([^"]+)"', line)
            if m:
                mapa[int(m.group(1))] = m.group(2)
    except OSError:
        pass
    return mapa


def candidatos(nome_clube, mapa):
    """Times do map.txt com o mesmo nome do clube do save (o Brasil vem primeiro)."""
    alvo = norm(nome_clube)
    if not alvo:
        return []
    exatos, parecidos = [], []
    for tid, path in mapa.items():
        n = norm(path.replace('/', '\\').split('\\')[-1])
        if n == alvo:
            exatos.append(tid)
        elif len(alvo) >= 4 and (n.startswith(alvo) or alvo.startswith(n)) and len(n) >= 4:
            parecidos.append(tid)
    br = lambda t: (0 if 'BRASIL' in norm(mapa[t].split('\\')[0]) else 1, t)
    return sorted(exatos, key=br) + sorted(parecidos, key=br)


def nome_curto(mapa, tid):
    return (mapa.get(tid) or f'Time {tid}').replace('/', '\\').split('\\')[-1]


def pasta_kits(pasta_jogo, mapa, tid):
    return os.path.join(pasta_jogo, 'GOGOSZ', 'kitserver', *mapa.get(tid, '').replace('/', '\\').split('\\'))


def listar_variantes(pasta):
    """Pastas p1, p1x1, ... de cada uniforme de linha e o arquivo principal da textura de cada uma."""
    out = []
    try:
        nomes = os.listdir(pasta)
    except OSError:
        return out
    for v in nomes:
        m = re.fullmatch(r'([pg])(\d+)(x\d+)?', v.lower())
        if not m or not os.path.isdir(os.path.join(pasta, v)):
            continue
        # textura principal: u0136p1.ftex (às vezes u0136p1x3.ftex; no goleiro u0136g1.ftex, às vezes com o
        # número de outra pasta); _back, _leg e _name ficam de fora
        arqs = sorted(f for f in os.listdir(os.path.join(pasta, v)) if re.fullmatch(r'u\d+[pg]\d+(x\d+)?\.ftex', f.lower()))
        if not arqs:
            continue
        out.append((v, arqs[0][:-5], m.group(1) + m.group(2)))
    chave = lambda x: (x[0][0] == 'g', int(re.findall(r'\d+', x[0])[0]), len(x[0]), x[0])
    return sorted(out, key=chave)


class Times:
    """Guarda a configuração de cada clube em data/times/<id>/time.json."""

    def __init__(self, data_dir, cfg, log=print):
        self.data = data_dir
        self.cfg = cfg
        self.log = log
        self.mapa = ler_map(cfg.get('pasta_jogo', ''))
        self.prep = {}          # id -> progresso da preparação

    def dir(self, tid):
        return os.path.join(self.data, 'times', str(tid))

    def carregar(self, tid):
        p = os.path.join(self.dir(tid), 'time.json')
        try:
            t = json.load(open(p, encoding='utf-8'))
        except Exception:
            t = None
        if t is not None:
            if not t.get('legado') and os.path.normcase(os.path.normpath(t.get('base_dir') or '')) == \
                    os.path.normcase(os.path.normpath(os.path.join(self.data, 'kits_base'))):
                t['legado'] = True          # Palmeiras limpo à mão nas versões antigas: nunca refaz
                t['preparado'] = True
                self.salvar(t)
            if t.get('legado') and t.get('id') == 137:
                self._goleiro_palmeiras(t)
                # trás das mangas: dentro do painel da manga e girado para ler de quem olha por trás (03/12/2026)
                lug = ((t.get('slots') or {}).get('mangas') or {}).get('lugares') or []
                mudou = False
                for i, l in enumerate(lug):
                    if list(l[:2]) in ([651, 780], [651, 890], [651, 885]) and list(l) != list(kits.MANGA_TRAS_DIR):
                        lug[i] = list(kits.MANGA_TRAS_DIR)
                        mudou = True
                    elif list(l[:2]) in ([1394, 890], [1394, 885]) and list(l) != list(kits.MANGA_TRAS_ESQ):
                        lug[i] = list(kits.MANGA_TRAS_ESQ)
                        mudou = True
                if mudou:
                    self.salvar(t)
            if not t.get('legado') and t.get('versao_limpeza') != VERSAO_LIMPEZA:
                # preparado com a limpeza antiga: refaz detecção e limpeza (os originais guardados continuam)
                t['deteccao'] = {}
                t['preparado'] = False
                t['versao_limpeza'] = VERSAO_LIMPEZA
                self.salvar(t)
            return t
        if tid == 137 and os.path.isdir(os.path.join(self.data, 'kits_base', 'p1')):
            # o Palmeiras já foi preparado à mão nas versões anteriores
            t = {'id': 137, 'nome': 'Palmeiras', 'pasta': self.cfg.get('pasta_kits') or pasta_kits(
                     self.cfg.get('pasta_jogo', ''), self.mapa, 137),
                 'base_dir': os.path.join(self.data, 'kits_base'), 'variantes': VARIANTES_PALMEIRAS,
                 'familias': FAMILIAS_PALMEIRAS, 'slots': PADRAO, 'ordem': ORDEM_PADRAO, 'preparado': True,
                 'atratividade_base': self.cfg.get('atratividade_base', 68), 'deteccao': {}, 'legado': True}
            self._goleiro_palmeiras(t)
            self.salvar(t)
            return t
        return None

    def _goleiro_palmeiras(self, t):
        """Uniformes de goleiro do Palmeiras: bases limpas vêm prontas com o app (recursos/kits_goleiro/137).
        Copia as bases, guarda os originais do jogo e põe as variações g1/g2/g3 no time."""
        if any(v[0].startswith('g') for v in t['variantes']):
            return
        rec = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'recursos', 'kits_goleiro', '137')
        novos = []
        for variant, fname, fam in kits.GOLEIRO_PALMEIRAS:
            src = os.path.join(rec, variant, fname + '.ftex')
            jogo = os.path.join(t.get('pasta') or '', variant, fname + '.ftex')
            if not (os.path.isfile(src) and os.path.isfile(jogo)):
                continue
            try:
                dst = os.path.join(t['base_dir'], variant, fname + '.ftex')
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                bk = os.path.join(self.dir(t['id']), 'originais', variant, fname + '.ftex')
                if not os.path.exists(bk):
                    os.makedirs(os.path.dirname(bk), exist_ok=True)
                    shutil.copy2(jogo, bk)
            except OSError as e:
                self.log(f'uniforme de goleiro {variant} não foi preparado: {e}')
                continue
            novos.append([variant, fname, fam])
        if novos:
            t['variantes'] = [list(v) for v in t['variantes']] + novos
            t['familias'] = dict(t['familias'])
            for _, _, fam in novos:
                t['familias'][fam] = kits.FAMILIAS.get(fam) or FAMILIAS_PALMEIRAS.get(fam) or fam
            self.salvar(t)
            self.log(f'uniformes de goleiro do Palmeiras prontos: {", ".join(v[0] for v in novos)}')

    def salvar(self, t):
        os.makedirs(self.dir(t['id']), exist_ok=True)
        p = os.path.join(self.dir(t['id']), 'time.json')
        json.dump(t, open(p + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(p + '.tmp', p)

    def novo(self, tid):
        pasta = pasta_kits(self.cfg.get('pasta_jogo', ''), self.mapa, tid)
        vs = listar_variantes(pasta)
        fams = {}
        for _, _, f in vs:
            fams.setdefault(f, f'Goleiro {f[1:]}' if f.startswith('g') else f'Uniforme {f[1:]}')
        t = {'id': tid, 'nome': nome_curto(self.mapa, tid), 'pasta': pasta,
             'base_dir': os.path.join(self.dir(tid), 'kits_base'), 'variantes': [list(v) for v in vs],
             'familias': fams, 'slots': copy.deepcopy(PADRAO), 'ordem': list(ORDEM_PADRAO), 'preparado': False,
             'atratividade_base': 55, 'deteccao': {}, 'versao_limpeza': VERSAO_LIMPEZA}
        self.salvar(t)
        return t

    def obter(self, tid):
        return self.carregar(tid) or self.novo(tid)

    # ---------- preparação: backup, detecção, limpeza ----------
    def original(self, t, variant, fname):
        """Textura original (cópia de segurança do app; na primeira vez copia da pasta do jogo)."""
        bk = os.path.join(self.dir(t['id']), 'originais', variant, fname + '.ftex')
        if not os.path.exists(bk):
            os.makedirs(os.path.dirname(bk), exist_ok=True)
            shutil.copy2(os.path.join(t['pasta'], variant, fname + '.ftex'), bk)
        return bk

    def principal(self, t, fam):
        return next(v for v in t['variantes'] if v[2] == fam)

    ZONA_NOME = {'frente': 'Frente', 'costas': 'Costas', 'calcao_e': 'Calção', 'calcao_d': 'Calção'}

    @staticmethod
    def _chave_item(it):
        c = it['caixa']
        cx, cy = (c[0] + c[2]) // 2, (c[1] + c[3]) // 2
        return f"{it.get('slot') or it.get('zona') or 'outro'}:{cx // 48}:{cy // 48}"

    def detectar(self, t, progresso=None):
        """Acha os patrocínios de cada variação do uniforme original (só detecta; não grava nada no jogo).
        Escudo/marca e o que parece desenho do uniforme vêm desmarcados (ficam no uniforme)."""
        det = {}
        vs = t['variantes']
        for i, (variant, fname, fam) in enumerate(vs):
            if progresso:
                progresso(i, len(vs), f'Procurando patrocínios: {variant}')
            img = ftex.read(self.original(t, variant, fname))
            itens = limpeza.detectar(img)
            ach = []
            for it in itens:
                a = {k: it[k] for k in ('caixa', 'slot', 'lugar', 'rot', 'zona', 'escudo', 'desenho')}
                a['chave'] = self._chave_item(it)
                ach.append(a)
            d = det.setdefault(fam, {'variantes': {}, 'extras': [], 'desmarcados': []})
            d['variantes'][variant] = {'achados': ach}
            if variant == self.principal(t, fam)[0]:
                img.convert('RGB').resize((1024, 1024), Image.LANCZOS).save(
                    os.path.join(self.dir(t['id']), f'revisao_{fam}.jpg'), quality=86)
        anterior = t.get('deteccao') or {}
        for fam, d in det.items():
            if fam in anterior and anterior[fam].get('v') == VERSAO_LIMPEZA:   # mantém as escolhas do usuário
                d['extras'] = anterior[fam].get('extras', [])
                d['desmarcados'] = anterior[fam].get('desmarcados', [])
            else:
                fora = set()
                for vv in d['variantes'].values():
                    for a in vv['achados']:
                        if a['escudo'] or a['desenho']:
                            fora.add(a['chave'])
                d['desmarcados'] = sorted(fora)
            d['v'] = VERSAO_LIMPEZA
        t['deteccao'] = det
        t['versao_limpeza'] = VERSAO_LIMPEZA
        self.salvar(t)
        return det

    @staticmethod
    def chave(a):
        return a.get('chave') or f"{a['slot']}:{a['lugar']}"

    def itens_revisao(self, t, fam):
        """Lista para a tela de revisão: caixas achadas no uniforme principal + as desenhadas à mão."""
        d = (t.get('deteccao') or {}).get(fam)
        if not d:
            return []
        v = self.principal(t, fam)[0]
        ach = list(d['variantes'].get(v, {}).get('achados', []))
        vistos = {self.chave(a) for a in ach}
        for vv in d['variantes'].values():       # o que só aparece nas outras variações também entra
            for a in vv['achados']:
                if self.chave(a) not in vistos:
                    ach.append(a); vistos.add(self.chave(a))
        out = []
        for a in ach:
            if a.get('escudo'):
                nome = 'Escudo / marca do uniforme'
            elif a.get('slot'):
                nome = detector.MOLDE[a['slot']]['nome']
                if len(detector.MOLDE[a['slot']]['busca']) > 1:
                    nome += f" · {a['lugar'] + 1}"
            else:
                nome = self.ZONA_NOME.get(a.get('zona'), 'Outro lugar')
            if a.get('desenho') and not a.get('escudo'):
                nome += ' (parece desenho do uniforme)'
            out.append({'chave': self.chave(a), 'nome': nome, 'caixa': a['caixa'],
                        'marcado': self.chave(a) not in d.get('desmarcados', []), 'manual': False,
                        'escudo': bool(a.get('escudo')), 'desenho': bool(a.get('desenho'))})
        for i, c in enumerate(d.get('extras', [])):
            out.append({'chave': f'extra:{i}', 'nome': 'Área marcada por você', 'caixa': c, 'marcado': True,
                        'manual': True})
        return out

    def limpar(self, t, progresso=None):
        """Apaga os patrocínios marcados em todas as variações e grava as bases limpas do app.
        O que ficou desmarcado (escudo, marca, desenho) é protegido: nunca é apagado nem copiado."""
        vs = t['variantes']
        for i, (variant, fname, fam) in enumerate(vs):
            if progresso:
                progresso(i, len(vs), f'Limpando {variant}')
            d = t['deteccao'][fam]
            proprio = d['variantes'].get(variant) or d['variantes'][self.principal(t, fam)[0]]
            fora = set(d.get('desmarcados', []))
            lista = [{'caixa': a['caixa']} for a in proprio['achados'] if self.chave(a) not in fora]
            lista += [{'caixa': c} for c in d.get('extras', [])]
            manter = [a['caixa'] for a in proprio['achados'] if self.chave(a) in fora]
            orig = self.original(t, variant, fname)
            img = ftex.read(orig)
            limpo = limpeza.limpar(img, lista, manter)
            dst = os.path.join(t['base_dir'], variant, fname + '.ftex')
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            ftex.write(limpo, orig, dst)
        kits._base_cache.clear()
        self.aprender(t)
        t['preparado'] = True
        self.salvar(t)

    def aprender(self, t):
        """Guarda onde ficavam os patrocínios do uniforme original para encaixar os novos no mesmo lugar."""
        achados = {}
        for fam, d in (t.get('deteccao') or {}).items():
            fora = set(d.get('desmarcados', []))
            lista = sorted(d['variantes'][self.principal(t, fam)[0]]['achados'],
                           key=lambda a: -(a['caixa'][2] - a['caixa'][0]) * (a['caixa'][3] - a['caixa'][1]))
            for a in lista:
                if self.chave(a) in fora or not a.get('slot') or a.get('escudo') or a.get('desenho'):
                    continue
                if a['slot'] == 'calcao_tras' and fam != 'p1':
                    continue
                achados.setdefault(a['slot'], {}).setdefault(a['lugar'], a)
        slots = copy.deepcopy(PADRAO)
        for slot, por_lugar in achados.items():
            molde = detector.MOLDE[slot]
            if slot in slots:
                base = slots[slot]
            else:
                if slot not in EXTRAS:
                    continue
                base = {'nome': molde['nome'], 'valor_base': molde['valor_base'], 'vista': EXTRAS[slot],
                        'lugares': [None] * len(molde['busca'])}
                slots[slot] = base
            lugares = list(base['lugares'])
            ref = None
            for i_busca, a in por_lugar.items():
                x0, y0, x1, y1 = a['caixa']
                rot = a['rot']
                w, h = (x1 - x0 - 24), (y1 - y0 - 24)
                if rot in (90, -90):
                    w, h = h, w
                k = MAPA_LUGAR.get(slot, {}).get(i_busca, i_busca)
                if k >= len(lugares):
                    continue
                antigo = lugares[k]
                lado = antigo[5] if antigo and len(antigo) > 5 else (1 if k % 2 == 0 or len(lugares) == 1 else -1)
                if slot == 'mangas':
                    lado = 1 if k < 2 else -1
                lim = LIMITE.get(slot)
                if lim:
                    w, h = min(w, lim[0]), min(h, lim[1])
                lugares[k] = [(x0 + x1) // 2, (y0 + y1) // 2, max(40, w), max(20, h), rot, lado]
                ref = lugares[k]
            for k, l in enumerate(lugares):        # par sem patrocínio de um dos lados: centro da área de busca
                if l is None:
                    inv = {v: kk for kk, v in MAPA_LUGAR.get(slot, {}).items()}
                    (bx0, by0, bx1, by1), rot = molde['busca'][inv.get(k, k)]
                    w, h = (ref[2], ref[3]) if ref else (bx1 - bx0, by1 - by0)
                    lugares[k] = [(bx0 + bx1) // 2, (by0 + by1) // 2, w, h, rot, 1 if k % 2 == 0 else -1]
            base['lugares'] = lugares
            base['aprendido'] = True
        # 4.22: posições extras aprendidas em qualquer clube ficam guardadas e passam a valer para todos
        glob = self._aprendidas()
        mudou = False
        for slot in EXTRAS:
            if slot in slots and slots[slot].get('aprendido'):
                reg = glob.setdefault(slot, {'de': []})
                am = [x for x in reg.get('amostras', []) if x.get('de') != t.get('nome')]
                am = (am + [{'de': t.get('nome'), 'lugares': slots[slot]['lugares']}])[-12:]
                n_l = len(slots[slot]['lugares'])
                med = []
                for k in range(n_l):        # posição de cada lugar = mediana entre os clubes que a usam
                    vs = [x['lugares'][k] for x in am if len(x['lugares']) == n_l and x['lugares'][k]]
                    if not vs:
                        med.append(slots[slot]['lugares'][k]); continue
                    col = list(zip(*vs))
                    med.append([int(sorted(c)[len(c) // 2]) for c in col[:4]] + [vs[-1][4], vs[-1][5]])
                reg.update(nome=slots[slot]['nome'], valor_base=slots[slot]['valor_base'], vista=slots[slot]['vista'],
                           lugares=med, amostras=am)
                if t.get('nome') and t['nome'] not in reg['de']:
                    reg['de'] = (reg['de'] + [t['nome']])[-8:]
                mudou = True
            elif slot not in slots and slot in glob and glob[slot].get('lugares') and len(glob[slot].get('de', [])) >= 2:
                g = glob[slot]
                slots[slot] = {'nome': g['nome'], 'valor_base': g['valor_base'], 'vista': g['vista'],
                               'lugares': copy.deepcopy(g['lugares']), 'aprendido_de': g.get('de', [])}
        if mudou:
            self._salvar_aprendidas(glob)
        t['slots'] = slots
        t['ordem'] = [s for s in ORDEM_TODAS if s in slots]

    def _aprendidas(self):
        """Posições extras aprendidas: as que vêm com o app (testadas em uniformes do patch) + as do usuário."""
        out = {}
        for p in (os.path.join(os.path.dirname(__file__), 'posicoes_aprendidas.json'),
                  os.path.join(self.data, 'posicoes_aprendidas.json')):
            try:
                with open(p, encoding='utf-8') as f:
                    out.update(json.load(f))
            except (OSError, ValueError):
                pass
        return out

    def _salvar_aprendidas(self, glob):
        try:
            with open(os.path.join(self.data, 'posicoes_aprendidas.json'), 'w', encoding='utf-8') as f:
                json.dump(glob, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def preparar(self, t, so_detectar=False, depois=None):
        """Roda em segundo plano: detecta e (se pedido) limpa. 'depois' é chamado no fim."""
        tid = t['id']
        if self.prep.get(tid, {}).get('rodando'):
            return

        def prog(i, n, msg):
            self.prep[tid] = {'rodando': True, 'i': i, 'n': n, 'msg': msg}

        def run():
            prog(0, 1, 'Começando...')
            try:
                if not t.get('deteccao') or so_detectar:
                    self.detectar(t, prog)
                if not so_detectar:
                    self.limpar(t, prog)
                self.prep[tid] = {'rodando': False, 'msg': 'Pronto', 'ok': True}
                if depois:
                    depois(t)
            except Exception as e:
                self.log(traceback.format_exc())
                self.prep[tid] = {'rodando': False, 'msg': f'Erro: {e}', 'erro': True}

        threading.Thread(target=run, daemon=True).start()
