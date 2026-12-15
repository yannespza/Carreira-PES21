"""Motor do mercado de patrocínio: atratividade, ofertas, negociação, contratos e pagamentos.
O tempo corre na data da carreira (lida do save), não na data real."""
import random, hashlib, datetime as dt
from . import mensagens
from . import competicoes
from .kits import SLOTS, SLOT_ORDER, FAMILIAS

PORTE_FATOR = {'grande': (1.0, 1.35), 'media': (0.55, 0.9), 'pequena': (0.25, 0.5)}
PORTE_MIN_ATR = {'grande': 58, 'media': 35, 'pequena': 0}
PERSONALIDADES = ['agressiva', 'paciente', 'fiel', 'oportunista']

EMPRESAS_PADRAO = {
    'Banco do Brasil': ('banco', 'grande'), 'Bradesco': ('banco', 'grande'), 'Caixa': ('banco', 'grande'),
    'Sicredi': ('banco', 'media'), 'iti Itau': ('banco', 'media'), 'Claro': ('telecom', 'grande'),
    'Vivo': ('telecom', 'grande'), 'TIM': ('telecom', 'grande'), 'Samsung': ('eletronicos', 'grande'),
    'Motorola': ('eletronicos', 'media'), 'Fiat': ('automoveis', 'grande'), 'Cimed': ('farmaceutica', 'media'),
    'Renner': ('varejo', 'media'), 'Madero': ('alimentacao', 'pequena'),
    'Ambev': ('bebidas', 'grande'), 'Coral': ('construcao', 'grande'), 'Hypera': ('farmaceutica', 'grande'),
    'Jacomar': ('supermercado', 'media'), 'Linx': ('tecnologia', 'media'), 'Linx Digital': ('tecnologia', 'media'), 'Condor': ('supermercado', 'grande'),
    'Rede Condor': ('supermercado', 'grande'),
    'Magalu': ('varejo', 'grande'), 'Mercado Livre': ('varejo', 'grande'), 'Nubank': ('banco', 'grande'),
    'Volkswagen': ('automoveis', 'grande'), 'Unilever': ('consumo', 'grande'), 'Vedacit': ('construcao', 'media'),
    'Zara': ('moda', 'grande'),
    # 4.21: marcas novas (logos em PNG transparente na pasta de logos)
    'Shopee': ('varejo', 'grande'), 'iFood': ('alimentacao', 'grande'), 'Uber': ('mobilidade', 'grande'),
    'PicPay': ('banco', 'media'), 'Mercado Pago': ('banco', 'grande'), 'PagBank': ('banco', 'media'),
    'Kia': ('automoveis', 'media'), 'Jeep': ('automoveis', 'grande'), 'Chevrolet': ('automoveis', 'grande'),
    'Toyota': ('automoveis', 'grande'), 'Hyundai': ('automoveis', 'grande'), 'Honda': ('automoveis', 'grande'),
    'Nissan': ('automoveis', 'media'), 'Peugeot': ('automoveis', 'media'), 'Citroën': ('automoveis', 'media'),
    'Ford': ('automoveis', 'media'), 'Mitsubishi': ('automoveis', 'media'), 'BMW': ('automoveis', 'media'),
    'Emirates': ('aviacao', 'grande'), 'Qatar Airways': ('aviacao', 'grande'), 'Mastercard': ('banco', 'grande'),
    'Visa': ('banco', 'grande'), 'Red Bull': ('bebidas', 'grande'), 'Xiaomi': ('eletronicos', 'media'),
    'LG': ('eletronicos', 'media'), 'Carrefour': ('supermercado', 'grande'), "McDonald's": ('alimentacao', 'grande'),
    'Burger King': ('alimentacao', 'media'), 'Shell': ('combustivel', 'grande'), 'DHL': ('logistica', 'media'),
    'Betfair': ('apostas', 'grande'),
    # 4.22: bancos nacionais e regionais e marcas da América do Sul
    'BRB': ('banco', 'media'), 'Banrisul': ('banco', 'media'), 'BMG': ('banco', 'media'),
    'Banco da Amazônia': ('banco', 'pequena'), 'Banpará': ('banco', 'pequena'), 'Banese': ('banco', 'pequena'),
    'Banco do Nordeste': ('banco', 'media'), 'Banestes': ('banco', 'pequena'), 'Sicoob': ('banco', 'media'),
    'Cresol': ('banco', 'pequena'), 'Inter': ('banco', 'media'), 'C6 Bank': ('banco', 'media'),
    'Banco Pan': ('banco', 'media'), 'BTG Pactual': ('banco', 'grande'), 'Safra': ('banco', 'grande'),
    'Mercantil': ('banco', 'pequena'), 'Banco Original': ('banco', 'pequena'), 'Santander': ('banco', 'grande'),
    'Movistar': ('telecom', 'grande'), 'Avianca': ('aviacao', 'media'), 'Copa Airlines': ('aviacao', 'media'),
}

# 4.22: onde cada marca atua. Sem entrada: só Brasil. Marca mundial (GLOBAIS ou marcada no app): qualquer país.
# 'ufs': só clubes desses estados (marca regional); 'regioes': regiões do Brasil.
AMERICA_SUL = {'Brasil', 'Argentina', 'Uruguai', 'Chile', 'Colombia', 'Equador', 'Paraguai', 'Peru', 'Bolivia',
               'Venezuela'}
