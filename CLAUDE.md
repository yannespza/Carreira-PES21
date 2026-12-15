# App Carreira PES 2021 · mapa rápido

> **RAMO `ultimate` = versão 5.x (GOGOSZ Ultimate), em MODO SÓ LEITURA.** A 4.52.1 (patch antigo) fica congelada na `main`.
> Publicar a 5.x: `git push origin HEAD:ultimate` (o app 5 atualiza por `RAMO = 'ultimate'` em app.py). Nunca mande a 5.x para a `main`.
> `core/so_leitura.py` recusa qualquer escrita na pasta do jogo e dos saves (a pasta do app fica liberada);
> `aplicar_so_leitura()`/`SO_LEITURA_DESLIGA`/`SO_LEITURA_ROTAS` em app.py desligam na origem o que grava.
> Instalado no PC em `F:\GOGOSZ ULTIMATE 2027\_mods_app\App Carreira 5` (atalho "Carreira PES 21 Ultimate").
> Moeda do Ultimate: R$ = € x 6. Nomes de clubes vêm do save; nomes de jogadores ainda não (Database do patch cifrado).

Leia isto antes de abrir arquivos. Para achar uma função, rode `py ferramentas\indice.py <termo>`.
Ele mostra arquivo:linha de cada def/class/constante que bate, sem precisar ler os arquivos inteiros.

O usuário não programa. Responda em português, sem jargão. Uso pessoal/offline: não precisa de avisos de marca.
Depois de publicar, lembre o usuário de reiniciar o app com o botão ⏻.
Sempre diga se é preciso REINSTALAR o app do celular: só quando algo em `android/` mudou (o APK novo sai no release `android`; como a assinatura muda a cada build, ele precisa desinstalar o antigo antes). Mudanças em `web/` e `app.py` chegam ao celular sozinhas.

O histórico de versões e as descobertas do save/memória do jogo ficam em [docs/descobertas-save.md](docs/descobertas-save.md).

## O que é o projeto

App de carreira "administrativa" para o **PES 2021 com o GOGOSZ Patch Conmebol**, de uso pessoal e offline.
Ele lê o save da Master League sempre que o jogo salva e, em volta dele, simula patrocínios, mercado,
imprensa/coletiva, torcida, diretoria, departamento médico, comissão técnica etc. Quando precisa, grava
de volta no save (dinheiro, energia) e no jogo (logos nos uniformes via kitserver, faixas/clima via Sider).

Como é montado (não há framework nem build):
- **`app.py`**: servidor HTTP em Python puro (`ThreadingHTTPServer`, porta **8775**) com a API `/api/...`.
  Ao iniciar, abre a interface numa janela do navegador (`webbrowser`). Também cuida da atualização automática.
- **`core/`**: a lógica, um módulo por assunto (tabela "Onde está cada coisa" abaixo).
- **`web/`**: a interface, uma página só (`index.html` com HTML+CSS+JS) + PWA (`sw.js`, ícones, `offline.html`).
- **`android/`**: app Android mínimo (Java, `br.carreira.pes21`) que só abre o app do PC pelo Wi-Fi
  (`http://<ip-do-PC>:8775/?k=<código>`). Não tem lógica própria.
- **`ferramentas/`**: scripts de apoio para desenvolvimento (`indice.py`, `saves_remotos.py`, ...). Não vão para o PC do usuário.
- **`data/`**: configuração e tudo que o app gera no PC (carreiras, backups do save, versões antigas, logos).
  Só `data/config.json` está no repositório; o resto está no `.gitignore`.
- Versão atual: arquivo `versao.txt` (ex.: `4.52.1`). Notas de cada versão: `LEIA-ME.txt`.

## Como rodar localmente

Requisitos: Windows, Python 3 com o lançador `py`, e os pacotes `numpy`, `pillow` e `etcpak`.
Não há `requirements.txt` nem versão mínima de Python declarada; os `.bat` instalam esses três pacotes
(primeiro da pasta `wheels/`, se existir, senão da internet).

