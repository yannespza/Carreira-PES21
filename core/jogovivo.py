"""Pesquisa do Master League na memória do jogo aberto (módulo AppCarreiraJogo.lua do Sider).

Objetivo: levar lesões, setas de condição e dinheiro ao jogo sem precisar recarregar a carreira.
Etapa 1 (esta): achar o bloco do Master League na memória e copiar para análise.

Como acha: mesma técnica do "Master League Budget Manager" (JamesHoward333) — um desvio no código que lê o
orçamento de transferências guarda o registrador RDI (início do bloco do Master League). O orçamento fica em
RDI + 0x16ECBF4 e o teto de salário 0x14 depois, igual ao bloco de finanças do save (FIN + 0x00 / + 0x14).
No save, o FIN fica em 0xc7dd00: se a memória for o save inteiro deslocado, desloc = 0x16ECBF4 - 0xc7dd00.
O jogo só passa por esse código quando você abre o menu de Negociações (uma vez por sessão basta).

O app pede a cópia criando GOGOSZ\\AppCarreira\\pedido_memoria.txt; o módulo grava ml_memoria.bin e .txt.
"""
import os

MODULO = 'AppCarreiraJogo.lua'
TAM_COPIA = 0x16ECC10           # do início do bloco até o fim do orçamento de salário

