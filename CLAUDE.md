# App Carreira PES 2021 · mapa rápido

Leia isto antes de abrir arquivos. Para achar uma função, rode `python3 ferramentas/indice.py <termo>`.
Ele mostra arquivo:linha de cada def/class/constante que bate, sem precisar ler os arquivos inteiros.

O usuário não programa. Responda em português, sem jargão. Uso pessoal/offline: não precisa de avisos de marca.
Depois de publicar, lembre o usuário de reiniciar o app com o botão ⏻.
Sempre diga se é preciso REINSTALAR o app do celular: só quando algo em `android/` mudou (o APK novo sai no release `android`; como a assinatura muda a cada build, ele precisa desinstalar o antigo antes). Mudanças em `web/` e `app.py` chegam ao celular sozinhas.

## Onde está cada coisa

| Assunto | Arquivo |
|---|---|
| Servidor, leitura do save, API `/api/...`, view para a tela | `app.py` (classe App: `tick`, `ler_elenco`, `aplicar_creditos`, `view`, `carreira_view`; rotas no fim) |
| Interface (uma página: HTML+CSS+JS) | `web/index.html`. Aba Sistema: `rSistema()`; capitão/batedores: `rBola()`. Funções `rXxx()` desenham cada aba; `api()` chama o servidor. Visual vertical = bloco CSS "visual 4.0" no fim do `<style>`; o menu `#nav` fica no fim do body, fixo na LATERAL ESQUERDA (104 px, bloco CSS "4.7" no fim do `<style>`); sub-abas `.tabs2` quebram linha. |
| Ler/gravar o save (dinheiro, elenco, energia, contratos) | `core/savedata.py` (classe `Career`) e `core/pescrypt.py` (cripto) |
| Escalação/formação do plano de jogo | `core/escalacao.py` |
| Súmulas e partidas da temporada | `core/sumulas.py`, `core/campeonatos.py` |
| Ficha dos jogadores (EDIT), juniores | `core/jogadores.py` |
| Patrocínio: mercado, ofertas, contratos | `core/sim.py`, `core/presidente.py`, `core/mensagens.py` |
| Uniformes/kits, limpeza, detecção | `core/kits.py`, `core/limpeza.py`, `core/detector.py`, `core/estudio.py`, `core/times.py`, `core/ftex.py` |
| Coletiva: perguntas (só texto) | `core/coletiva_perguntas.py` |
| Coletiva: escolha das perguntas, reações | `core/gestao.py` (`coletiva_nova`, `_situacoes`, `responder`, `REACAO`) |
| Jornalistas, matérias, intros da coletiva | `core/imprensa.py` |
| Torcida, redes sociais, notícias | `core/mundo.py`, `core/vozes.py`, `core/textos.py`, `core/assessor.py` |
| Departamento médico, energia, programa de recuperação | `core/medico.py` |
| Estrutura do clube (obras), marca, gramado | `core/estrutura.py` |
| Diretoria, emprego, carreira do técnico | `core/diretoria.py`, `core/diretor.py`, `core/tecnico_carreira.py` |
| Foto/cena da coletiva | `core/tecnico.py`, `core/cena.py` |
| Visual no estádio via Sider (faixas, gramado) | `core/ingame.py` |
| Mercado: auxiliar, diretor de futebol, propostas, janelas, Europa | `core/mercado.py`; reações `core/mercado_reacoes.py` (imprensa com números) e `core/mercado_torcida.py` (torcida sem números) |
| Finanças reais dos clubes (índice de poder, caixa por janela) | `core/financas_clubes.py` + `core/clubes_financas_2025.json` |
| Comissão técnica: relatório pós-jogo, adversário, preleção, metas, base | `core/comissao.py` |
| Gestão do elenco: renovação, empréstimo, insatisfeitos, conversa, histórico | `core/gestao_elenco.py` |
| Pressão por vendas, planejamento, protestos/festa, convocação | `core/clube_eventos.py` |
| Prêmios da liga (craque da rodada, artilharia, seleção) | `core/premios.py` |
| Cópia do save para o GitHub privado (análise a distância) | `core/copia_remota.py` (repo yannespza/carreira-pes21-saves: `saves/AAAA-MM-DD/HHMMSS_<arquivo>.pesz`, uma versão por gravação; na virada da semana ficam só as 2 mais recentes de cada save e o histórico do repo recomeça). Abrir/comparar/montar no /tmp/sim: `ferramentas/saves_remotos.py` |
| Aba Jogo (dia de jogo): clima/torcida no Sider, dossiê, tribunal, fadiga, viagem, bilheteria | `core/matchday.py` (force_weather.ini do StadiumServer, crowd_behavior.ini/crowd_standings.csv), `core/cidades.py` (cidade/altitude por nome), `core/dossie.py`, `core/tribunal.py`, `core/fadiga.py`, `core/forca.py` (AppCarreiraForca.lua: soma força no MATCH_INFO+0x20/+0x28 como o Dynamic_Difficulty), `core/bilheteria.py`; app: `App.matchday_atualizar`, `fadiga_atualizar`, `tribunal_dossie`; UI `rJogo()`/`JOGO_R` |
| Formações do patch (catálogo do EDIT, 628 B por time) e gravar formação | `escalacao.catalogo`, `escalacao.gravar_formacao` (tipo de gravação `formacao`, passa pelo espaço de teste); UI `escTrocarForm`, `papelZona`, `hungaro` |
| Aba História: museu permanente, hall da fama, carrascos, olheiros, análise | `core/museu.py` (state['museu']), `core/olheiros.py`; UI `rHist()`/`HIST_R` |
Esses módulos são chamados em `App.mercado_processar` e `App.extras_processar`; a tela recebe `extras_view()`.
Nenhum deles grava no save (troca de clube, renovação e empréstimo esperam o teste no PC).