- **Primeira vez**: dois cliques em `Instalar.bat`. Instala os pacotes e cria o atalho "Carreira PES 21"
  (Área de Trabalho e Menu Iniciar) que abre o app com `pyw`, sem a janela preta.
- **Depois**: pelo atalho, ou `Abrir App.bat` (mostra a janela preta, útil para ver erros), ou na mão:
  ```
  py -m pip install numpy pillow etcpak
  py app.py
  ```
- A interface abre em `http://127.0.0.1:8775/`. Rodar `app.py` de novo com o app aberto só reabre a janela.
  Parâmetros: `--sem-navegador` (não abre janela), `--reiniciar` (usado depois de atualizar).
- Fechar de verdade: botão ⏻ no canto superior direito da interface.
- **Configuração**: `data/config.json` (pasta do jogo, do kitserver, dos saves, dos logos, arquivo do save,
  `time_id`, clube, nome do técnico). Os caminhos lá são os do PC do usuário; em outra máquina, ajuste-os.
- **Celular**: em Sistema > Celular o app passa a escutar em `0.0.0.0:8775` e mostra um código de 6 números
  e um QR code. O celular (navegador ou APK) precisa estar no mesmo Wi-Fi.
- Sem o jogo e sem saves o app não tem o que ler. Para testar sem tocar no save real, siga
  "Fluxo de trabalho" no fim deste arquivo (cópia dos saves numa pasta de teste).
- Não há testes automatizados nem linter configurados no repositório.

## Como publicar

Não há servidor nem loja: "publicar" é dar `push` na branch `main` de `github.com/yannespza/Carreira-PES21`.

**App do PC (app.py, core/, web/, recursos/...)**
1. Suba o número em `versao.txt` (formato `X.Y.Z`; o app compara número a número) e escreva a nota em `LEIA-ME.txt`.
2. `git commit` e `git push origin main`.
3. O app do usuário consulta o GitHub (API de commits; se ela recusar por limite, lê o `versao.txt` "raw";
   a resposta fica guardada 15 min). Se a versão do GitHub for maior, aparece o botão **Atualizar**.
4. Ao atualizar, ele baixa o zip do commit e troca **só** o que está em `ARQUIVOS_CODIGO` (em `app.py`):
   `app.py, versao.txt, Abrir App.bat, Instalar.bat, LEIA-ME.txt, core/, web/, recursos/`.
   A versão anterior fica em `data/versoes/` (guarda as 5 últimas). Arquivos `.py` que saíram de `core/` são retirados.
   Arquivo novo fora dessas pastas **não chega** ao PC: inclua-o em `ARQUIVOS_CODIGO` se precisar.
5. Peça ao usuário para reiniciar o app (botão ⏻) depois de atualizar.

Sem subir `versao.txt` o botão Atualizar não aparece, mesmo com código novo no GitHub.

**App Android (só quando algo em `android/` muda)**
- O workflow `.github/workflows/android.yml` roda em push na `main` que mexa em `android/**` (ou manualmente,
  em Actions > "App Android" > Run workflow). Ele monta `assembleDebug` (Java 17, Gradle 8.7, AGP 8.5.2) e publica
  `CarreiraPES21.apk` no release com a tag `android` do GitHub.
- É um APK *debug*, assinado com uma chave diferente a cada build: o usuário precisa **desinstalar o antigo**
  antes de instalar o novo. Mudanças em `web/` e `app.py` chegam ao celular sozinhas, sem reinstalar.

Pontos incertos/de atenção
- `data/config.json` está versionado com caminhos e nome pessoais; o `README.md` diz que dados ficam só no PC.
  Não é baixado pela atualização (não está em `ARQUIVOS_CODIGO`), então mudar esse arquivo no GitHub não afeta o PC.
- A pasta `wheels/` (pacotes offline) é citada pelos `.bat`, mas está no `.gitignore`; quem clona do zero instala da internet.

