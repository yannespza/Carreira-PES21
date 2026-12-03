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

LUA = r'''-- AppCarreiraJogo.lua (App de Carreira PES 21): pesquisa do Master League na memória do jogo aberto
-- Desvio igual ao do Master League Budget Manager (JamesHoward333): guarda o início do bloco do Master League
-- quando o jogo lê o orçamento (menu de Negociações). Só copia a memória quando o app pede.
local m = { version = "0.2" }
local HOOK = "\x8B\x87\xF4\xCB\x6E\x01\x89\x45\xC4\x48\x8D\x55\xC4\x48\x8D\x4D\xD0"
local TAM = %d
local hook_addr, cave, data_addr = nil, nil, nil
local PASTA, quadro, situacao, ultimo = nil, 0, "iniciando", nil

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

local function copiar(b, pedido)
    -- o Lua do jogo não tem os.remove/os.rename: grava direto e marca o pedido atendido no .txt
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
    escrever("ml_memoria.txt", string.format("versao=%%s\nbase=%%s\ntam=%%d\nhora_unix=%%s\natendido=%%s\n", m.version,
        memory.hex(b), TAM, tostring(os.time and os.time() or 0), pedido))
    situacao = "cópia feita (pedido " .. pedido .. ")"
    log("AppCarreiraJogo: memória do Master League copiada (" .. memory.hex(b) .. ")")
end

function m.display_frame(ctx)
    quadro = quadro + 1
    if quadro %% 120 ~= 0 then return end
    local p = io.open(PASTA .. "pedido_memoria.txt", "r")
    if not p then return end
    local pedido = p:read("*l")
    p:close()
    if not pedido or pedido == "" or pedido == ultimo then return end
    local b = base()
    if not b then
        if situacao ~= "esperando" then
            situacao = "esperando"
            escrever("ml_memoria.txt", "situacao=abra o menu de Negociações do Master League uma vez\n")
        end
        return
    end
    ultimo = pedido
    copiar(b, pedido)
end

function m.overlay_on(ctx)
    local b = base()
    return string.format("App Carreira · jogo aberto %%s\nMaster League na memória: %%s\nSituação: %%s", m.version,
        b and memory.hex(b) or "abra o menu de Negociações uma vez", situacao)
end

function m.init(ctx)
    PASTA = (ctx.sider_dir or ".\\") .. "GOGOSZ\\AppCarreira\\"
    if not (memory and memory.search_process and memory.allocate_codecave) then
        log("AppCarreiraJogo: este Sider não tem as funções de memória necessárias")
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
        situacao = "pronto"
        log("AppCarreiraJogo " .. m.version .. ": pronto (abra o menu de Negociações uma vez)")
    end
    ctx.register("display_frame", m.display_frame)
    ctx.register("overlay_on", m.overlay_on)
end

return m
''' % TAM_COPIA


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