## O save (ML0000000X), já decriptado com `pescrypt.decrypt(raw).data`

- Dinheiro em unidades de €100. Cotação do jogo: 4,3 R$/€. Bloco de finanças: `savedata.FIN`.
- Elenco: `savedata.elenco(data, team_index)`, com registros de 8 bytes.
- **Energia** (cansaço do plano de jogo): tabela de registros de 12 bytes: `pid u32 | energia u8 (255 = ciano/100%) | marca u8 | 0 u16 | nº u32`.
  Use `savedata.energia(data, pids)`; para gravar, use `Career.definir_energia` (por padrão só sobe). ATENÇÃO (teste de 14/11): o jogo RECALCULA esse valor ao carregar (minutos do último jogo + dias de descanso) e ignora o que for gravado; por isso `medico.GRAVAR_ENERGIA = False`. A estimativa fica em `App.energia_pct`.
- Contratos: registros de 48 bytes (nº, id, salário €100, rescisão €100, fim do contrato AAAA-MM-DD). Use `contratos_clube` (acha a tabela pela sequência mais longa, não depende da ordem do elenco; devolve também `fim`).
- Negócios do clube (4.12.0): `savedata.negociacoes(data, time)` — registros de 60 B com etapa (2 negociando, 4 acertado esperando a janela, 5 concluído), clubes de origem/destino, valor e data da mudança. O jogo desconta o dinheiro quando o negócio fecha e APAGA o registro depois da janela: o app guarda em `state['gestao']['negocios']` (`Gestao.negocios_lidos`). `savedata.historico_transferencias(data)`: histórico geral (36 B, ~100 mais recentes, todos os clubes). Clube no save = `(id << 14) | código` (máscara 0x3FFFFFFF); data = ano u16, mês u8, dia u8.
- Detalhes dos negócios e contratos: doc do projeto `claude/transferencias-no-save.md`.
- Lesões/suspensões (4.13.0): `savedata.afastados` (10 vagas de 20 B: dia, competição, motivo 1 lesão/4 expulsão), `savedata.mensagens_jogo` (caixa de mensagens, 80 B; 0x11 lesão com data de volta em +0x48, 0x1B proposta de clube) e `savedata.lesoes_jogo(data, hoje)` (só lesões atuais: a lista é histórico da temporada; vale a mensagem 0x11 com volta > hoje e sem 0x14 'recuperado' depois). App: `App._afastados_jogo` → `j['afastado_jogo']` e `propostas_jogo`. Gravar lesão do app no jogo (4.14.0): `savedata.preparar_lesao(data, pid, nreg, dia, volta, comp, codigo=2)` (vaga livre na lista + mensagem 0x11 na vaga do CONTADOR da caixa, u8 em início+0x5700 = próxima vaga, circular de 128; `savedata._caixa`; mensagem fora da conta o jogo ignora e sobrescreve; se já houver a mensagem, só troca a volta), `nreg` vem de `contratos_clube`; app `App.lesao_no_jogo(ev_id)` / `POST /api/dm/no_jogo`, tipo de gravação `lesao_jogo` (espaço de teste até confirmar). **Dias de lesão de verdade (4.14.4)**: bloco zlib no save (marca `20 11 09 12 00 00 00 00`; pedaços `[descomp BE][comp BE][próximo a partir da marca BE]`+zlib), ficha de 0x9C B por jogador: `nº | id | … | +0x5C clube | +0x60 fim contrato | +0x68 ff ff 00 00 | +0x70 dias que faltam`. `savedata.dias_lesao_jogo`, `preparar_dias_lesao` (recomprime o pedaço do MESMO tamanho com `_deflate_exato`). `lesoes_jogo` usa esse contador. **Seta de condição (4.15.0)**: mesma ficha, u16 em id+0x74, bits 7-9 (0 ↓ … 4 ↑), conferida 30/30 com o plano de jogo; `savedata.setas_jogo`, `preparar_setas`, `_bloco_editar` (várias fichas, um pedaço recomprimido por vez). `App.sincronizar_jogo` leva sozinho ao jogo as lesões do DM e os efeitos de `gestao.moral_ajuste` ainda sem `jogo` (`gestao.moral_para_jogo`); `CFG['sincronizar_jogo']=False` desliga. Códigos de diagnóstico (conferidos 03/12): 2 entorse de tornozelo, 4 inflamação muscular, 5 estiramento muscular, 6 lesão no ligamento, 7 fratura, 8 tendão de Aquiles rompido, 9 ligamento rompido; 0,1,3,10,11 = "unknown". `medico.codigo_jogo(ev)` escolhe por palavras do nome/texto; `medico.NOMES_JOGO`. Taxa de transferência da temporada: `App._taxa_transf` (bate com o jogo). Sócios no save: u32 em 0xb629a4 (não usado). Contador de tempo de jogo (24 B, −1 jogou / +1 ficou fora) ainda não usado. Doc: `claude/lesoes-fadiga-no-save.md`.
- NUNCA estime valor de transferência pela variação do orçamento (o dinheiro sai no dia do acerto, não na chegada).
- Formação ativa: lista −0x1E0.
- Partidas: registros 0x254 (`sumulas`).
- Propostas de emprego ao técnico (jogo): `savedata.ofertas_tecnico` — u32 em FIN − 0x7C6D8 (14 vagas): (id do clube << 14) | código; 0xFFFFFFFF vazia.
- Uniformes: `App.kits_conferir` regrava se o patch trocar as texturas (`state['kits_arquivos']` = tamanho e data de cada variação).
- Tabela de jogadores do clube: registros 0x170 (`jogadores.juniores`).
- Detalhes completos: doc do projeto `claude/plano-de-jogo-no-save.md`.
- Estrutura do arquivo EDIT (Team-Player 284 B, plano de jogo 628 B, ficha 240 B): doc do projeto `claude/edit-file-wiki-pes2021.md`. Para procurar a tabela Team-Player num save: `ferramentas/achar_team_player.py`.

