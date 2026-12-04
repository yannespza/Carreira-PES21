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
local m = { version = "0.19" }
local HOOK = "\x8B\x87\xF4\xCB\x6E\x01\x89\x45\xC4\x48\x8D\x55\xC4\x48\x8D\x4D\xD0"
local TAM = __TAM__
local ORC, ORC2 = 0x16ECBF4, 0x16ECC04
local SETA, DIAS = 0x117, 0x118
local hook_addr, cave, data_addr = nil, nil, nil
local PASTA, quadro, situacao = nil, 0, "iniciando"
local ultimo_copia, ultimo_aplicar = nil, nil
local SESSAO = "0"

local base_alt = nil       -- achado sem o menu de Negociações (pelo orçamento do save)
local function base()
    if not data_addr then return base_alt end
    local r = memory.read(data_addr, 8)
    if not r or #r ~= 8 then return nil end
    local v = memory.unpack("u64", r)
    if v and v > 0x10000 and v < 0x7fffffffffff then return v end
    return base_alt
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

-- 0.15: menu principal (sem carreira carregada). "context_reset" do Sider = o jogo voltou ao menu principal;
-- qualquer arquivo do fluxo do Master League (common\script\flow\ML\...), uma partida ou o menu de Negociações
-- = carreira carregada de novo. Na dúvida fica "carreira aberta" (o app só grava o save com menu=1).
local menu, menu_hora = false, "0"

local function sinal(b)
    escrever("jogo_vivo.txt", "versao=" .. m.version .. "\nsessao=" .. SESSAO .. "\nhora_unix=" .. agora() ..
        "\nbase=" .. (b and memory.hex(b) or "") .. "\nsituacao=" .. situacao .. "\nmenu=" .. (menu and "1" or "0") ..
        "\nmenu_hora=" .. menu_hora .. "\n")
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
    local conf, setas, dias, energias, contratos = {}, {}, {}, {}, {}
    for t, nreg, pid, a, c in txt:gmatch("\n([csdnk]) (%d+) (%d+) (%d+) ?(%d*)") do
        local j = jogador(nreg, pid)
        if t == "c" then table.insert(conf, {j = j, seta = tonumber(a), dias = tonumber(c)})
        elseif t == "s" then table.insert(setas, {j = j, v = tonumber(a)})
        elseif t == "n" then table.insert(energias, {j = j, v = tonumber(a)})
        elseif t == "k" then table.insert(contratos, {j = j, fim = tonumber(a), sal = tonumber(c)})
        else table.insert(dias, {j = j, v = tonumber(a)}) end
    end
    -- 0.13: bandeiras do jogador (ex.: lista de transferências em id+0x11A bit 1): "v nreg id deslocamento máscara 0/1"
    local bandeiras = {}
    for nreg, pid, off, mask, on in txt:gmatch("\nv (%d+) (%d+) (%d+) (%d+) (%d)") do
        table.insert(bandeiras, {j = jogador(nreg, pid), off = tonumber(off), mask = tonumber(mask), on = on == "1"})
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
    -- energia atual (id+0x116, bits 0-6, em %; o bit 7 é de outra coisa)
    for _, e in ipairs(energias) do
        if e.j.addr then
            local a = memory.read(e.j.addr + 0x116, 1):byte()
            local v = e.v
            if v > 100 then v = 100 end
            memory.write(e.j.addr + 0x116, string.char(bit.bor(bit.band(a, 0x80), v)))
            table.insert(saida, "energia " .. e.j.pid .. " " .. bit.band(a, 0x7F) .. " " .. v)
        end
    end
    -- contrato: fim (id+0x108: ano u16, mês, dia; vem como AAAAMMDD) e salário em €100 (id+0x12C)
    for _, k in ipairs(contratos) do
        if k.j.addr then
            local ano, mes, dia = math.floor(k.fim / 10000), math.floor(k.fim / 100) % 100, k.fim % 100
            memory.write(k.j.addr + 0x108, memory.pack("u16", ano) .. string.char(mes, dia))
            if k.sal and k.sal > 0 then memory.write(k.j.addr + 0x12C, memory.pack("u32", k.sal)) end
            table.insert(saida, "contrato " .. k.j.pid .. " " .. k.fim .. " " .. (k.sal or 0))
        end
    end
    for _, f in ipairs(bandeiras) do
        if f.j.addr and f.off < 0x17C then
            local a = memory.read(f.j.addr + f.off, 1):byte()
            local v = f.on and bit.bor(a, f.mask) or bit.band(a, bit.bnot(f.mask) % 256)
            memory.write(f.j.addr + f.off, string.char(v))
            table.insert(saida, "bandeira " .. f.j.pid .. " " .. a .. " " .. v)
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