LUA = r'''-- AppCarreiraJogo.lua (App de Carreira PES 21): leva ao jogo ABERTO o que o app decidiu
-- (seta de condição, dias de lesão e dinheiro), sem recarregar a carreira.
-- Desvio igual ao do Master League Budget Manager (JamesHoward333): guarda o início do bloco do Master League
-- quando o jogo lê o orçamento (menu de Negociações, uma vez por sessão).
-- Jogadores: registro de 0x17C B na memória (Cheat Table do xAranaktu); acha pelo par "nº de registro + id";
-- seta em id+0x117 (bits 0-2), dias de lesão em id+0x118.
local m = { version = "0.8" }
local HOOK = "\x8B\x87\xF4\xCB\x6E\x01\x89\x45\xC4\x48\x8D\x55\xC4\x48\x8D\x4D\xD0"
local TAM = __TAM__
local ORC, ORC2 = 0x16ECBF4, 0x16ECC04
local SETA, DIAS = 0x117, 0x118
local hook_addr, cave, data_addr = nil, nil, nil
local PASTA, quadro, situacao = nil, 0, "iniciando"
local ultimo_copia, ultimo_aplicar = nil, nil
local SESSAO = "0"

local function base()
    if not data_addr then return nil end
    local r = memory.read(data_addr, 8)
    if not r or #r ~= 8 then return nil end
    local v = memory.unpack("u64", r)
    if v and v > 0x10000 and v < 0x7fffffffffff then return v end
    return nil
end

local function escrever(nome, txt)
    local f = io.open(PASTA .. nome, "w")
    if f then f:write(txt); f:close() end
end

local function ler(nome)
    local f = io.open(PASTA .. nome, "r")
    if not f then return nil end
    local t = f:read("*a")
    f:close()
    return t
end

local function agora() return tostring(os.time and os.time() or 0) end

local function i32(addr) return memory.unpack("i32", memory.read(addr, 4)) end

local function sinal(b)
    escrever("jogo_vivo.txt", "versao=" .. m.version .. "\nsessao=" .. SESSAO .. "\nhora_unix=" .. agora() ..
        "\nbase=" .. (b and memory.hex(b) or "") .. "\nsituacao=" .. situacao .. "\n")
end

local function copiar(b, pedido)
    local f = io.open(PASTA .. "ml_memoria.bin", "wb")
    if not f then situacao = "não consegui criar o arquivo da cópia"; return end
    local ofs, passo = 0, 0x100000
    while ofs < TAM do
        local n = TAM - ofs
        if n > passo then n = passo end
        f:write(memory.read(b + ofs, n))
        ofs = ofs + n
    end
    f:close()
    escrever("ml_memoria.txt", "versao=" .. m.version .. "\nbase=" .. memory.hex(b) .. "\ntam=" .. TAM ..
        "\nhora_unix=" .. agora() .. "\natendido=" .. pedido .. "\n")
    situacao = "cópia feita"
end

-- acha o registro de cada jogador (primeira vez que o par nº+id aparece no bloco); guarda o endereço do id
local function de_hex(h)
    return (h:gsub("%x%x", function(c) return string.char(tonumber(c, 16)) end))
end

local function num(p) return tonumber(ffi.cast("uint64_t", p)) end

-- acha o registro de cada jogador (primeira vez que o par nº+id aparece no bloco); guarda o endereço do id.
-- Busca nativa (memory.search): não cria cópias do bloco na memória do Lua.
local function achar(b, lista)
    local fim = b + TAM
    for _, j in ipairs(lista) do
        if not j.addr then
            local r = memory.search(j.chave, b, fim)
            if r then j.addr = num(r) + 4 end
        end
    end
end

-- acha um trecho de bytes (primeira vez no bloco); devolve o endereço
local function achar_bytes(b, pat)
    local r = memory.search(pat, b, b + TAM)
    return r and num(r) or nil
end

-- percorre a memória do jogo: regiões de leitura e escrita (dados do programa, heap e mapeadas)
local TIPO = {[0x20000] = "priv", [0x40000] = "map", [0x1000000] = "img"}
local GRAVAVEL = {[0x04] = true, [0x08] = true, [0x40] = true, [0x80] = true}
local function regioes(fn)
    local mbi = ffi.new("MEMORY_BASIC_INFORMATION[1]")
    local tam_mbi = ffi.sizeof("MEMORY_BASIC_INFORMATION")
    local addr, voltas = 0x10000, 0
    while addr < 0x7FFFFFFF0000 and voltas < 400000 do
        if ffi.C.VirtualQuery(ffi.cast("void*", addr), mbi, tam_mbi) == 0 then break end
        local ini = num(mbi[0].BaseAddress)
        local tam = tonumber(mbi[0].RegionSize)
        if tam <= 0 then break end
        if mbi[0].State == 0x1000 and GRAVAVEL[mbi[0].Protect] then
            fn(ini, tam, TIPO[mbi[0].Type] or "?")
        end
        addr = ini + tam
        voltas = voltas + 1
    end
end

-- plano de jogo de 628 B que o jogo usa de verdade (fora do bloco do Master League): acha pela escalação antiga
-- e confere os outros trechos (formação a -0x1E0) antes de gravar
local cache_plano = {}
local function plano_vivo(b, txt, saida)
    local anc_hex = txt:match("\ne (%x+)")
    if not anc_hex then return end
    local anc = de_hex(anc_hex)
    local subs, rmin, rmax = {}, 0, #anc
    for rel, a, d in txt:gmatch("\nr (%-?%d+) (%x+) (%x+)") do
        local x = {rel = tonumber(rel), a = de_hex(a), d = de_hex(d)}
        table.insert(subs, x)
        if x.rel < rmin then rmin = x.rel end
        if x.rel + #x.a > rmax then rmax = x.rel + #x.a end
    end
    local achados = {}
    for _, c in ipairs(cache_plano) do
        if memory.read(c.a, #anc) == anc then table.insert(achados, c) end
    end
    local varreu = false
    if #achados == 0 then
        varreu = true
        local t0 = os.clock and os.clock() or 0
        local bf = num(b) + TAM
        local lidos = 0
        regioes(function(ini, tam, tipo)
            lidos = lidos + tam
            local p, fimr = ini - rmin, ini + tam - rmax
            while p < fimr and #achados < 16 do
                local r = memory.search(anc, p, fimr + #anc)
                if not r then break end
                local a = num(r)
                if a > fimr then break end
                if not (a >= num(b) and a < bf) then table.insert(achados, {a = a, ini = ini, fim = ini + tam, tipo = tipo}) end
                p = a + 1
            end
        end)
        table.insert(saida, string.format("plano varredura %.1fs %d MB", (os.clock and os.clock() or 0) - t0, lidos / 1048576))
    end
    local f = varreu and io.open(PASTA .. "plano_achados.bin", "wb") or nil
    local gravados = {}
    for _, c in ipairs(achados) do
        local ok = true
        for _, x in ipairs(subs) do
            if memory.read(c.a + x.rel, #x.a) ~= x.a then ok = false end
        end
        local time = memory.unpack("u32", memory.read(c.a - 0x1E4, 4))
        table.insert(saida, "plano " .. memory.hex(c.a) .. " " .. (c.tipo or "") .. " time " .. time .. (ok and " ok" or " nao_bate"))
        if f then
            local de = c.a - 0x300
            if de < c.ini then de = c.ini end
            local ate = de + 0x600
            if ate > c.fim then ate = c.fim end
            f:write(memory.pack("u64", c.a) .. memory.pack("u64", de) .. memory.pack("u32", ate - de) .. memory.read(de, ate - de))
        end
        if ok then
            for _, x in ipairs(subs) do memory.write(c.a + x.rel, x.d) end
            table.insert(gravados, c)
        end
    end
    if f then f:close() end
    cache_plano = gravados
    table.insert(saida, "plano gravados " .. #gravados .. "/" .. #achados)
end

-- plano de jogo pela tática: procura em toda a memória a tática antiga (3 formações de 33 B seguidas = 99 B),
-- troca a 1ª formação e, se 0x1E0 depois houver a escalação do mesmo elenco (mesmos 40 números em outra ordem),
-- troca a escalação (e batedores/capitão logo depois). Guarda os endereços para as próximas vezes.
local cache_form = {}
local function mesma_lista(a, b)
    if #a ~= #b then return false end
    local ta, tb = {}, {}
    for i = 1, #a do ta[i] = a:byte(i); tb[i] = b:byte(i) end
    table.sort(ta); table.sort(tb)
    for i = 1, #ta do if ta[i] ~= tb[i] then return false end end
    return true
end
local function formacao_viva(txt, saida)
    local velho_hex, novo_hex, esc_hex, bola_hex = txt:match("\nf (%x+) (%x+) ?(%x*) ?(%x*)")
    if not velho_hex then return end
    local velho, novo = de_hex(velho_hex), de_hex(novo_hex)
    local esc = esc_hex ~= "" and de_hex(esc_hex) or nil
    local bola = bola_hex ~= "" and de_hex(bola_hex) or nil
    local curto = velho:sub(1, #novo)
    local meu = num(ffi.cast("const char*", velho))
    local achados = {}
    for _, c in ipairs(cache_form) do
        if memory.read(c.a, #velho) == velho then table.insert(achados, c) end
    end
    local varreu = #achados == 0
    if varreu then
        local t0 = os.clock and os.clock() or 0
        regioes(function(ini, tam, tipo)
            local p, fimr = ini, ini + tam - 0x240
            while p < fimr and #achados < 40 do
                local r = memory.search(curto, p, fimr + #curto)
                if not r then break end
                local a = num(r)
                if a > fimr then break end
                if a ~= meu then table.insert(achados, {a = a, ini = ini, fim = ini + tam, tipo = tipo}) end
                p = a + 1
            end
        end)
        table.insert(saida, string.format("formacao varredura %.1fs", (os.clock and os.clock() or 0) - t0))
    end
    local f = varreu and io.open(PASTA .. "formacao_achados.bin", "wb") or nil
    local n, ne, guardar = 0, 0, {}
    for _, c in ipairs(achados) do
        local ok = memory.read(c.a, #velho) == velho
        local tem_esc = false
        if ok and esc then tem_esc = mesma_lista(memory.read(c.a + 0x1E0, #esc), esc) end
        table.insert(saida, "formacao " .. memory.hex(c.a) .. " " .. (c.tipo or "") .. (ok and " ok" or " so_33") ..
            (tem_esc and " escalacao" or ""))
        if f then
            local de = c.a - 0x100
            if de < c.ini then de = c.ini end
            local ate = de + 0x400
            if ate > c.fim then ate = c.fim end
            f:write(memory.pack("u64", c.a) .. memory.pack("u64", de) .. memory.pack("u32", ate - de) .. memory.read(de, ate - de))
        end
        if ok then
            memory.write(c.a, novo)
            n = n + 1
            if tem_esc then
                memory.write(c.a + 0x1E0, esc)
                if bola then memory.write(c.a + 0x208, bola) end
                ne = ne + 1
            end
            table.insert(guardar, c)
        end
    end
    if f then f:close() end
    cache_form = guardar
    table.insert(saida, "formacao gravadas " .. n .. "/" .. #achados .. " escalacao " .. ne)
end

local function aplicar(b, txt)
    local pedido = txt:match("id=(%d+)")
    if not pedido or pedido == ultimo_aplicar then return end
    ultimo_aplicar = pedido
    local saida = {"atendido=" .. pedido}
    local function fim(res, motivo)
        table.insert(saida, 2, "resultado=" .. res)
        if motivo then table.insert(saida, 3, "motivo=" .. motivo) end
        escrever("aplicado_jogo.txt", table.concat(saida, "\n") .. "\n")
    end
    if txt:match("sessao=(%d+)") ~= SESSAO then return fim("recusado", "pedido de outra vez que o jogo foi aberto") end
    local todos, chaves = {}, {}
    local function jogador(nreg, pid)
        local k = nreg .. ":" .. pid
        if not chaves[k] then
            chaves[k] = {chave = memory.pack("u32", tonumber(nreg)) .. memory.pack("u32", tonumber(pid)), pid = pid}
            table.insert(todos, chaves[k])
        end
        return chaves[k]
    end
    local conf, setas, dias = {}, {}, {}
    for t, nreg, pid, a, c in txt:gmatch("\n([csd]) (%d+) (%d+) (%d+) ?(%d*)") do
        local j = jogador(nreg, pid)
        if t == "c" then table.insert(conf, {j = j, seta = tonumber(a), dias = tonumber(c)})
        elseif t == "s" then table.insert(setas, {j = j, v = tonumber(a)})
        else table.insert(dias, {j = j, v = tonumber(a)}) end
    end
    achar(b, todos)
    -- confere se é a mesma carreira do save (o jogo pode estar com outra carregada)
    local bate, tot = 0, 0
    for _, c in ipairs(conf) do
        tot = tot + 1
        if c.j.addr then
            local s = bit.band(memory.read(c.j.addr + SETA, 1):byte(), 7)
            local d = memory.read(c.j.addr + DIAS, 1):byte()
            if s == c.seta and d == c.dias then bate = bate + 1 end
        end
    end
    local orc_antes = tonumber(txt:match("orc_antes=(%-?%d+)") or "")
    local orc = i32(b + ORC)
    local orc_ok = orc_antes ~= nil and orc == orc_antes
    table.insert(saida, "conferidos=" .. bate .. "/" .. tot)
    if not (orc_ok or (tot > 0 and bate * 10 >= tot * 7)) then
        return fim("recusado", "a carreira aberta no jogo não é a do save (ou o jogo andou sem salvar)")
    end
    for _, s in ipairs(setas) do
        if s.j.addr then
            local a = memory.read(s.j.addr + SETA, 1):byte()
            memory.write(s.j.addr + SETA, string.char(bit.bor(bit.band(a, 0xF8), s.v)))
            table.insert(saida, "seta " .. s.j.pid .. " " .. bit.band(a, 7) .. " " .. s.v)
        else
            table.insert(saida, "nao_achei " .. s.j.pid)
        end
    end
    for _, d in ipairs(dias) do
        if d.j.addr then
            local a = memory.read(d.j.addr + DIAS, 1):byte()
            memory.write(d.j.addr + DIAS, string.char(d.v))
            table.insert(saida, "dias " .. d.j.pid .. " " .. a .. " " .. d.v)
        else
            table.insert(saida, "nao_achei " .. d.j.pid)
        end
    end
    for antes, depois in txt:gmatch("\nb (%x+) (%x+)") do
        local a, d = de_hex(antes), de_hex(depois)
        local onde = (#a == #d and #a >= 16) and achar_bytes(b, a) or nil
        if onde then
            memory.write(onde, d)
            table.insert(saida, "troca " .. #d)
        else
            table.insert(saida, "troca nao_achei")
        end
    end
    local delta = tonumber(txt:match("dinheiro=(%-?%d+)") or "")
    if delta and delta ~= 0 then
        local o2 = i32(b + ORC2)
        memory.write(b + ORC, memory.pack("i32", orc + delta))
        if o2 == orc then memory.write(b + ORC2, memory.pack("i32", o2 + delta)) end
        table.insert(saida, "dinheiro " .. orc .. " " .. (orc + delta))
    end
    situacao = "aplicado no jogo aberto"
    local tem_plano = txt:match("\ne %x") ~= nil or txt:match("\nf %x") ~= nil
    if tem_plano then table.insert(saida, "plano procurando") end
    fim("ok")
    -- plano de jogo por último: a varredura da memória é a parte mais arriscada (se der erro, o resto já valeu)
    if tem_plano then
        plano_vivo(b, txt, saida)
        formacao_viva(txt, saida)
        escrever("aplicado_jogo.txt", table.concat(saida, "\n") .. "\n")
    end
end

function m.display_frame(ctx)
    quadro = quadro + 1
    if quadro % 120 ~= 0 then return end
    local b = base()
    if b and situacao == "esperando o menu de Negociações" then
        situacao = "pronto"
        sinal(b)
        log("AppCarreiraJogo: Master League achado na memória (" .. memory.hex(b) .. ")")
    end
    if quadro % 600 == 0 then sinal(b) end
    if not b then return end
    local pedido = ler("pedido_memoria.txt")
    pedido = pedido and pedido:match("%d+")
    if pedido and pedido ~= ultimo_copia then
        ultimo_copia = pedido
        copiar(b, pedido)
    end
    local txt = ler("aplicar_jogo.txt")
    if txt and txt ~= "" then aplicar(b, txt) end
end

function m.overlay_on(ctx)
    local b = base()
    return "App Carreira · jogo aberto " .. m.version .. "\nMaster League na memória: " ..
        (b and memory.hex(b) or "abra o menu de Negociações uma vez") .. "\nSituação: " .. situacao
end

function m.init(ctx)
    PASTA = (ctx.sider_dir or ".\\") .. "GOGOSZ\\AppCarreira\\"
    SESSAO = agora()
    -- pedidos que já estavam lá quando o jogo abriu não valem (o save já tem tudo)
    local t = ler("aplicar_jogo.txt")
    ultimo_aplicar = t and t:match("id=(%d+)")
    local p = ler("pedido_memoria.txt")
    ultimo_copia = p and p:match("%d+")
    if not (memory and memory.search_process and memory.allocate_codecave) then
        situacao = "este Sider não tem as funções de memória necessárias"
        log("AppCarreiraJogo: " .. situacao)
        return
    end
    hook_addr = memory.search_process(HOOK)
    if not hook_addr then
        situacao = "não achei o ponto do orçamento (outro módulo já mexeu nele?)"
        log("AppCarreiraJogo: " .. situacao)
    else
        cave = memory.allocate_codecave(128)
        data_addr = cave + 0x30
        memory.write(data_addr, memory.pack("u64", 0))
        local volta = hook_addr + 17
        memory.write(cave, "\x48\x89\x3D\x29\x00\x00\x00" .. HOOK .. "\xFF\x25\x00\x00\x00\x00" .. memory.pack("u64", volta))
        memory.write(hook_addr, "\xFF\x25\x00\x00\x00\x00" .. memory.pack("u64", cave) .. "\x90\x90\x90")
        situacao = "esperando o menu de Negociações"
        log("AppCarreiraJogo " .. m.version .. ": pronto (abra o menu de Negociações uma vez)")
    end
    ctx.register("display_frame", m.display_frame)
    ctx.register("overlay_on", m.overlay_on)
end

return m
'''.replace('__TAM__', str(TAM_COPIA))