LATAM = AMERICA_SUL | {'Mexico', 'Costa Rica', 'CONCACAF'}
MERCADOS = {
    'Movistar': {'paises': {'Argentina', 'Chile', 'Colombia', 'Peru', 'Uruguai', 'Venezuela', 'Equador', 'Mexico'}},
    'Avianca': {'paises': {'Colombia', 'Equador', 'Peru', 'Bolivia', 'Brasil', 'Costa Rica', 'CONCACAF'}},
    'Copa Airlines': {'paises': LATAM},
    'Claro': {'paises': LATAM}, 'Mercado Livre': {'paises': {'Brasil', 'Argentina', 'Mexico', 'Colombia', 'Chile', 'Uruguai', 'Peru'}},
    'Mercado Pago': {'paises': {'Brasil', 'Argentina', 'Mexico', 'Colombia', 'Chile', 'Uruguai', 'Peru'}},
    'Nubank': {'paises': {'Brasil', 'Mexico', 'Colombia'}},
    'Santander': {'paises': {'Brasil', 'Argentina', 'Chile', 'Mexico', 'Uruguai', 'Peru'}},
    'iti Itau': {'paises': {'Brasil', 'Chile', 'Uruguai', 'Paraguai', 'Argentina', 'Colombia'}},
    'Shopee': {'paises': {'Brasil', 'Mexico', 'Colombia', 'Chile'}},
    'iFood': {'paises': {'Brasil', 'Colombia'}},
    'Banrisul': {'ufs': {'RS'}}, 'Banpará': {'ufs': {'PA'}}, 'Banese': {'ufs': {'SE'}}, 'Banestes': {'ufs': {'ES'}},
    'Banco da Amazônia': {'regioes': {'Norte'}}, 'Banco do Nordeste': {'regioes': {'Nordeste'}},
    'Cresol': {'ufs': {'PR', 'SC', 'RS'}}, 'Jacomar': {'ufs': {'PR'}}, 'Condor': {'ufs': {'PR', 'SC'}},
    'Rede Condor': {'ufs': {'PR', 'SC'}}, 'Mercantil': {'ufs': {'MG'}}, 'Madero': {'ufs': {'PR', 'SC', 'RS', 'SP'}},
}


def mercado_ok(nome, e, pais, uf=None, regiao=None):
    """A marca faz sentido para um clube desse país/estado? (time argentino não recebe banco gaúcho)"""
    if e_global(nome, e):
        return True
    m = MERCADOS.get(nome, {})
    paises = m.get('paises') or {'Brasil'}
    if (pais or 'Brasil') not in paises:
        return False
    if (pais or 'Brasil') == 'Brasil':
        if m.get('ufs') and uf and uf not in m['ufs']:
            return False
        if m.get('regioes') and regiao and regiao not in m['regioes']:
            return False
    return True

# referência de mercado (contratos reais divulgados pela imprensa, 2025/2026), mostrada na lista de empresas
REFERENCIAS = {
    'Betfair': 'Casa de apostas: master do Vasco (~R$ 70 mi/ano) e do Cruzeiro (~R$ 40 mi/ano). As bets dominam o espaço master.',
    'Shopee': 'Manga do Flamengo: R$ 12 mi/ano (2025, renovado para 2026).',
    'Mastercard': 'Marca mundial de cartões; patrocina competições (Champions League). Perfil de propriedade secundária.',
    'Visa': 'Marca mundial de cartões; patrocinadora FIFA. Perfil de propriedade secundária.',
    'Emirates': 'Master de Real Madrid, Arsenal, Milan e PSG na Europa; no Brasil seria contrato de vitrine.',
    'Qatar Airways': 'Patrocinadora FIFA e de clubes europeus; no Brasil, perfil de contrato pontual.',
    'Mercado Pago': 'Fintech do Mercado Livre; investe em futebol e transmissões no Brasil.',
    'PicPay': 'Fintech; contratos pontuais de manga/omoplata no futebol brasileiro.',
    'PagBank': 'Fintech (PagSeguro); patrocínios pontuais no futebol brasileiro.',
    'iFood': 'Parceria com o McDonald\'s em ativações do futebol brasileiro (CazéTV).',
    "McDonald's": 'Ativações no futebol brasileiro em parceria com o iFood.',
    'Jeep': 'Já foi patrocinadora de camisa de grandes clubes brasileiros; montadoras pagam omoplata/costas.',
    'Chevrolet': 'Montadora com histórico de patrocínio de camisa no Brasil.',
    'Red Bull': 'Dona do Red Bull Bragantino; investe em futebol próprio.',
    'BRB': 'Banco de Brasília: omoplata do Flamengo, R$ 25 mi/ano.',
    'Banrisul': 'Banco gaúcho: patrocina Grêmio e Internacional há mais de 20 anos.',
    'BMG': 'Banco mineiro com histórico em grandes clubes (Corinthians, Vasco).',
    'Banpará': 'Banco do Pará: parceiro de Remo e Paysandu.',
    'Banco do Nordeste': 'Banco público do Nordeste: perfil de clubes da região.',
    'Banco da Amazônia': 'Banco público da região Norte.',
    'Movistar': 'Telefônica na América do Sul (Argentina, Chile, Colômbia, Peru, Uruguai...). Não atua no Brasil.',
    'Avianca': 'Companhia aérea colombiana; mercados andinos e América Central.',
    'Copa Airlines': 'Companhia aérea do Panamá com rotas por toda a América Latina.',
}



# marcas de alcance mundial: são as únicas que patrocinam clubes de fora do Brasil
GLOBAIS = {'Samsung', 'Motorola', 'Volkswagen', 'Unilever', 'Zara', 'Fiat', 'Ambev', 'Emirates', 'Qatar Airways',
           'Mastercard', 'Visa', 'Red Bull', 'Toyota', 'Hyundai', 'Kia', 'Honda', 'Nissan', 'Chevrolet', 'Jeep', 'Ford',
           'BMW', 'Uber', 'Shell', 'DHL', 'Xiaomi', 'LG', "McDonald's", 'Burger King', 'Carrefour', 'Betfair', 'Peugeot',
           'Citroën', 'Mitsubishi'}


def e_global(nome, e=None):
    if e is not None and e.get('global') is not None:
        return bool(e['global'])
    return nome in GLOBAIS


# o que cada perfil de empresa prefere nas cláusulas: (quer cláusula de desempenho?, multa de rescisão %)
PREF_CLAUSULAS = {'agressiva': (True, 20), 'oportunista': (True, 10), 'paciente': (False, 30), 'fiel': (False, 30)}
MULTAS = (10, 20, 30, 50)


# competições conhecidas pelo id do torneio no save e o peso do bônus por título
# ids de torneio do GOGOSZ (map_competitions.txt); o save às vezes soma a fase em múltiplos de 1024
COMP_IDS = {17: 'brasileirao', 79: 'serie_b', 23: 'copa_brasil', 2: 'libertadores', 3: 'libertadores',
            4: 'libertadores', 1: 'interclubes'}


def comp_de(torneio):
    return COMP_IDS.get(competicoes.antigo(torneio))
COMP_NOMES = {'copa_brasil': 'Copa do Brasil', 'brasileirao': 'Brasileirão', 'serie_b': 'Série B',
              'libertadores': 'Libertadores', 'interclubes': 'Interclubes', 'mundial': 'Super Mundial'}