-- 0.9: acha o bloco do Master League sem abrir Negociações. O app manda (dica_base.txt) o orçamento, a 2ª cópia e o
-- teto de salário do save; o módulo procura "2ª cópia + teto" nas regiões grandes e confere o orçamento 0x10 antes.
local ultima_dica = nil
local function achar_base()
    local t = ler("dica_base.txt")
    if not t then return end
    local id = t:match("id=(%d+)")
    if not id or id == ultima_dica then return end
    ultima_dica = id
    local orc, orc2, teto = tonumber(t:match("orc=(%-?%d+)")), tonumber(t:match("orc2=(%-?%d+)")), tonumber(t:match("teto=(%-?%d+)"))
    if not (orc and orc2 and teto) then return end
    local pat = memory.pack("i32", orc2) .. memory.pack("i32", teto)
    local achou = nil
    regioes(function(ini, tam, tipo)
        if achou or tam < TAM then return end
        local p, fimr = ini + ORC + 0x10, ini + tam - 8
        while p < fimr do
            local r = memory.search(pat, p, fimr + 8)
            if not r then break end
            local a = num(r)
            local bb = a - 0x10 - ORC
            if bb >= ini and i32(bb + ORC) == orc then achou = bb; break end
            p = a + 1
        end
    end)
    if achou then
        base_alt = achou
        log("AppCarreiraJogo: Master League achado sem o menu de Negociações (" .. memory.hex(achou) .. ")")
    end
end