---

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
| Cópia do save para o GitHub privado (análise a distância) | `core/copia_remota.py` (repo yannespza/carreira-pes21-saves: `saves/AAAA-MM-DD/HHMMSS_<arquivo>.pesz`, uma versão por gravação; na virada da semana ficam só as 2 mais recentes de cada save e o histórico do repo recomeça). Abrir/comparar/montar numa cópia de teste: `ferramentas/saves_remotos.py` |
| Aba Jogo (dia de jogo): clima/torcida no Sider, dossiê, tribunal, fadiga, viagem, bilheteria | `core/matchday.py` (force_weather.ini do StadiumServer, crowd_behavior.ini/crowd_standings.csv), `core/cidades.py` (cidade/altitude por nome), `core/dossie.py`, `core/tribunal.py`, `core/fadiga.py`, `core/forca.py` (AppCarreiraForca.lua: soma força no MATCH_INFO+0x20/+0x28 como o Dynamic_Difficulty), `core/bilheteria.py`; app: `App.matchday_atualizar`, `fadiga_atualizar`, `tribunal_dossie`; UI `rJogo()`/`JOGO_R` |
| Formações do patch (catálogo do EDIT, 628 B por time) e gravar formação | `escalacao.catalogo`, `escalacao.gravar_formacao` (tipo de gravação `formacao`, passa pelo espaço de teste); UI `escTrocarForm`, `papelZona`, `hungaro` |
| Aba História: museu permanente, hall da fama, carrascos, olheiros, análise | `core/museu.py` (state['museu']), `core/olheiros.py`; UI `rHist()`/`HIST_R` |
Esses módulos são chamados em `App.mercado_processar` e `App.extras_processar`; a tela recebe `extras_view()`.
Nenhum deles grava no save (troca de clube, renovação e empréstimo esperam o teste no PC).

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

## Gravações no save

Toda gravação passa por `App.aplicar_creditos()`. Ela junta as pendências e grava uma vez, com backup em `data/backups_save`:
- créditos de patrocínio;
- multas;
- `state['debitos']` (gastos do app);
- `state['energia_pend']` (só sobe);
- `state['energia_set']` (valor exato, volta de lesão).

Para criar um gasto novo, coloque um `{'valor', 'motivo', 'status': 'pendente'}` em `debitos` e chame `aplicar_creditos`.

## Regras

- Detalhes do save, da memória do jogo, do Lua do Sider e o histórico de cada versão (o que foi descoberto, testado e confirmado no PES) estão em **[docs/descobertas-save.md](docs/descobertas-save.md)**. Leia a parte do assunto antes de mexer em gravação no save ou no jogo.
- Não reescreva a parte binária; use as funções de "Segurança das gravações". Gravação nova só passa no espaço de teste até o usuário confirmar no PES.
- NUNCA estime valor de transferência pela variação do orçamento (o dinheiro sai no dia do acerto, não na chegada).
- Removido no 4.11.0 (não recriar sem o usuário pedir):
  - IA/Ollama (coletiva com resposta escrita, leitura de prints). A coletiva é só de respostas prontas (`core/coletiva_perguntas.py`, com o banco `EXTRA`).
  - Ids de listas cortadas: use `gestao.novo_id(lista, prefixo)`; contar `len(lista)` repetia ids (bug das coletivas depois da 30ª).
- Ainda NÃO feito: gramado se recuperar sem obra (decisão de design: só com manutenção/obra).
- Versão: cada publicação vai direto para o PC do usuário; marque etapas concluídas com `git tag`.

## Fluxo de trabalho (Windows, neste PC)

Comandos em PowerShell, com o Python do Windows (`py`, não `python3`). Nunca teste no save real nem na pasta real do jogo.

**Onde fica cada coisa no PC**
- Repositório (onde se edita o código): `D:\Repositórios GITHUB\Carreira-PES21`.
- App instalado e em uso (atualiza sozinho pelo GitHub, não edite à mão): `F:\PES2021_GOGOZS PATCH4\App Carreira`.
- Saves reais: `%USERPROFILE%\OneDrive\Documents\GOGOSZ\eFootball PES 2021 SEASON UPDATE\10000002\save`. A carreira ativa é a do slot 7, arquivo `ML00000006`.
- Atenção: o `data\config.json` do repositório aponta para a pasta do jogo REAL (e o app acha os saves reais sozinho). Rodar `py app.py` direto no repositório lê e pode gravar no save de verdade. Não faça isso.