TITULO_PESO = {'copa_brasil': 1, 'serie_b': 1, 'brasileirao': 2, 'libertadores': 4, 'interclubes': 6, 'mundial': 10}
BONUS_BASE_PCT = 10      # bônus por título = 10% da cota anual x peso do título


def bonus_txt(cl):
    cs = cl.get('competicoes') or []
    if not cl.get('bonus_pct') or not cs:
        return ''
    return '; bônus por título: ' + ', '.join(
        f"{COMP_NOMES.get(c, c)} +{cl['bonus_pct'] * TITULO_PESO.get(c, 1)}%" for c in cs) + ' da cota anual'


def clausulas_txt(cl):
    d = 'com cláusula de desempenho (a empresa pode sair sem multa se o time for mal)' if cl.get('desempenho') \
        else 'sem cláusula de desempenho'
    return f"{d}; multa de rescisão de {cl.get('multa_pct', 30)}% do valor restante para quem romper" + bonus_txt(cl)


def d2s(d): return d.isoformat()
def s2d(s): return dt.date.fromisoformat(s)


# moedas que o jogo pode mostrar. O save guarda tudo em euro; o app só converte para mostrar.
# taxas aproximadas (ajustáveis em data/config.json -> "taxas_moeda")
MOEDAS = {'EUR': ('€', 1.0), 'BRL': ('R$', 6.0), 'USD': ('US$', 1.08), 'GBP': ('£', 0.85), 'JPY': ('¥', 165.0)}
MOEDA = {'cod': 'EUR'}


def moeda():
    return MOEDAS.get(MOEDA['cod'], MOEDAS['EUR'])


def fmt_eur(v):
    sim_, taxa = moeda()
    txt = sim_ + ' ' + f'{int(round(v * taxa)):,}'.replace(',', '.')
    if taxa != 1:                      # 4.51: na moeda do jogo e, ao lado, em euros
        txt += ' (€ ' + f'{int(round(v)):,}'.replace(',', '.') + ')'
    return txt


def fmt_data(d):
    return d.strftime('%d/%m/%Y')


def pos_txt(slot):
    return 'espaço “' + SLOTS.get(slot, {'nome': slot})['nome'] + '”'


def anos_txt(n): return f'{n} temporada' + ('s' if n > 1 else '')