def pasta(pasta_jogo):
    return os.path.join(pasta_jogo, 'GOGOSZ', 'AppCarreira')


def instalar(pasta_jogo, backup_dir, log=print):
    from .ingame import instalar_modulo
    os.makedirs(pasta(pasta_jogo), exist_ok=True)
    return instalar_modulo(pasta_jogo, backup_dir, log, nome=MODULO, conteudo=LUA)


def pedir_copia(pasta_jogo):
    import time
    p = pasta(pasta_jogo)
    os.makedirs(p, exist_ok=True)
    open(os.path.join(p, 'pedido_memoria.txt'), 'w').write(f'{int(time.time())}\n')


def situacao(pasta_jogo):
    p = pasta(pasta_jogo)
    out = {}
    try:
        out['pedido_id'] = open(os.path.join(p, 'pedido_memoria.txt')).read().strip()
    except OSError:
        pass
    try:
        for ln in open(os.path.join(p, 'ml_memoria.txt'), encoding='utf-8', errors='replace'):
            if '=' in ln:
                k, v = ln.strip().split('=', 1)
                out[k] = v
    except OSError:
        pass
    out['pedido'] = bool(out.get('pedido_id')) and out.get('pedido_id') != out.get('atendido')
    b = os.path.join(p, 'ml_memoria.bin')
    if os.path.exists(b):
        import time
        out['hora'] = time.strftime('%d/%m %H:%M:%S', time.localtime(os.path.getmtime(b)))
        out['arquivo'] = b
        out['tamanho'] = os.path.getsize(b)
    return out