**1. Montar a cópia de teste** (uma vez; refaça a cópia dos saves quando quiser dados novos)
```powershell
$T = "$env:USERPROFILE\CarreiraTeste"
$R = "D:\Repositórios GITHUB\Carreira-PES21"
$SAVES = "$env:USERPROFILE\OneDrive\Documents\GOGOSZ\eFootball PES 2021 SEASON UPDATE"
robocopy $SAVES "$T\saves" /E                 # cópia dos saves (o original não é tocado)
New-Item -ItemType Directory -Force "$T\jogo", "$T\kits", "$T\app\data" | Out-Null
Copy-Item "F:\PES2021_GOGOZS PATCH4\App Carreira\data\config.json" "$T\app\data\config.json"
```
Depois edite `$T\app\data\config.json` (a cópia, nunca o original):
- `pasta_saves` → `C:\Users\<você>\CarreiraTeste\saves`; `pasta_jogo` → `...\CarreiraTeste\jogo`; `pasta_kits` → `...\CarreiraTeste\kits` (pastas vazias: o teste não mexe no jogo real; copie para lá só o que o teste precisar).
- Desligue o que age fora do app: `"celular": false`, `"jogo_vivo": false`, `"sincronizar_jogo": false`, `"card_auxiliar": false`, `"pes_sem_borda": false`, `"pes_sem_borda_admin": false`.
- Se não houver `backup_ultimate`, ponha `"backup_ultimate": {"teste": true}` (senão o app tenta fazer o backup do jogo ao abrir).
- NÃO copie `data\copia_remota.json` (é o token da cópia para o GitHub; sem ele o teste não envia nada).
- Para testar a carreira de outra data, `ferramentas\saves_remotos.py montar <arquivo.pesz> $T\saves` coloca um save do repositório de saves na cópia.

**2. Testar**
1. Feche o app de verdade (botão ⏻). Os dois usam a porta 8775: com ele aberto, o teste só reabre a janela do app real.
2. Copie o código do repositório para a cópia e rode:
   ```powershell
   robocopy "$R" "$T\app" app.py versao.txt
   robocopy "$R\core" "$T\app\core" /MIR
   robocopy "$R\web" "$T\app\web" /MIR
   robocopy "$R\recursos" "$T\app\recursos" /MIR
   robocopy "$R\ferramentas" "$T\app\ferramentas" /MIR
   cd "$T\app"; py app.py
   ```
   A interface abre em `http://127.0.0.1:8775/`. Erros aparecem na janela do PowerShell e em `$T\app\data\app.log`.
3. Confira as abas que a mudança toca, no tamanho de PC e de celular (janela estreita, menos de 700 px). Opcional: `py -m pyflakes app.py core` para achar erros bobos (instale com `py -m pip install pyflakes`).
4. Para parar: botão ⏻ na interface, ou `Ctrl+C` na janela do PowerShell. Se ficar preso:
   ```powershell
   Get-CimInstance Win32_Process -Filter "Name like 'py%'" | Where-Object CommandLine -like '*CarreiraTeste*' | ForEach-Object { Stop-Process -Id $_.ProcessId }
   ```
   (Só mata o Python da cópia de teste; nunca mate todos os `py`/`pythonw`, porque o app real e o ajudante da janela do PES também são Python.)
5. Gravação nova no save: depois de passar na cópia, o teste no jogo é feito pelo usuário no **espaço de teste** do app (outro slot, ver "Segurança das gravações"), nunca na carreira principal.

**3. Versão**: atualize `versao.txt` e acrescente a nota em `LEIA-ME.txt`.

**4. Publicar**: `git commit` e `git push origin main` no repositório (github.com/yannespza/Carreira-PES21). O app do PC se atualiza sozinho pelo GitHub (detalhes em "Como publicar"). Depois, lembre o usuário de reiniciar o app com ⏻ e diga se precisa reinstalar o app do celular.