## Segurança das gravações (4.2.0) · contrato para outros modelos
Não reescreva a parte binária (`pescrypt.py`, `savedata.Career.write`, `escalacao.py`); use as funções abaixo.
- `savedata.TRAVA(caminho) -> motivo|None`: definida em `App.trava_gravacao`; bloqueia `Career.write` com partida ao vivo
  (`live_match_data.json` status `ao_vivo` < 90 s). Gravar com o PES aberto no menu é permitido e testado (vale ao recarregar).
- `Career.write(backup_dir, log, motivo)`: backup `data/backups_save/ML_<mtime>.bak` + ficha `.bak.json` (arquivo, carreira,
  data do jogo, motivos). `savedata.listar_backups`, `savedata.restaurar_backup` (guarda o atual antes). Mantém 15.
- `App.exigir_jogo_fechado(oque)`: restaurar e criar espaço de teste.
- Espaço de teste: `App.criar_slot_teste('ML0000000X')`, `voltar_slot_principal`, `no_slot_teste()`. CFG `slot_teste`,
  `slot_principal`. Ficha do app separada: nome da carreira + `TESTE_SUFIXO` (' - TESTE').
- Gravação nova ainda não testada no jogo: chame `App.gravacao_liberada('<tipo>')` (só passa no espaço de teste até
  `CFG['gravacoes_confirmadas']` ter o tipo; botão "Funcionou no jogo" → `/api/sistema/confirmar`). Tipos: `bola_parada`.