# ---------------------------------------------------------------- aplicar com o jogo aberto (módulo 0.3)
VIVO_MAX_IDADE = 40          # segundos sem sinal do módulo = jogo fechado


def estado(pasta_jogo):
    """Sinal do módulo: {'aberto', 'pronto', 'sessao', 'base', 'situacao', 'versao'}. 'pronto' = jogo aberto e o
    Master League achado na memória (menu de Negociações já aberto nesta sessão)."""
    import time
    out = {'aberto': False, 'pronto': False}
    if not pasta_jogo:
        return out
    try:
        for ln in open(os.path.join(pasta(pasta_jogo), 'jogo_vivo.txt'), encoding='utf-8', errors='replace'):
            if '=' in ln:
                k, v = ln.strip().split('=', 1)
                out[k] = v
    except OSError:
        return out
    try:
        idade = time.time() - int(out.get('hora_unix') or 0)
    except ValueError:
        idade = 1e9
    out['aberto'] = idade < VIVO_MAX_IDADE and out.get('versao', '0') >= '0.3'
    out['trocas'] = out.get('versao', '0') >= '0.4'
    out['plano'] = out.get('versao', '0') >= '0.5'
    out['formacao'] = out.get('versao', '0') >= '0.8'
    out['pronto'] = out['aberto'] and bool(out.get('base'))
    return out