def _seed(*parts):
    return int(hashlib.md5('|'.join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _mais_anos(d, n):
    """Mesma data n anos depois (29/02 vira 28/02 quando o ano não é bissexto)."""
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


class Engine:
    def __init__(self, state, clube='Palmeiras', base_atr=68):
        self.s = state
        self.clube = clube
        self.base_atr = base_atr
        s = self.s
        s.setdefault('empresas', {}); s.setdefault('ofertas', []); s.setdefault('contratos', [])
        s.setdefault('mensagens', []); s.setdefault('partidas', []); s.setdefault('seq', 1)
        s.setdefault('eventos', []); s.setdefault('multas', [])

    # ---------- empresas ----------
    def sync_empresas(self, nomes_pastas):
        removidas = set(self.s.get('empresas_removidas', []))
        for nome, pasta in nomes_pastas:
            if nome in self.s['empresas'] or nome in removidas:
                continue
            setor, porte = EMPRESAS_PADRAO.get(nome, ('outros', None))
            if porte is None:
                p = (pasta or '').lower()
                porte = 'grande' if 'grand' in p else 'pequena' if 'pequen' in p else 'media'
            r = random.Random(_seed(nome))
            self.s['empresas'][nome] = {'setor': setor, 'porte': porte,
                                        'personalidade': r.choice(PERSONALIDADES), 'bloqueio_ate': None}

    def renomear_empresa(self, velho, novo):
        """Troca o nome de uma empresa em tudo (o nome tirado do arquivo do logo melhorou)."""
        e = self.s['empresas']
        if velho not in e or velho == novo:
            return
        if novo in e:
            e.pop(velho)
        else:
            e[novo] = e.pop(velho)
            if novo in EMPRESAS_PADRAO:
                e[novo]['setor'], e[novo]['porte'] = EMPRESAS_PADRAO[novo]
        for lista in ('ofertas', 'contratos', 'mensagens', 'multas'):
            for x in self.s.get(lista, []):
                if x.get('empresa') == velho:
                    x['empresa'] = novo
                    if isinstance(x.get('de'), str):
                        x['de'] = x['de'].replace(velho, novo, 1)

    def elegivel(self, nome):
        """Marca crível para o clube: país onde ela atua, estado/região (marca regional) ou marca mundial."""
        if not hasattr(self, '_local'):
            try:
                from . import cidades
                self._local = cidades.do_time(self.clube) or {}
            except Exception:
                self._local = {}
        return mercado_ok(nome, self.s['empresas'].get(nome), self.s.get('pais') or 'Brasil',
                          self._local.get('uf'), self._local.get('regiao'))

    # ---------- utilidades ----------
    def _id(self):
        self.s['seq'] += 1
        return self.s['seq']

    def hoje(self):
        return s2d(self.s['data']) if self.s.get('data') else None

    def forma(self, n=5):
        ps = self.s['partidas'][-n:]
        return ''.join(p['res'] for p in ps) or '—'

    def atratividade(self):
        ps = self.s['partidas'][-8:]
        pts = 0.0
        for i, p in enumerate(ps):
            peso = 0.6 + 0.4 * (i + 1) / max(1, len(ps))
            pts += {'V': 4.0, 'E': 0.5, 'D': -3.5}[p['res']] * peso
        # sequência de vitórias pesa mais
        seq = 0
        for p in reversed(ps):
            if p['res'] == 'V': seq += 1
            else: break
        pts += 2.0 * max(0, seq - 2)
        # humor da torcida também pesa (torcida feliz = marca mais exposta)
        pts += (self.s.get('mundo', {}).get('torcida', 60) - 60) / 5
        # valor da marca e marketing (estrutura do clube)
        try:
            from . import estrutura
            pts += estrutura.bonus_atratividade(self.s)
            # prestígio do técnico (carreira dele em todos os clubes)
            from .tecnico_carreira import bonus_atratividade
            pts += bonus_atratividade(self.s.get('prestigio_tecnico'))
        except Exception:
            pass
        return int(max(15, min(100, self.base_atr + pts)))

    def msg(self, tipo, empresa, data, oferta_id=None, **v):
        info = self.s['empresas'].get(empresa, {})
        pers = info.get('personalidade', 'paciente')
        r = random.Random(_seed(tipo, empresa, data, self.s['seq']))
        base = {'clube': self.clube, 'empresa': empresa, 'forma': self.forma(), 'contato': ''}
        base.update(v)
        assunto, corpo = mensagens.texto(tipo, pers, r, **base)
        contato = r.choice(mensagens.CONTATOS.get(pers, ['Marketing']))
        self.s['mensagens'].append({'id': self._id(), 'data': data, 'empresa': empresa, 'de': f'{empresa} · {contato}',
                                    'assunto': assunto, 'texto': corpo, 'tipo': tipo, 'oferta_id': oferta_id,
                                    'lida': False})

    def slots_livres(self, data):
        ocupados = {c['slot'] for c in self.s['contratos'] if c['status'] in ('assinado', 'ativo')}
        return [k for k in SLOT_ORDER if k not in ocupados]

    @staticmethod
    def _grande(slot):
        return SLOTS.get(slot, {}).get('valor_base', 0) >= 1_000_000

    def setores_ocupados(self, slot=None):
        """Exclusividade de setor: vale entre as posições grandes (peito, mangas, costas, barra, calção).
        Nas posições pequenas pode haver duas empresas do mesmo ramo."""
        return {self.s['empresas'].get(c['empresa'], {}).get('setor') for c in self.s['contratos']
                if c['status'] in ('assinado', 'ativo') and (slot is None or (self._grande(slot) and self._grande(c['slot'])))
                } - {'outros', None}

    def fator_clube(self):
        """Porte comercial do clube (Palmeiras = 1,0). Calibrado com os masters reais de 2025/26:
        Flamengo ~1,9, Corinthians ~1,4, São Paulo ~0,8, Vasco/Atlético/Botafogo/Grêmio ~0,55-0,6,
        Fortaleza ~0,3, Juventude e América-MG ~0,1. Pesa mais a torcida e o prestígio do que o elenco."""
        try:
            from . import ranking
            c = ranking.CLUBES.get(self.s.get('time_id'))
            pal = ranking.CLUBES.get(137)
        except Exception:
            c = pal = None
        sc = lambda x: (0.5 * x[4] / 100 + 0.05 * min(1.0, x[3] / 200) ** 0.7 + 0.45 * x[5] / 100) ** 2.7
        if c and pal:
            f = sc(c) / sc(pal)
        else:
            f = max(0.05, (self.base_atr - 30) / 60) ** 2
        return round(max(0.04, min(2.0, f)), 3)

    def valor_justo(self, empresa, slot, atr=None, r=None):
        atr = self.atratividade() if atr is None else atr
        porte = self.s['empresas'][empresa]['porte']
        lo, hi = PORTE_FATOR[porte]
        f = (lo + hi) / 2 if r is None else r.uniform(lo, hi)
        v = SLOTS[slot]['valor_base'] * f * (0.45 + atr / 100 * 0.9) * self.fator_clube()
        return int(round(v / 50_000) * 50_000) or 50_000

    # ---------- partidas ----------
    def registrar_partidas(self, results, team_id, data):
        """O save guarda só os últimos jogos (janela que anda). Cada jogo é identificado por
        torneio + mandante + visitante + temporada, para não contar o mesmo jogo duas vezes."""
        ano = data[:4]
        self._migrar_chaves()
        conhecidas = {p['chave'] for p in self.s['partidas']}
        novas = []
        for r in sorted(results, key=lambda r: r['offset']):
            chave = f"{r['torneio']}-{r['mandante']}-{r['visitante']}-{ano}"
            if chave in conhecidas:
                continue
            conhecidas.add(chave)
            casa = r['mandante'] == team_id
            gp, gc = (r['gols_mandante'], r['gols_visitante']) if casa else (r['gols_visitante'], r['gols_mandante'])
            res = 'V' if gp > gc else 'E' if gp == gc else 'D'
            p = {'chave': chave, 'data': r.get('data_jogo') or data, 'torneio': r['torneio'], 'mandante': r['mandante'],
                 'visitante': r['visitante'], 'gm': r['gols_mandante'], 'gv': r['gols_visitante'], 'res': res}
            self.s['partidas'].append(p); novas.append(p)
        return novas

    def _migrar_chaves(self):
        """Converte chaves antigas (com posição no arquivo) e remove jogos repetidos."""
        if self.s.get('chaves_v2'):
            return
        vistos = {}; nova = []
        for p in self.s['partidas']:
            k = f"{p['torneio']}-{p['mandante']}-{p['visitante']}-{p['data'][:4]}"
            if k in vistos:
                continue
            vistos[k] = 1; p['chave'] = k; nova.append(p)
        self.s['partidas'] = nova
        m = self.s.get('mundo')
        if m:
            m.setdefault('vistos', {'partidas': [], 'contratos': [], 'encerrados': []})['partidas'] = [p['chave'] for p in nova]
        self.s['chaves_v2'] = True

    # ---------- avanço do tempo ----------
    def avancar(self, nova_data: dt.date, primeira_leitura=False):
        """Roda a simulação do último dia conhecido até a nova data."""
        antiga = self.hoje()
        dv = self.s.get('data_vivo') or {}
        if antiga and nova_data < antiga and dv.get('data') == d2s(antiga):
            return          # o app já andou com a data ao vivo do jogo; save mais antigo não volta o calendário
        self.s['data'] = d2s(nova_data)
        if primeira_leitura or antiga is None:
            self.s['ultima_semana'] = d2s(nova_data)
            if not primeira_leitura:
                self._gerar_ofertas(nova_data, forcar=2)
            return
        if nova_data <= antiga:
            return
        dia = antiga
        while dia < nova_data:
            dia += dt.timedelta(days=1)
            self._dia(dia)

    def _dia(self, dia):
        ds = d2s(dia)
        # ofertas expiram
        for o in self.s['ofertas']:
            if o['status'] in ('aberta',) and s2d(o['validade']) < dia:
                o['status'] = 'expirada'
                self.msg('expirou', o['empresa'], ds, o['id'], posicao=pos_txt(o['slot']))
        # respostas de negociação
        for o in self.s['ofertas']:
            if o['status'] == 'aguardando' and s2d(o['resposta_em']) <= dia:
                self._responder(o, dia)
        # contratos: início, pagamentos anuais, fim
        for c in self.s['contratos']:
            if c['status'] == 'assinado' and s2d(c['inicio']) <= dia:
                c['status'] = 'ativo'
                self.s['eventos'].append({'tipo': 'kits', 'data': ds})
            if c['status'] == 'ativo':
                for pg in c['pagamentos']:
                    if pg['status'] == 'agendado' and s2d(pg['data']) <= dia:
                        pg['status'] = 'pendente'
                if s2d(c['fim']) <= dia:
                    c['status'] = 'encerrado'
                    self.s['eventos'].append({'tipo': 'kits', 'data': ds})
                    self.msg('fim_contrato', c['empresa'], ds, posicao=pos_txt(c['slot']))
        # uma vez por semana: novas ofertas e humor dos patrocinadores
        ult = s2d(self.s.get('ultima_semana', ds))
        if (dia - ult).days >= 7:
            self.s['ultima_semana'] = ds
            self._gerar_ofertas(dia)
            self._humor_patrocinadores(dia)
            self._corte_de_verba(dia)
            self._investida(dia)

    def ofertas_iniciais(self, dia, por_posicao=2, slots=None):
        """Começo de carreira: pelo menos duas propostas para cada posição do uniforme."""
        ds = d2s(dia)
        atr = self.atratividade()
        r = random.Random(_seed('inicio', ds, self.clube, slots))
        usadas = {}
        for o in self.s['ofertas']:
            if o['status'] in ('aberta', 'aguardando'):
                usadas[o['empresa']] = usadas.get(o['empresa'], 0) + 1
        for slot in (slots or SLOT_ORDER):
            todas = [(n, e) for n, e in self.s['empresas'].items() if self.elegivel(n)]
            pool = [(n, e) for n, e in todas if atr >= PORTE_MIN_ATR[e['porte']] - 10]
            pool = pool or todas
            r.shuffle(pool)
            # empresas que ainda não fizeram proposta vêm primeiro
            pool.sort(key=lambda x: usadas.get(x[0], 0))
            for nome, e in pool[:por_posicao]:
                usadas[nome] = usadas.get(nome, 0) + 1
                valor = self.valor_justo(nome, slot, atr, r)
                anos = r.choice([1, 1, 2, 2, 3])
                validade = dia + dt.timedelta(days=r.randint(21, 35))
                pd, pm = PREF_CLAUSULAS[e['personalidade']]
                cl = self._clausulas(pd, pm, r)
                o = {'id': self._id(), 'empresa': nome, 'slot': slot, 'valor': valor, 'anos': anos,
                     'inicio': ds, 'validade': d2s(validade), 'status': 'aberta', 'origem': 'inicio',
                     'criada': ds, 'rodadas': 0, 'clausulas': cl, 'porte_ok': True}
                self.s['ofertas'].append(o)
                self.msg('oferta', nome, ds, o['id'], posicao=pos_txt(slot), valor=fmt_eur(valor),
                         anos=anos_txt(anos), validade=fmt_data(validade))
                self._anexar_clausulas(cl)
        self.s['ofertas_iniciais'] = ds

    def _gerar_ofertas(self, dia, forcar=0):
        ds = d2s(dia)
        atr = self.atratividade()
        r = random.Random(_seed('ofertas', ds, self.s['seq']))
        livres = self.slots_livres(dia)
        abertas = [o for o in self.s['ofertas'] if o['status'] in ('aberta', 'aguardando')]
        if not livres or len(abertas) >= 6:
            return
        n = forcar or (1 if r.random() < 0.35 + atr / 200 else 0) + (1 if r.random() < atr / 250 else 0)
        for _ in range(n):
            em_oferta = {o['slot'] for o in abertas}
            pool = [x for x in livres if x not in em_oferta] or livres
            pesos = [SLOTS[x]['valor_base'] for x in pool]
            slot = r.choices(pool, pesos)[0]
            cands = []
            for nome, e in self.s['empresas'].items():
                if any(o['empresa'] == nome for o in abertas) or any(
                        c['empresa'] == nome and c['status'] in ('assinado', 'ativo') for c in self.s['contratos']):
                    continue
                if e.get('bloqueio_ate') and s2d(e['bloqueio_ate']) > dia:
                    continue
                if not self.elegivel(nome):
                    continue
                if e['setor'] in self.setores_ocupados(slot):
                    continue
                if atr < PORTE_MIN_ATR[e['porte']]:
                    continue
                peso = {'grande': atr / 50, 'media': 1.0, 'pequena': max(0.3, (90 - atr) / 50)}[e['porte']]
                cands.append((nome, peso))
            if not cands:
                return
            nome = r.choices([c[0] for c in cands], [c[1] for c in cands])[0]
            valor = self.valor_justo(nome, slot, atr, r)
            anos = r.choice([1, 1, 2, 2, 3])
            validade = dia + dt.timedelta(days=r.randint(10, 21))
            inicio = dia + dt.timedelta(days=r.choice([0, 7, 14, 30]))
            pd, pm = PREF_CLAUSULAS[self.s['empresas'][nome]['personalidade']]
            cl = self._clausulas(pd, pm, r)
            o = {'id': self._id(), 'empresa': nome, 'slot': slot, 'valor': valor, 'anos': anos,
                 'inicio': d2s(inicio), 'validade': d2s(validade), 'status': 'aberta', 'origem': 'empresa',
                 'criada': ds, 'rodadas': 0, 'clausulas': cl, 'porte_ok': True}
            self.s['ofertas'].append(o); abertas.append(o)
            self.msg('oferta', nome, ds, o['id'], posicao=pos_txt(slot), valor=fmt_eur(valor),
                     anos=anos_txt(anos), validade=fmt_data(validade))
            self._anexar_clausulas(cl)

    def competicoes_do_ano(self, ano=None):
        """Competições que o clube disputa no ano, pelos ids de torneio das partidas lidas no save."""
        if not ano:
            h = self.hoje()
            ps = self.s.get('partidas', [])
            ano = h.year if h else (int(max(p['data'] for p in ps)[:4]) if ps else 0)
        ids = {p['torneio'] for p in self.s.get('partidas', []) if p.get('data', '')[:4] == str(ano)}
        if not ids:       # começo de ano sem jogos: usa o ano anterior
            ids = {p['torneio'] for p in self.s.get('partidas', []) if p.get('data', '')[:4] == str(ano - 1)}
        cs = []
        for i in sorted(ids):
            c = comp_de(i)
            if c and c not in cs:
                cs.append(c)
        return cs

    def _clausulas(self, pd, pm, r):
        cl = {'desempenho': pd if r.random() < 0.85 else not pd, 'multa_pct': pm}
        cs = self.competicoes_do_ano()
        if cs and r.random() < 0.8:
            cl['bonus_pct'] = r.choice([5, 10, 10, 15])
            cl['competicoes'] = cs
        return cl

    def _anexar_clausulas(self, cl):
        if self.s['mensagens']:
            self.s['mensagens'][-1]['texto'] += ' Condições: ' + clausulas_txt(cl) + '.'

    def _humor_patrocinadores(self, dia):
        ds = d2s(dia)
        f = self.forma(5)
        derrotas = f.count('D')
        if derrotas < 3:
            return
        r = random.Random(_seed('humor', ds))
        ativos = [c for c in self.s['contratos'] if c['status'] == 'ativo']
        for c in ativos:
            pers = self.s['empresas'].get(c['empresa'], {}).get('personalidade', 'paciente')
            if c.get('ameacado_em') and (dia - s2d(c['ameacado_em'])).days < 21:
                # já foi avisado: se continuar ruim, pode rescindir
                cl = c.get('clausulas', {'desempenho': True, 'multa_pct': 30})
                if derrotas >= 4 and pers in ('oportunista', 'agressiva'):
                    if cl.get('desempenho') and r.random() < 0.5:
                        self._encerrar(c, ds, 'empresa (cláusula de desempenho, sem multa)')
                        self.msg('rescisao', c['empresa'], ds, posicao=pos_txt(c['slot']))
                    elif not cl.get('desempenho') and r.random() < 0.15:
                        multa = self.multa_rescisao(c, dia)
                        self._encerrar(c, ds, 'empresa (pagou multa)')
                        if multa:
                            c['pagamentos'].append({'data': ds, 'valor': multa, 'status': 'pendente', 'tipo': 'multa'})
                        self.msg('rescisao_paga', c['empresa'], ds, posicao=pos_txt(c['slot']), valor=fmt_eur(multa))
                continue
            chance = {'oportunista': 0.7, 'agressiva': 0.5, 'paciente': 0.25, 'fiel': 0.1}[pers]
            if r.random() < chance:
                c['ameacado_em'] = ds
                self.msg('ameaca', c['empresa'], ds, posicao=pos_txt(c['slot']))

    def _encerrar(self, c, ds, por):
        c['status'] = 'rescindido'; c['fim'] = ds; c['rescindido_por'] = por
        for pg in c['pagamentos']:
            if pg['status'] == 'agendado':
                pg['status'] = 'cancelado'
        self.s['eventos'].append({'tipo': 'kits', 'data': ds})

    def multa_rescisao(self, c, dia=None):
        dia = dia or self.hoje()
        restante = max(0, (s2d(c['fim']) - dia).days) / 365 * c['valor']
        pct = (c.get('clausulas') or {}).get('multa_pct', 30) / 100
        return int(round(pct * restante / 50_000) * 50_000)

    def _investida(self, dia):
        """Marca forte atrai concorrência: uma empresa do mesmo ramo de um patrocinador atual oferece mais para
        tomar a posição dele. Se você aceitar, a nova empresa paga a multa e o contrato antigo sai."""
        from . import estrutura
        if estrutura.marca(self.s) < 60:
            return
        ds = d2s(dia)
        r = random.Random(_seed('investida', ds, self.clube))
        if r.random() > 0.06 or any(o.get('substitui') and o['status'] in ('aberta', 'aguardando') for o in self.s['ofertas']):
            return
        alvos = [c for c in self.contratos_ativos() if self._grande(c['slot']) and (dia - s2d(c['inicio'])).days >= 90]
        if not alvos:
            return
        c = r.choice(alvos)
        setor = self.s['empresas'].get(c['empresa'], {}).get('setor')
        atr = self.atratividade()
        cands = [n for n, e in self.s['empresas'].items() if e.get('setor') == setor and n != c['empresa'] and self.elegivel(n)
                 and atr >= PORTE_MIN_ATR[e['porte']] and not (e.get('bloqueio_ate') and s2d(e['bloqueio_ate']) > dia)
                 and not any(x['empresa'] == n and x['status'] in ('assinado', 'ativo') for x in self.s['contratos'])]
        if not cands:
            return
        nome = r.choice(cands)
        valor = int(round(c['valor'] * r.uniform(1.25, 1.55) / 50_000) * 50_000)
        anos = r.choice([2, 2, 3])
        pd, pm = PREF_CLAUSULAS[self.s['empresas'][nome]['personalidade']]
        cl = self._clausulas(pd, pm, r)
        o = {'id': self._id(), 'empresa': nome, 'slot': c['slot'], 'valor': valor, 'anos': anos, 'inicio': ds,
             'validade': d2s(dia + dt.timedelta(days=14)), 'status': 'aberta', 'origem': 'investida', 'criada': ds,
             'rodadas': 0, 'clausulas': cl, 'substitui': c['id'], 'substitui_empresa': c['empresa'], 'porte_ok': True}
        self.s['ofertas'].append(o)
        self.s['mensagens'].append({
            'id': self._id(), 'data': ds, 'empresa': nome, 'de': f'{nome} · Diretoria comercial', 'tipo': 'oferta',
            'oferta_id': o['id'], 'lida': False,
            'assunto': f'Queremos o {pos_txt(c["slot"])} do {self.clube}',
            'texto': (f'A marca do {self.clube} cresceu e queremos estar nela. Sabemos que o {pos_txt(c["slot"])} hoje é da '
                      f'{c["empresa"]}, nossa concorrente. Oferecemos {fmt_eur(valor)} por temporada, durante {anos_txt(anos)}, '
                      f'e pagamos nós mesmos a multa de rescisão do contrato atual. A proposta vale por 14 dias.')})

    def _corte_de_verba(self, dia):
        """De vez em quando uma empresa corta a verba e sai — paga multa ao clube."""
        ds = d2s(dia)
        r = random.Random(_seed('corte', ds))
        for c in self.contratos_ativos():
            if (dia - s2d(c['inicio'])).days < 60 or r.random() > 0.012:
                continue
            multa = self.multa_rescisao(c, dia)
            self._encerrar(c, ds, 'empresa (corte de verba)')
            if multa:
                c['pagamentos'].append({'data': ds, 'valor': multa, 'status': 'pendente', 'tipo': 'multa'})
            self.msg('rescisao_empresa', c['empresa'], ds, posicao=pos_txt(c['slot']), valor=fmt_eur(multa))

    def rescindir(self, contrato_id):
        """O clube rompe o contrato e paga a multa combinada (sobre o valor restante)."""
        c = next((x for x in self.s['contratos'] if x['id'] == int(contrato_id)), None)
        if not c or c['status'] not in ('ativo', 'assinado'):
            raise ValueError('Esse contrato não está ativo.')
        hoje = self.hoje(); ds = d2s(hoje)
        multa = self.multa_rescisao(c, hoje) if c['status'] == 'ativo' else \
            int(round((c.get('clausulas') or {}).get('multa_pct', 30) / 300 * c['valor'] / 50_000) * 50_000)
        self._encerrar(c, ds, 'clube')
        if multa:
            self.s['multas'].append({'id': self._id(), 'empresa': c['empresa'], 'valor': multa, 'data': ds,
                                     'status': 'pendente'})
        e = self.s['empresas'].get(c['empresa'])
        if e:
            e['bloqueio_ate'] = d2s(hoje + dt.timedelta(days=180))
        self.msg('rescisao_clube', c['empresa'], ds, posicao=pos_txt(c['slot']), valor=fmt_eur(multa))
        return multa

    # ---------- ações do usuário ----------
    def aceitar(self, oferta_id):
        o = self._oferta(oferta_id)
        if o['status'] != 'aberta':
            raise ValueError('Essa proposta não está mais aberta.')
        velho = None
        if o.get('substitui'):
            velho = next((c for c in self.s['contratos'] if c['id'] == o['substitui'] and c['status'] in ('ativo', 'assinado')), None)
            if velho:
                # a empresa nova paga a multa: o contrato antigo sai sem custo para o clube
                self._encerrar(velho, d2s(self.hoje()), 'clube (troca de patrocinador; a nova empresa pagou a multa)')
                self.msg('rescisao_clube', velho['empresa'], d2s(self.hoje()), posicao=pos_txt(velho['slot']), valor=fmt_eur(0))
        if o['slot'] not in self.slots_livres(self.hoje()):
            raise ValueError('Essa posição já está ocupada por outro contrato.')
        if self.s['empresas'][o['empresa']]['setor'] in self.setores_ocupados(o['slot']):
            raise ValueError('Já existe um patrocinador do mesmo setor numa posição grande do uniforme (exclusividade).')
        o['status'] = 'aceita'
        hoje = self.hoje()
        inicio = max(s2d(o['inicio']), hoje)
        fim = _mais_anos(inicio, o['anos'])
        pags = [{'data': d2s(_mais_anos(inicio, i)), 'valor': o['valor'], 'status': 'agendado'}
                for i in range(o['anos'])]
        c = {'id': self._id(), 'empresa': o['empresa'], 'slot': o['slot'], 'valor': o['valor'], 'anos': o['anos'],
             'inicio': d2s(inicio), 'fim': d2s(fim), 'status': 'assinado', 'pagamentos': pags,
             'clausulas': dict(o.get('clausulas') or {'desempenho': False, 'multa_pct': 30}),
             'escala': 1.0, 'inclinacao': SLOTS[o['slot']].get('inclinacao_padrao', 0), 'cores': {f: 'auto' for f in FAMILIAS}}
        self.s['contratos'].append(c)
        # outras ofertas para a mesma posição deixam de valer
        for x in self.s['ofertas']:
            if x is not o and x['slot'] == o['slot'] and x['status'] in ('aberta', 'aguardando'):
                x['status'] = 'cancelada'
        self.msg('boas_vindas', o['empresa'], d2s(hoje), posicao=pos_txt(o['slot']), valor=fmt_eur(o['valor']),
                 anos=anos_txt(o['anos']), inicio=fmt_data(inicio))
        self._dia_checar_inicio(c)
        return c

    def _dia_checar_inicio(self, c):
        hoje = self.hoje()
        if s2d(c['inicio']) <= hoje:
            c['status'] = 'ativo'
            for pg in c['pagamentos']:
                if s2d(pg['data']) <= hoje:
                    pg['status'] = 'pendente'
            self.s['eventos'].append({'tipo': 'kits', 'data': d2s(hoje)})

    def recusar(self, oferta_id):
        o = self._oferta(oferta_id)
        o['status'] = 'recusada'

    def pedir_mais(self, oferta_id, pct, clausulas=None, anos=None):
        o = self._oferta(oferta_id)
        if o['status'] != 'aberta':
            raise ValueError('Essa proposta não está mais aberta.')
        hoje = self.hoje()
        o['pedido'] = int(round(o['valor'] * (1 + pct / 100) / 50_000) * 50_000)
        o['clausulas_empresa'] = dict(o.get('clausulas') or {})
        if clausulas:
            o['clausulas_pedidas'] = {'desempenho': bool(clausulas.get('desempenho')),
                                      'multa_pct': int(clausulas.get('multa_pct', 30))}
        else:
            o['clausulas_pedidas'] = dict(o.get('clausulas') or {'desempenho': False, 'multa_pct': 30})
        for k in ('bonus_pct', 'competicoes'):        # o bônus por título continua na contraproposta
            if (o.get('clausulas') or {}).get(k):
                o['clausulas_pedidas'][k] = o['clausulas'][k]
        if anos:
            o['anos_pedidos'] = int(anos)
        o['status'] = 'aguardando'
        o['rodadas'] += 1
        r = random.Random(_seed('resp', o['id'], o['rodadas']))
        o['resposta_em'] = d2s(hoje + dt.timedelta(days=r.randint(2, 7)))

    def procurar(self, empresa, slot, valor, anos, clausulas=None):
        hoje = self.hoje()
        if slot not in self.slots_livres(hoje):
            raise ValueError('Essa posição já está ocupada.')
        e = self.s['empresas'][empresa]
        if not self.elegivel(empresa):
            raise ValueError(f'A {empresa} só atua no Brasil e não patrocina clubes de fora. Procure uma marca mundial.')
        if e.get('bloqueio_ate') and s2d(e['bloqueio_ate']) > hoje:
            raise ValueError(f'A {empresa} pediu um tempo antes de voltar a negociar.')
        if any(o['empresa'] == empresa and o['status'] in ('aberta', 'aguardando') for o in self.s['ofertas']):
            raise ValueError(f'Já existe uma negociação em andamento com a {empresa}.')
        r = random.Random(_seed('procura', empresa, d2s(hoje)))
        o = {'id': self._id(), 'empresa': empresa, 'slot': slot, 'valor': int(valor), 'pedido': int(valor),
             'anos': int(anos), 'inicio': d2s(hoje), 'validade': d2s(hoje + dt.timedelta(days=30)),
             'status': 'aguardando', 'origem': 'clube', 'criada': d2s(hoje), 'rodadas': 1, 'porte_ok': True,
             'resposta_em': d2s(hoje + dt.timedelta(days=r.randint(3, 8))),
             'clausulas_pedidas': {'desempenho': bool((clausulas or {}).get('desempenho', False)),
                                   'multa_pct': int((clausulas or {}).get('multa_pct', 30))}}
        cs = self.competicoes_do_ano()
        if cs:
            o['clausulas_pedidas'].update(bonus_pct=BONUS_BASE_PCT, competicoes=cs)
        self.s['ofertas'].append(o)
        return o

    def _oferta(self, oid):
        for o in self.s['ofertas']:
            if o['id'] == int(oid):
                return o
        raise ValueError('Proposta não encontrada.')

    def _responder(self, o, dia):
        ds = d2s(dia)
        e = self.s['empresas'][o['empresa']]
        pers = e['personalidade']
        atr = self.atratividade()
        justo = self.valor_justo(o['empresa'], o['slot'], atr)
        pedido = o['pedido']
        razao = pedido / justo
        # custo das cláusulas para a empresa
        pd, pm = PREF_CLAUSULAS[pers]
        cp = o.get('clausulas_pedidas') or o.get('clausulas') or {'desempenho': pd, 'multa_pct': pm}
        k = 0.5 if pers in ('agressiva', 'oportunista') else 0.2
        if pd and not cp['desempenho']:
            razao += 0.15 if pers in ('agressiva', 'oportunista') else 0.08
        elif not pd and cp['desempenho']:
            razao -= 0.03
        razao += (cp['multa_pct'] - pm) / 100 * k
        anos_ped = o.get('anos_pedidos', o['anos'])
        if anos_ped > o['anos'] and pers == 'oportunista':
            razao += 0.05
        r = random.Random(_seed('decide', o['id'], o['rodadas'], ds))
        tol = {'agressiva': 1.08, 'paciente': 1.18, 'fiel': 1.15, 'oportunista': 1.05}[pers]
        if atr < PORTE_MIN_ATR[e['porte']] or e['setor'] in self.setores_ocupados(o['slot']):
            p_aceita = 0.0
        else:
            p_aceita = max(0.0, min(0.95, 1.0 - (razao - 1.0) / (tol - 1.0 + 1e-6) * 0.6))
            if razao <= 1.0:
                p_aceita = 0.9
        v = dict(posicao=pos_txt(o['slot']), pedido=fmt_eur(pedido), anos=anos_txt(o['anos']))
        if o['origem'] == 'clube' and o['rodadas'] == 1:
            if r.random() < p_aceita:
                o['clausulas'] = dict(cp)
                o['valor'] = pedido; o['status'] = 'aberta'; o['validade'] = d2s(dia + dt.timedelta(days=14))
                self.msg('resposta_procura_sim', o['empresa'], ds, o['id'], valor=fmt_eur(pedido),
                         validade=fmt_data(dia + dt.timedelta(days=14)), **v)
                self._anexar_clausulas(o['clausulas'])
            else:
                o['status'] = 'recusada_empresa'
                e['bloqueio_ate'] = d2s(dia + dt.timedelta(days=45))
                self.msg('resposta_procura_nao', o['empresa'], ds, o['id'], valor=fmt_eur(pedido), **v)
            return
        x = r.random()
        if x < p_aceita:
            o['clausulas'] = dict(cp); o['anos'] = anos_ped
            o['valor'] = pedido; o['status'] = 'aberta'; o['validade'] = d2s(dia + dt.timedelta(days=10))
            self.msg('contraproposta_aceita', o['empresa'], ds, o['id'], valor=fmt_eur(pedido),
                     validade=fmt_data(dia + dt.timedelta(days=10)), **v)
            self._anexar_clausulas(o['clausulas'])
        elif x < p_aceita + 0.55 and o['rodadas'] < 3:
            novo = int(round((o['valor'] + (pedido - o['valor']) * r.uniform(0.3, 0.6)) / 50_000) * 50_000)
            o['valor'] = max(novo, o['valor']); o['status'] = 'aberta'
            o['validade'] = d2s(dia + dt.timedelta(days=10))
            # nas cláusulas, a empresa cede em algumas e volta à preferência dela em outras
            o['clausulas'] = {'desempenho': cp['desempenho'] if r.random() < 0.5 else pd,
                              'multa_pct': cp['multa_pct'] if r.random() < 0.5 else int(round((cp['multa_pct'] + pm) / 20) * 10)}
            if o['clausulas']['multa_pct'] not in MULTAS:
                o['clausulas']['multa_pct'] = min(MULTAS, key=lambda m: abs(m - o['clausulas']['multa_pct']))
            o['anos'] = anos_ped if r.random() < 0.6 else o['anos']
            self.msg('contraproposta_meio', o['empresa'], ds, o['id'], valor=fmt_eur(o['valor']),
                     validade=fmt_data(dia + dt.timedelta(days=10)), **v)
            self._anexar_clausulas(o['clausulas'])
        else:
            o['status'] = 'recusada_empresa'
            e['bloqueio_ate'] = d2s(dia + dt.timedelta(days=45))
            self.msg('contraproposta_recusada', o['empresa'], ds, o['id'], **v)

    # ---------- dinheiro ----------
    def pagamentos_pendentes(self):
        out = []
        for c in self.s['contratos']:
            for pg in c['pagamentos']:
                if pg['status'] == 'pendente':
                    out.append((c, pg))
        return out

    def contratos_ativos(self):
        return [c for c in self.s['contratos'] if c['status'] == 'ativo']