-- 0.12: data do jogo ao vivo. O app manda um trecho que fica logo antes da data no Master League
-- (ano + dias do ano + ano: "eb 07 6d 01 00 00 eb 07"); a data (ano u16, mês, dia) começa 6 B depois do início.
-- Procura no bloco do Master League; se não achar, uma vez em toda a memória. Devolve a maior data entre as cópias.
local data_anc, data_addrs = nil, {}
local function ler_data(b, anc)
    if anc ~= data_anc then data_anc, data_addrs = anc, {} end
    local ok = {}
    for _, a in ipairs(data_addrs) do
        if memory.read(a + 2, 4) == anc:sub(3, 6) then table.insert(ok, a) end
    end
    local t0 = tonumber(agora()) or 0
    if #ok == 0 and (not data_addrs.feito or t0 - data_addrs.feito > 300) then
        data_addrs = {feito = t0}
        local p, fim = b, b + TAM
        while #ok < 8 do
            local r = memory.search(anc, p, fim)
            if not r then break end
            table.insert(ok, num(r)); p = num(r) + 1
        end
        if #ok == 0 then
            regioes(function(ini, tam, tipo)
                if #ok >= 8 or tam > 0x40000000 then return end
                local q, fq = ini, ini + tam
                while #ok < 8 do
                    local r = memory.search(anc, q, fq)
                    if not r then break end
                    local a = num(r)
                    if a ~= num(ffi.cast("const char*", anc)) then table.insert(ok, a) end
                    q = a + 1
                end
            end)
        end
        for _, a in ipairs(ok) do table.insert(data_addrs, a) end
        log("AppCarreiraJogo: data do jogo em " .. #ok .. " lugar(es) da memória")
    elseif #ok > 0 then
        local f = data_addrs.feito
        data_addrs = ok
        data_addrs.feito = f
    end
    local melhor, lista = nil, {}
    for _, a in ipairs(ok) do
        local x = memory.read(a + 6, 4)
        local v = string.format("%04d-%02d-%02d", x:byte(1) + x:byte(2) * 256, x:byte(3), x:byte(4))
        table.insert(lista, memory.hex(a) .. ":" .. v)
        if not melhor or v > melhor then melhor = v end
    end
    return melhor, table.concat(lista, ",")
end

-- 0.9: leitura ao vivo para o app (setas, dias de lesão, energia, contrato, salário e orçamento)
local cache_ler = {}
local function ler_jogo(b)
    local t = ler("ler_jogo.txt")
    if not t or t == "" then return end
    local saida = {"hora_unix=" .. agora(), "orc=" .. i32(b + ORC)}
    local anc = t:match("\nd (%x+)")
    if anc and #anc >= 16 then
        local d, lista = ler_data(b, de_hex(anc))
        if d then table.insert(saida, "data=" .. d); table.insert(saida, "datas=" .. lista) end
    end
    for nreg, pid in t:gmatch("\nj (%d+) (%d+)") do
        local chave = memory.pack("u32", tonumber(nreg)) .. memory.pack("u32", tonumber(pid))
        local a = cache_ler[chave]
        if a and memory.read(a - 4, 8) ~= chave then a = nil end
        if not a then
            local r = memory.search(chave, b, b + TAM)
            a = r and (num(r) + 4) or nil
            cache_ler[chave] = a
        end
        if a then
            local x = memory.read(a + 0x108, 0x28)
            local ano = x:byte(1) + x:byte(2) * 256
            table.insert(saida, string.format("j %s %d %d %d %04d-%02d-%02d %d", pid,
                bit.band(memory.read(a + SETA, 1):byte(), 7), memory.read(a + DIAS, 1):byte(),
                bit.band(memory.read(a + 0x116, 1):byte(), 0x7F), ano, x:byte(3), x:byte(4),
                memory.unpack("u32", memory.read(a + 0x12C, 4))))
        end
    end
    escrever("estado_jogo.txt", table.concat(saida, "\n") .. "\n")
end

-- 0.11: tabela de TODOS os jogadores do Master League (começa no próprio início do bloco: registros de 0x17C,
-- nº de registro em +0x2C = índice). Despeja 24 B por jogador: id, time, valor, salário, fim do contrato, dias
-- de lesão, listas (transferência/empréstimo/listado), seta e energia.
local ultimo_todos = nil
local function ler_todos(b)
    local pedido = ler("ler_todos.txt")
    pedido = pedido and pedido:match("%d+")
    if not pedido or pedido == ultimo_todos then return end
    ultimo_todos = pedido
    local R = 0x17C
    local partes, n = {}, 0
    local bloco = 2000
    while n < 60000 do
        local x = memory.read(b + n * R, R * bloco)
        if not x or #x < R then break end
        local fim = false
        for k = 0, bloco - 1 do
            local o = k * R
            if o + R > #x then fim = true; break end
            local nreg = memory.unpack("u32", x:sub(o + 0x2D, o + 0x30))
            if nreg ~= n then fim = true; break end
            local lst = x:byte(o + 0x14B)
            local flags = bit.bor(bit.band(bit.rshift(lst, 1), 3), bit.lshift(bit.band(bit.rshift(x:byte(o + 0x140), 1), 1), 2))
            partes[#partes + 1] = x:sub(o + 0x31, o + 0x34) .. x:sub(o + 0x12D, o + 0x130) .. x:sub(o + 0x175, o + 0x178) ..
                x:sub(o + 0x15D, o + 0x160) .. x:sub(o + 0x139, o + 0x13C) .. x:sub(o + 0x149, o + 0x149) ..
                string.char(flags) .. string.char(bit.band(x:byte(o + 0x148), 7)) .. string.char(bit.band(x:byte(o + 0x147), 0x7F))
            n = n + 1
        end
        if fim then break end
    end
    local f = io.open(PASTA .. "todos_jogadores.bin", "wb")
    if f then f:write(table.concat(partes)); f:close() end
    escrever("todos_jogadores.txt", "id=" .. pedido .. "\nhora_unix=" .. agora() .. "\nregistros=" .. n .. "\n")
    log("AppCarreiraJogo: " .. n .. " jogadores lidos da memória")
end

-- ---------------------------------------------------------------- 0.15: carreira fechada / aberta
local function carreira_aberta(motivo)
    if menu then
        menu = false
        log("AppCarreiraJogo: carreira carregada (" .. motivo .. ")")
        sinal(base())
    end
end

local function hook_valor()
    if not data_addr then return nil end
    return memory.read(data_addr, 8)
end
local menu_ref = nil

function m.context_reset(ctx)
    menu, menu_hora = true, agora()
    menu_ref = hook_valor()
    log("AppCarreiraJogo: menu principal")
    sinal(base())
end

function m.make_key(ctx, filename)
    if menu and filename then
        local f = filename:lower()
        if f:find("flow\\ml\\", 1, true) or f:find("flow/ml/", 1, true) then carreira_aberta(filename) end
    end
    return nil
end

-- ---------------------------------------------------------------- 0.15: experimento da partida (só leitura)
-- Gols ao vivo: autor do último gol em [[[[exe+0x3700A68]+0]+0x48]+0x1C4] (achado no GolsJogador.lua do patch).
-- Energia: blocos de jogadores da partida (raiz [exe+0x36F3DC8]; time do lado [raiz+(0xA3+lado)*40], 0xA8 + 40
-- vagas de 0x128 B; config do jogador em campo [raiz+(0xF3+i)*40]), despejados a cada ~15 s para comparar.
local MBI_LER = {[0x02] = true, [0x04] = true, [0x08] = true, [0x20] = true, [0x40] = true, [0x80] = true}
local function legivel(a, n)
    if type(a) ~= "number" or a < 0x10000 or a > 0x7FFFFFFF0000 then return false end
    local mbi = ffi.new("MEMORY_BASIC_INFORMATION[1]")
    if ffi.C.VirtualQuery(ffi.cast("void*", a), mbi, ffi.sizeof("MEMORY_BASIC_INFORMATION")) == 0 then return false end
    if mbi[0].State ~= 0x1000 or not MBI_LER[mbi[0].Protect] then return false end
    return a + n <= num(mbi[0].BaseAddress) + tonumber(mbi[0].RegionSize)
end
local function ptr(a)
    if not legivel(a, 8) then return nil end
    local v = memory.unpack("u64", memory.read(a, 8))
    v = v and tonumber(v)          -- 0.17: u64 chega como cdata (o teste de 03/12 não leu nada por isso)
    if v and v > 0x10000 and v < 0x7FFFFFFF0000 then return v end
    return nil
end
local exe = nil
local function exe_base()
    if not exe and memory.get_process_info then
        local pi = memory.get_process_info()
        if pi and pi.base then exe = num(pi.base) end
    end
    return exe
end

local partida = nil
function m.set_teams(ctx, home, away)
    carreira_aberta("partida")
    partida = {home = home, away = away, placar = 0, quadro = quadro}
    escrever("partida_gols.txt", "home=" .. tostring(home) .. " away=" .. tostring(away) .. " hora_unix=" .. agora() .. "\n")
    escrever("energia_partida.txt", "")
end

local function relogio()
    local st = match and match.stats and match.stats()
    if not st then return nil end
    return st
end

local function anotar(txt)
    local f = io.open(PASTA .. "partida_gols.txt", "a")
    if f then f:write(txt .. "\n"); f:close() end
end

local function gols_vivo(st)
    local tot = (st.home_score or 0) + (st.away_score or 0)
    if tot <= partida.placar then return end
    partida.placar = tot
    local e = exe_base()
    local pid = nil
    if e then
        local p1 = ptr(e + 0x3700A68)
        local p2 = p1 and ptr(p1)
        local p3 = p2 and ptr(p2 + 0x48)
        if p3 and legivel(p3 + 0x1C4, 4) then pid = memory.unpack("u32", memory.read(p3 + 0x1C4, 4)) end
    end
    anotar(string.format("gol %d-%d %02d:%02d periodo=%s autor=%s", st.home_score or 0, st.away_score or 0,
        st.clock_minutes or 0, st.clock_seconds or 0, tostring(st.period), tostring(pid)))
end

-- 0.18: ENERGIA EM CAMPO (achada no teste de 03/12): bloco do time na partida = [raiz+(0xA3+lado)*40] com
-- u32 lado + 40 u32 (vaga no elenco, na ordem do plano de jogo) e, a partir de +0xA8, 40 jogadores de 0x128 B
-- (vaga = índice). No jogador: +0x8D energia % (cai durante o tempo, sobe um pouco no intervalo), +0x118 id,
-- +0x120 = 1 entrou ou saiu por substituição. A ordem do cabeçalho muda a cada troca: posições 0-10 = em campo.
local TAM_TIME = 0xA8 + 40 * 0x128
-- 0.19: EXPERIMENTO DOS LANCES (só leitura). Procura onde o jogo conta chutes, chutes no gol e defesas durante a
-- partida (por time ou por jogador). A cada leitura da energia guarda uma cópia dos dois blocos de time e do
-- começo da raiz em partida_lances.bin; no fim, a foto da tela de estatísticas diz quais números procurar.
-- Registro: "PL" | u8 tipo (0 raiz, 1 casa, 2 fora) | u8 periodo | u16 minuto | u16 segundo | u32 hora | u32 tamanho | bytes
local LANCES_MAX = 260
local function lances_foto(raiz, st)
    if not partida then return end
    partida.fotos = partida.fotos or 0
    if partida.fotos >= LANCES_MAX then return end
    partida.fotos = partida.fotos + 1
    local f = io.open(PASTA .. "partida_lances.bin", partida.fotos == 1 and "wb" or "ab")
    if not f then return end
    local function grava(tipo, a, n)
        if not (a and legivel(a, n)) then return end
        f:write("PL", string.char(tipo, (st.period or 0) % 256), memory.pack("u16", st.clock_minutes or 0),
            memory.pack("u16", st.clock_seconds or 0), memory.pack("u32", tonumber(agora()) or 0), memory.pack("u32", n), memory.read(a, n))
    end
    grava(0, raiz, 0x2800)
    for lado = 0, 1 do grava(1 + lado, ptr(raiz + (0xA3 + lado) * 40), TAM_TIME + 0x400) end
    f:close()
end
local function energia_partida(st)
    local e = exe_base()
    local raiz = e and ptr(e + 0x36F3DC8)
    if not raiz then return end
    local L = {string.format("hora_unix=%s\nminuto=%d\nsegundo=%d\nperiodo=%s\ncasa=%s\nfora=%s", agora(),
        st.clock_minutes or 0, st.clock_seconds or 0, tostring(st.period), tostring(partida.home), tostring(partida.away))}
    for lado = 0, 1 do
        local t = ptr(raiz + (0xA3 + lado) * 40)
        if t and legivel(t, TAM_TIME) then
            local x = memory.read(t, TAM_TIME)
            for pos = 0, 39 do
                local o = 4 + pos * 4
                local vaga = x:byte(o + 1) + x:byte(o + 2) * 256
                if vaga < 40 then
                    local j = 0xA8 + vaga * 0x128
                    local pid = memory.unpack("u32", x:sub(j + 0x119, j + 0x11C))
                    if pid and pid > 0 and pid < 2000000 then
                        L[#L + 1] = string.format("e %d %d %d %d %d", lado, pos, pid, x:byte(j + 0x8E), x:byte(j + 0x121))
                    end
                end
            end
        end
    end
    if #L > 1 then escrever("energia_partida.txt", table.concat(L, "\n") .. "\n") end
    lances_foto(raiz, st)
end

function m.display_frame(ctx)
    quadro = quadro + 1
    if partida and quadro % 120 == 60 then
        local st = relogio()
        if st then
            gols_vivo(st)
            local rel = (st.period or 0) * 10000 + (st.clock_minutes or 0) * 60 + (st.clock_seconds or 0)
            if rel ~= partida.rel_vivo then partida.rel_vivo, partida.mov = rel, quadro end
            if quadro - partida.quadro >= 240 and rel ~= partida.rel then
                partida.quadro, partida.rel = quadro, rel
                energia_partida(st)
            end
        end
    end
    if quadro % 120 ~= 0 then return end
    -- 0.16: durante a partida (relógio andando nos últimos ~20 s) o módulo fica quieto: nada de varrer a memória,
    -- ler a tabela de todos os jogadores ou aplicar pedidos (cada uma dessas tarefas pode dar uma travadinha)
    if partida and partida.mov and quadro - partida.mov < 1200 then
        if quadro % 600 == 0 then sinal(base()) end
        return
    end
    if menu then
        -- o jogo leu o orçamento (menu de Negociações) depois de voltar ao menu: carreira carregada
        if data_addr and hook_valor() ~= menu_ref then carreira_aberta("Negociações") end
        if menu and quadro % 600 == 0 then sinal(base()) end
        if menu then return end
    end
    -- 0.14: só procura o Master League depois de o jogo carregar (~1 min) e só com dica nova do app: varrer a
    -- memória enquanto o PES ainda está abrindo podia pegar uma região sendo liberada
    if not base() and quadro >= 3600 and quadro % 600 == 0 then achar_base() end
    local b = base()
    if b and situacao == "procurando a carreira" then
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
    if quadro % 300 == 0 then ler_jogo(b) end
    if quadro % 720 == 360 then ler_todos(b) end
end

function m.overlay_on(ctx)
    local b = base()
    return "App Carreira · jogo aberto " .. m.version .. "\nMaster League na memória: " ..
        (b and memory.hex(b) or "procurando (carregue a carreira; leva até 1 min)") .. "\nSituação: " .. situacao ..
        (menu and "\nMenu principal: o app pode gravar o save" or "") ..
        (partida and ("\nPartida: placar " .. partida.placar) or "")
end

function m.init(ctx)
    PASTA = (ctx.sider_dir or ".\\") .. "GOGOSZ\\AppCarreira\\"
    SESSAO = agora()
    menu, menu_hora = true, SESSAO        -- o jogo abre no menu principal, sem carreira carregada
    -- pedidos que já estavam lá quando o jogo abriu não valem (o save já tem tudo)
    local t = ler("aplicar_jogo.txt")
    ultimo_aplicar = t and t:match("id=(%d+)")
    local p = ler("pedido_memoria.txt")
    ultimo_copia = p and p:match("%d+")
    local dc = ler("dica_base.txt")
    ultima_dica = dc and dc:match("id=(%d+)")          -- dica antiga (de outra sessão) não vale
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
        menu_ref = hook_valor()
        local volta = hook_addr + 17
        memory.write(cave, "\x48\x89\x3D\x29\x00\x00\x00" .. HOOK .. "\xFF\x25\x00\x00\x00\x00" .. memory.pack("u64", volta))
        memory.write(hook_addr, "\xFF\x25\x00\x00\x00\x00" .. memory.pack("u64", cave) .. "\x90\x90\x90")
        situacao = "procurando a carreira"
        log("AppCarreiraJogo " .. m.version .. ": pronto")
    end
    ctx.register("display_frame", m.display_frame)
    ctx.register("overlay_on", m.overlay_on)
    ctx.register("context_reset", m.context_reset)
    ctx.register("livecpk_make_key", m.make_key)
    ctx.register("set_teams", m.set_teams)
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
    v = tuple(int(x) for x in out.get('versao', '0').split('.') if x.isdigit())
    out['aberto'] = idade < VIVO_MAX_IDADE and v >= (0, 3)
    out['trocas'] = v >= (0, 4)
    out['plano'] = v >= (0, 5)
    out['formacao'] = v >= (0, 8)
    out['energia'] = v >= (0, 10)
    out['todos'] = v >= (0, 11)
    out['bandeiras'] = v >= (0, 13)
    out['menu'] = out['aberto'] and v >= (0, 15) and out.get('menu') == '1'
    # 4.45: o PES carregou o módulo antigo (o app instalou um novo depois): só vale ao reabrir o jogo
    import re as _re
    mv = _re.search(r'version = "([\d.]+)"', LUA)
    novo = tuple(int(x) for x in mv.group(1).split('.')) if mv else v
    out['reabrir'] = out['aberto'] and v < novo
    try:
        out['menu_hora'] = int(out.get('menu_hora') or 0)
    except ValueError:
        out['menu_hora'] = 0
    out['pronto'] = out['aberto'] and bool(out.get('base')) and not out['menu']
    return out


def ler_energia_partida(pasta_jogo, max_idade=60):
    """4.39 (módulo 0.18): energia em campo da partida em andamento. {'minuto', 'periodo', 'casa', 'fora',
    'lados': {0: [...], 1: [...]}} com itens {'pos', 'id', 'energia', 'sub'}; None se velho ou sem arquivo."""
    import time
    try:
        caminho = os.path.join(pasta(pasta_jogo), 'energia_partida.txt')
        if time.time() - os.path.getmtime(caminho) > max_idade:
            return None
        linhas = open(caminho, encoding='utf-8', errors='replace').read().splitlines()
    except OSError:
        return None
    out = {'lados': {0: [], 1: []}}
    for ln in linhas:
        if ln.startswith('e '):
            p = ln.split()
            try:
                lado, pos, pid, en, sub = (int(x) for x in p[1:6])
            except ValueError:
                continue
            out['lados'].setdefault(lado, []).append({'pos': pos, 'id': pid, 'energia': en, 'sub': sub})
        elif '=' in ln:
            k, v = ln.split('=', 1)
            out[k] = int(v) if v.lstrip('-').isdigit() else v
    return out if any(out['lados'].values()) else None


def em_campo(lado_lista):
    """Quem está em campo: as 11 primeiras posições da ordem do plano (o jogo troca a ordem a cada substituição;
    'sub' = 1 marca quem já entrou ou saiu)."""
    return [j for j in lado_lista if j['pos'] < 11]


def pedir_aplicar(pasta_jogo, sessao, conferir, setas=None, dias=None, dinheiro=0, orc_antes=None, trocas=None, plano=None,
                  energia=None, contratos=None, bandeiras=None):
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
    ln += [f'n {n} {i} {max(0, min(100, int(v)))}' for (n, i), v in (energia or {}).items()]
    ln += [f'k {n} {i} {fim.replace("-", "")} {int(sal)}' for (n, i), (fim, sal) in (contratos or {}).items()]
    ln += [f'v {n} {i} {int(off)} {int(mask)} {1 if on else 0}' for n, i, off, mask, on in (bandeiras or [])]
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


# ---------------------------------------------------------------- 0.9: sem Negociações e leitura ao vivo
def escrever_dica(pasta_jogo, orc, orc2, teto):
    """Orçamento (unidades de €100) do save, para o módulo achar o Master League sem o menu de Negociações."""
    import time
    p = pasta(pasta_jogo)
    os.makedirs(p, exist_ok=True)
    with open(os.path.join(p, 'dica_base.txt'), 'w', newline='\n') as f:
        f.write(f'id={int(time.time())}\norc={int(orc)}\norc2={int(orc2)}\nteto={int(teto)}\n')


def ancora_data(data):
    """Trecho que fica logo antes da data no Master League: ano u16 + dias do ano u16 + 0 u16 + ano u16 (o da data).
    data = datetime.date do save."""
    import struct, calendar
    return struct.pack('<HHHH', data.year, 366 if calendar.isleap(data.year) else 365, 0, data.year).hex()


def pedir_leitura(pasta_jogo, pares, data=None):
    """pares: [(nreg, id)] do elenco. O módulo escreve estado_jogo.txt a cada ~5 s.
    data (date do save): o módulo 0.12+ devolve também a data do jogo ao vivo."""
    p = pasta(pasta_jogo)
    os.makedirs(p, exist_ok=True)
    txt = 'leitura\n' + (f'd {ancora_data(data)}\n' if data else '') + ''.join(f'j {n} {i}\n' for n, i in pares)
    alvo = os.path.join(p, 'ler_jogo.txt')
    try:
        if open(alvo).read() == txt:
            return
    except OSError:
        pass
    with open(alvo, 'w', newline='\n') as f:
        f.write(txt)


def pedir_todos(pasta_jogo):
    """Pede ao módulo (0.11+) a tabela de todos os jogadores do Master League."""
    import time
    p = pasta(pasta_jogo)
    os.makedirs(p, exist_ok=True)
    pid = str(int(time.time()))
    with open(os.path.join(p, 'ler_todos.txt'), 'w', newline='\n') as f:
        f.write(pid + '\n')
    return pid


def ler_todos(pasta_jogo):
    """{'id', 'hora', 'jogadores': {id: {...}}} da última leitura (todos_jogadores.bin) ou None.
    valor e salário em euros; time_id None = sem clube; listas: transferencia/emprestimo/listado."""
    import struct
    p = pasta(pasta_jogo)
    try:
        cab = dict(l.split('=', 1) for l in open(os.path.join(p, 'todos_jogadores.txt')).read().split() if '=' in l)
        raw = open(os.path.join(p, 'todos_jogadores.bin'), 'rb').read()
    except (OSError, ValueError):
        return None
    out = {}
    for i in range(len(raw) // 24):
        pid, tm, val, sal, ano, mes, dia, dias, fl, seta, en = struct.unpack_from('<IIIIHBBBBBB', raw, i * 24)
        if not pid:
            continue
        out[pid] = {'time_id': None if tm == 0xFFFFFFFF else (tm & 0x3FFFFFFF) >> 14, 'valor': val * 100,
                    'salario': sal * 100, 'fim': f'{ano:04d}-{mes:02d}-{dia:02d}' if ano else None, 'dias': dias,
                    'transferencia': bool(fl & 1), 'emprestimo': bool(fl & 2), 'listado': bool(fl & 4),
                    'seta': seta, 'energia': en}
    return {'id': cab.get('id'), 'hora': int(cab.get('hora_unix') or 0), 'registros': int(cab.get('registros') or 0),
            'jogadores': out}


def ler_estado(pasta_jogo):
    """{'hora': unix, 'orc': €100, 'jogadores': {id: {'seta','dias','energia','fim','salario'}}} ou None."""
    try:
        linhas = open(os.path.join(pasta(pasta_jogo), 'estado_jogo.txt'), encoding='utf-8', errors='replace').read().splitlines()
    except OSError:
        return None
    out = {'jogadores': {}}
    for ln in linhas:
        if ln.startswith('hora_unix='):
            out['hora'] = int(ln.split('=', 1)[1] or 0)
        elif ln.startswith('orc='):
            out['orc'] = int(ln.split('=', 1)[1])
        elif ln.startswith('data='):
            out['data'] = ln.split('=', 1)[1].strip()
        elif ln.startswith('datas='):
            out['datas'] = ln.split('=', 1)[1].strip()
        elif ln.startswith('j '):
            x = ln.split()
            if len(x) >= 7:
                out['jogadores'][int(x[1])] = {'seta': int(x[2]), 'dias': int(x[3]), 'energia': int(x[4]),
                                               'fim': x[5], 'salario': int(x[6]) * 100}
    return out