def pedir_aplicar(pasta_jogo, sessao, conferir, setas=None, dias=None, dinheiro=0, orc_antes=None, trocas=None, plano=None):
    plano = dict(plano or {})
    """Pede ao módulo para mexer na memória do jogo aberto.
    conferir: [(nreg, id, seta, dias)] do save ANTES da mudança (o módulo confere se é a mesma carreira).
    setas {(nreg, id): 0..4}; dias {(nreg, id): dias}; dinheiro em unidades de €100 (soma no orçamento)."""
    import time
    pid = str(int(time.time() * 1000))
    ln = [f'id={pid}', f'sessao={sessao}']
    if orc_antes is not None:
        ln.append(f'orc_antes={int(orc_antes)}')
    if dinheiro:
        ln.append(f'dinheiro={int(dinheiro)}')
    ln += [f'c {n} {i} {int(s)} {int(d)}' for n, i, s, d in conferir]
    ln += [f's {n} {i} {int(v)}' for (n, i), v in (setas or {}).items()]
    ln += [f'd {n} {i} {max(0, min(255, int(v)))}' for (n, i), v in (dias or {}).items()]
    ln += [f'b {a} {d}' for a, d in (trocas or [])]     # trechos em hexadecimal: acha o antes e grava o depois
    if plano.get('ancora'):   # plano de jogo vivo: âncora (escalação antiga) + trechos relativos a ela
        ln.append(f"e {plano['ancora']}")
        ln += [f'r {rel} {a} {d}' for rel, a, d in plano['trechos']]
    if plano.get('formacao'):  # tática antiga (99 B), formação nova (33 B), escalação nova (40 B), batedores (10 B)
        ln.append('f ' + ' '.join(plano['formacao']))
    p = pasta(pasta_jogo)
    os.makedirs(p, exist_ok=True)
    tmp = os.path.join(p, 'aplicar_jogo.tmp')
    with open(tmp, 'w', newline='\n') as f:
        f.write('\n'.join(ln) + '\n')
    os.replace(tmp, os.path.join(p, 'aplicar_jogo.txt'))
    return pid


def resultado(pasta_jogo):
    """Resposta do módulo ao último pedido: {'atendido', 'resultado' ok|recusado, 'motivo', 'linhas': [...]}"""
    out = {'linhas': []}
    try:
        for ln in open(os.path.join(pasta(pasta_jogo), 'aplicado_jogo.txt'), encoding='utf-8', errors='replace'):
            ln = ln.strip()
            if '=' in ln:
                k, v = ln.split('=', 1)
                out[k] = v
            elif ln:
                out['linhas'].append(ln)
    except OSError:
        pass
    return out