- Capitão e batedores: `escalacao.ler_bola_parada / gravar_bola_parada` (lista de escalação + 0x28: falta longa, curta,
  2ª, escanteio esq., dir., pênalti, 3 que sobem, capitão em +0x31; valores = vaga no elenco, 0xFF vazio).
- Painel pré-jogo: `App.briefing_texto/briefing_gravar` → `<pasta_jogo>\GOGOSZ\AppCarreira\briefing.txt` (texto UTF-8);
  `AppCarreiraAoVivo.lua` 1.5 mostra no `overlay_on`. Aba Sistema: `GET /api/sistema` (`App.sistema_view`).
- Jogo aberto (4.17.0, `core/jogovivo.py`, módulo `AppCarreiraJogo.lua` 0.3): base = RDI guardado pelo desvio do orçamento (menu Negociações). Orçamento em base+0x16ECBF4 (e +0x10). Jogador: registro de 0x17C na memória, acha pelo PRIMEIRO par `u32 nreg | u32 id` no bloco (nreg de `contratos_clube`); seta em id+0x117 bits 0-2, dias de lesão id+0x118 (33/33 conferidos). App: `vivo_lote(d_antes, setas, dias, dinheiro)` depois de gravar o save → fila `state['vivo_fila']` → `aplicar_jogo.txt` (id, sessao, orc_antes, linhas `c/s/d nreg id valor`) → resposta `aplicado_jogo.txt`; sinal `jogo_vivo.txt` (versao, sessao, hora_unix, base). O módulo recusa se <70% das setas/dias batem e o orçamento difere. 0.4: linha `b <hex antes> <hex depois>` troca um trecho (≥16 B) achado no bloco; usado na escalação (lista + 0x40 B, inclui o código do técnico; única na memória, save 0x18cd50 → memória +0xb18fdc). `escalacao_processar` roda logo depois de lesão aplicada. Lesão só com o contador de dias (sem mensagem) entra em `lesoes_jogo(..., pids, team_id)`. 0.5 (4.17.3): a escalação do bloco do ML NÃO é a que a tela usa; `App.vivo_escalacao(d_antes, motivo)` manda também o plano vivo: linhas `e <escalação antiga 40 B>` + `r <rel> <antes> <depois>` (0 escalação, −0x1E0 formação ativa 33 B, +0x28 batedores/capitão); o módulo varre regiões privadas RW (VirtualQuery via ffi) com `memory.search`, grava só onde todos os trechos antigos batem, guarda o endereço (`cache_plano`) e despeja `plano_achados.bin` (u64 endereço, u64 início, u32 tamanho, bytes). Resposta tem `plano procurando` e depois `plano gravados N/M`. Teste 4.17.3: só achou strings do próprio Lua (cabeçalho de string LuaJIT antes; troca de trecho formação+escalação virava um plano falso) → 0.6 não manda mais esse trecho e varre também MEM_IMAGE/MEM_MAPPED (proteções 0x04/0x08/0x40/0x80); a linha do achado traz o tipo (priv/map/img). Teste 4.17.4: escalação ao vivo FUNCIONOU (achados reais: 0x31e4b18 heap 'time 33' e um dentro do bloco grande do ML ~base+0x22736d8; buffers de menu gamePlan.bin com só escalação+batedores); a formação escrita a −0x1E0 do plano NÃO apareceu na tela. 0.7: linha `f <tática antiga 99 B> <formação nova 33 B>` procura a 1ª formação antiga em toda a memória, grava onde os 99 B batem (exclui o próprio string do Lua via ffi.cast const char*) e despeja `formacao_achados.bin`. Teste 4.17.5: formação ao vivo FUNCIONOU (achados ok: um no heap baixo ~0xe4xxxxxx, a cópia do save no bloco do ML base+0xca5b4c e o plano real ~0x7ff4fcxxxxxx), mas a escalação na memória estava noutra ordem que a do save (âncora por escalação falhou) → jogadores fora de posição. 0.8: `f <tática 99> <formação 33> <escalação 40> <batedores 10>`; acha o plano pela tática, grava formação e, se +0x1E0 tiver o mesmo conjunto de 40 vagas (`mesma_lista`), grava escalação e batedores (+0x208); cache `cache_form`. App manda só `f` quando o módulo é ≥0.8. **Confirmado no PES em 03/12 (4.17.6): formação + escalação ao vivo certas (3-4-3 e 4-3-3 com cada jogador na posição do app).** Caixa de mensagens e lista de afastados NÃO foram achadas na memória.
- 4.18.0: `escalacao_processar` só ajusta para afastados NOVOS (`state['escalacao_afastados']`), `escalacao.ajustar(..., sair=novos)`; o tick dispara quando aparece afastado novo. Programa de recuperação/energia gravada removidos (medico.RECUPERACAO etc.). Memória (cópia de 03/12): no registro 0x17C, id+0x108 = fim do contrato (33/33 com o save), id+0x12C = salário em €100, id+0x116 bits 0-6 = energia atual em % (100 descansado, 91 quem jogou) — candidatos a renovação e recuperação com efeito real.
- 4.19.0 (módulo 0.10): `dica_base.txt` (orc/orc2/teto do save) → módulo acha a base sem Negociações (procura "orc2+teto" em regiões ≥ TAM e confere orc em base+ORC). `ler_jogo.txt` (linhas `j nreg id`) → `estado_jogo.txt` a cada ~5 s (`j id seta dias energia fim salario`, `orc=`), lido em `App.vivo_leitura`. Comandos novos: `n nreg id %` (energia id+0x116), `k nreg id AAAAMMDD sal€100` (contrato id+0x108/+0x12C). Versão do módulo comparada como tupla (0.10 > 0.9). `medico.RECUPERACAO`/`recuperar_vivo`/`sem_ritmo_vivo` (state['energia_vivo']) → `App._energia_programa`. `savedata.tempo_jogo` → j['tempo_jogo'] (≥45 = insatisfeito em `checar_insatisfacao`). Renovação: `gestao_elenco.indicar_renovacao` + `decidir_renovacao` → `App.renovacoes_no_jogo` (`savedata.preparar_contrato`: tabela 48 B + ficha zlib +0x60) + `vivo_lote(contratos=...)`.
- 4.21.0 (módulo 0.11): a tabela de TODOS os jogadores do ML começa na própria base (registros 0x17C, nº em +0x2C = índice, ~15.850). `ler_todos.txt` → `todos_jogadores.bin` (24 B: id, time u32 (>>14 = id do clube; 0xFFFFFFFF sem clube), valor €100, salário €100, fim, dias, flags transf/empr/listado, seta, energia); `jogovivo.pedir_todos/ler_todos`; `App.todos_jogo_atualizar` → `self.todos_jogo` → `pool_mercado` usa valor_jogo/salario_jogo/na_lista/dias_lesao. Valor 0 para a maioria (o jogo só calcula alguns): cai na estimativa.
- Troca de clube no mesmo save (proposta aceita no jogo): `App._trocou_de_clube` (estado novo pelo `career_state_path` com id do clube; antigo ganha `saida`; `st['assumiu']`).
- Público: `matchday.bloco_torcida(..., publico)` escreve `[team:ID] base_home/base_away` no crowd_behavior.ini (GOGOSZ) a partir de `App._publico_prox` (bilheteria + humor). Energia de jogo: `fadiga_atualizar` põe teto 80/90 em `state['energia_vivo']` no dia do jogo.
- Pesquisa de módulos Lua: doc do projeto `claude/modulos-lua-uteis.md`. crowd_attendance.lua do patch é ofuscado; injury_mod.lua usa `memory.search_process`.
- 4.22.0 limpeza: `limpeza._direcao_caixa` (orientação das listras por pulos periódicos), `_periodico`, `_perfil_interno` (linhas/colunas com guarda de dominância), `_separar_escudo`, `_juntar_palavras`, regra "texto" contra falso desenho. Teste: `/tmp/kt/teste_limpa.py`. Posições aprendidas globais: `core/posicoes_aprendidas.json` + `data/posicoes_aprendidas.json` (times.aprender; aplica com ≥2 clubes, marca `aprendido_de`). Patrocínio por região: `sim.MERCADOS`/`mercado_ok(nome, e, pais, uf, regiao)` usado em `Engine.elegivel`.
- 4.24 data ao vivo: módulo 0.12 recebe `d <âncora>` em ler_jogo.txt (`jogovivo.ancora_data`: ano u16 + dias do ano u16 + 0 + ano; save 0xacc616, data em +6) e devolve `data=`/`datas=` em estado_jogo.txt; `App.avanco_vivo` anda o app (engine.avancar + carreira_processar com `_CarNaData`), `state['data_vivo']` impede o save mais antigo de voltar o calendário (tick e `Engine.avancar`). Ainda precisa do teste no PC.
- 4.25 `core/mundo_vivo.py`: transferências do mundo (save `historico_transferencias` + diff da tabela `todos_jogo`), vitrine (flag listado), desfalques do adversário, contratos terminando (filtra por `mercado.viabilidade`), patrimônio/folha; `App.mundo_vivo_processar/mundo_vivo_view`; `custo_estimado` fica mais barato com contrato acabando (`ctx['hoje']`).
- 4.26 `core/mecanicas.py`: clube formador (5%, `formados` = juniores vistos), revenda (20%, `mercado.revenda_pedida`, aprovar com `revenda`), empresário, semana de clássico (+12 de público, bônus). Receitas = `App._receita` (débito negativo).
- 4.27 AoVivo 1.6: `avisos.txt` (mensagens não lidas + conselho do intervalo, `App.avisos_texto/_conselho_intervalo`).
- 4.28 painel Hoje (`hojeItens`), `core/piloto.py` (renovação/coletiva/bilheteria), campanhas de sócio e receita mensal (`bilheteria.campanha/receita_mensal`), celular (`CFG['celular']`+`celular_token`, servidor em 0.0.0.0, `_permitido`, QR em `web/qrcode.js`), menos abas (Mensagens dentro de Mídia, Finanças dentro de Comercial: `NAVPAR`).
- Teste no /tmp/sim: para parar o servidor use `pkill -f "^python3 app.py"` (o padrão "app/app.py" não pega e o comando inteiro pode se matar).
- 4.29 transferência EXPERIMENTAL (tipo de gravação `transferencia`, só no espaço de teste até confirmar): `savedata.preparar_negocio_ids` escreve um negócio etapa 4 (acertado) numa vaga livre da tabela de 60 B (`_negocio_tabela`), copiando os campos desconhecidos de um negócio de verdade do mesmo tipo (+18 = 1 venda / 0 compra); nº de registro e código do clube vêm das fichas do bloco zlib (`nreg_e_clube`, `clubes_crus`: +0x5C de cada ficha de 0x9C). `App.transferencias_no_jogo` grava compras 'acertada/pronta' e vendas 'aprovada/pronta' para o dia seguinte (janela aberta) ou a abertura, e lança o dinheiro (débito/receita). Precisa de pelo menos um negócio feito pelo jogo no save (modelo). Empréstimo ainda não.
- 4.29 PWA: `/manifest.webmanifest` (start_url com o código do celular), `web/sw.js` (só aviso de PC desligado: `web/offline.html`), ícones `web/icone-192/512.png`; estáticos liberados sem código em `do_GET` (`livres`).
- 4.30: módulo 0.13 comando `v nreg id deslocamento máscara 0/1` (bandeiras do registro 0x17C; lista de transferências = id+0x11A bit 1) → `App.lista_venda_sincronizar` (mercado.listados ↔ jogo); `comissao.prelecao_efeito` (seta dos titulares antes do jogo, uma vez por jogo); `mecanicas.forca_nossa` (torcida/clássico/vestiário/carta do dossiê → impulso do nosso time no forca.txt); `App.ajustar_salario` (±10%, `preparar_contrato` + vivo 'k'), `App.rescindir` (EXPERIMENTAL, tipo `rescisao`), `App.capitao_sugestao` + `/api/escalacao/capitao`; gramado ruim aumenta lesão muscular (`_fator_gram` em fadiga); `App._opiniao_proposta` (propostas do PES); Ranking/Temporadas dentro de Carreira do técnico; linha do tempo escondida.
- 4.31: app Android em `android/` (WebView, `MainActivity.java`; abre o link http://<ip>:8775/?k=… pelo QR ou colado), montado pelo GitHub Actions (`.github/workflows/android.yml`, release `android`, asset `CarreiraPES21.apk`, assinatura de debug do próprio runner: atualizar pode pedir desinstalar). Celular: bloco CSS "4.31" no `@media(max-width:700px)` (nada mais largo que a tela). Teste: `/tmp/sim/ui_mob.py` lista o que passa da largura em cada aba.
- 4.32 `core/janela_pes.py` (Windows, ctypes): `tirar_borda` acha a maior janela do PES2021.exe, tira WS_CAPTION/THICKFRAME e estica no monitor dela; `vigiar` (thread do main) refaz a cada 3 s com `CFG['pes_sem_borda']`; `estado` → `sistema_view()['janela_pes']`; rota `/api/sistema/pes_sem_borda`; UI `pesBox()`. Exige PES em modo Janela no Settings.exe (o usuário tem um 2º monitor vertical para o app).
- 4.33 (teste de 03/12): crédito levado ao jogo aberto marca as parcelas `pg['vivo']` fila/ok (`_vivo_pags`, lote['pags']); `verificar_creditos` confirma as 'ok' (o save do jogo traz só o orçamento, não a receita de patrocínio → antes recreditava a cada save). Ficha do espaço de teste usa `CFG['slot_teste_nome']` (o PES renomeia o save do slot). `transferencias_no_jogo` só grava com o PES fechado (gravado com a carreira aberta o jogo nunca viu o negócio). Rescisão desligada (contrato vencido no meio da temporada não libera). Lista de transferências: bit id+0x11A sozinho NÃO põe na lista do PES; `lista_venda_no_jogo` agora False por padrão e não tira o que o jogo listou. janela_pes: no máximo 3 tentativas por janela.
- Ainda NÃO feito: empréstimos no jogo (falta um empréstimo feito pelo menu no save para servir de modelo); confirmar no PC a data ao vivo, a transferência, a rescisão e a lista de transferências.
- Versão: cada publicação vai direto para o PC do usuário; marque etapas concluídas com `git tag`.

## Lua do Sider do patch (conferido no debug_log.txt do jogo)
- NÃO existe `pcall`/`xpcall`/`require`; existem `ffi`, `memory`, `match`, `io`, `log`, `os`, `bit`, `zlib`, `fs`.
- `ctx.mis` chega como userdata: use `ffi.cast("char*", ctx.mis)` (como o Dynamic_Difficulty). `memory.read(numero, n)` funciona.
- Pesquisa de memória encerrada (21/11): busca de estatísticas (captura v1–v5), estatísticas por print com IA e o leitor de memória saíram no 4.11.0. Na inicialização o app tira `AppCarreiraCaptura.lua` e `AppCarreiraMemoria.lua` do jogo (`ingame.remover_modulo`). `AppCarreiraAoVivo.lua` não grava mais sondas nos gols (`m.sondar_gols = false`).

## Removido no 4.11.0 (não recriar sem o usuário pedir)
- IA/Ollama (coletiva com resposta escrita, leitura de prints). A coletiva é só de respostas prontas (`core/coletiva_perguntas.py`, com o banco `EXTRA`).
- Ids de listas cortadas: use `gestao.novo_id(lista, prefixo)`; contar `len(lista)` repetia ids (bug das coletivas depois da 30ª).

## Gravações no save

Toda gravação passa por `App.aplicar_creditos()`. Ela junta as pendências e grava uma vez, com backup em `data/backups_save`:
- créditos de patrocínio;
- multas;
- `state['debitos']` (gastos do app);
- `state['energia_pend']` (só sobe);
- `state['energia_set']` (valor exato, volta de lesão).

Para criar um gasto novo, coloque um `{'valor', 'motivo', 'status': 'pendente'}` em `debitos` e chame `aplicar_creditos`.

## Fluxo de trabalho

1. **Teste** em `/tmp/sim`: copie `core/ web/ app.py` para `/tmp/sim/app/` e rode `python3 /tmp/sim/rodar.py`. Ele lê os saves de `/tmp/sim/saves/10000002/save/`. Teste a interface com playwright (`/tmp/sim/ui_*.py`).
2. **Versão**: atualize `versao.txt` e acrescente a nota em `LEIA-ME.txt`.
3. **Publicar**: faça `git commit` e `git push` em `origin` (github.com/yannespza/Carreira-PES21). O app do PC se atualiza sozinho pelo GitHub. Só os itens de `ARQUIVOS_CODIGO` em `app.py` são baixados.
4. **PC do usuário**: `F:\PES2021_GOGOZS PATCH4\App Carreira`. Saves em `%USERPROFILE%\OneDrive\Documents\GOGOSZ\eFootball PES 2021 SEASON UPDATE\10000002\save`. A carreira ativa é a do slot 7, arquivo `ML00000006`.
