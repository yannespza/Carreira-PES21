"""5.0 (GOGOSZ Ultimate): modo SÓ LEITURA.

O app lê o save e os arquivos do jogo, mas não grava nada no save nem na pasta do jogo enquanto as gravações
não forem testadas com o Ultimate (selos .GOGOSZ / .GOGOSZ_ULTIMATE / .GOGOSZ_SALA e scripts do patch).

Duas camadas:
1. app.py desliga na origem tudo o que grava (Lua no jogo, kits, clima/torcida, transferências, verba, etc.).
2. Esta trava: qualquer escrita de arquivo dentro das pastas protegidas (pasta do jogo e pasta dos saves) é
   recusada aqui, mesmo que alguma função escape da camada 1. A pasta do próprio app fica liberada.
"""
import builtins
import os
import shutil

ATIVO = True
MOTIVO = 'Versão 5.0 em modo só leitura: o app não grava no save nem na pasta do jogo.'

_PROTEGIDAS = []      # pastas (minúsculas, normalizadas) onde o app não pode escrever
_LIBERADAS = []       # exceções dentro delas (a pasta do app)
_ORIG = {}
BLOQUEIOS = []        # últimos caminhos recusados (para o log e a tela Sistema)


def _norm(p):
    try:
        p = os.fspath(p)
        if isinstance(p, bytes):
            p = p.decode('utf-8', 'ignore')
        return os.path.normcase(os.path.realpath(os.path.abspath(p)))
    except Exception:
        return ''


def _dentro(p, raiz):
    return p == raiz or p.startswith(raiz.rstrip('\\/') + os.sep)


def bloqueado(caminho):
    if not ATIVO:
        return False
    p = _norm(caminho)
    if not p:
        return False
    if any(_dentro(p, r) for r in _LIBERADAS):
        return False
    return any(_dentro(p, r) for r in _PROTEGIDAS)


def _checar(caminho, acao):
    if bloqueado(caminho):
        BLOQUEIOS.append(f'{acao}: {caminho}')
        del BLOQUEIOS[:-30]
        raise PermissionError(f'{MOTIVO} ({acao}: {caminho})')


def proteger(pastas, liberar=()):
    """Define as pastas protegidas (pode ser chamada de novo quando a configuração muda)."""
    _PROTEGIDAS[:] = [_norm(p) for p in pastas if p and os.path.isabs(str(p))]
    _LIBERADAS[:] = [_norm(p) for p in liberar if p]
    _instalar()


def _instalar():
    if _ORIG:
        return
    _ORIG.update(open=builtins.open, replace=os.replace, rename=os.rename, remove=os.remove, unlink=os.unlink,
                 makedirs=os.makedirs, mkdir=os.mkdir, rmdir=os.rmdir, rmtree=shutil.rmtree, move=shutil.move,
                 copy=shutil.copy, copy2=shutil.copy2, copyfile=shutil.copyfile, copytree=shutil.copytree)

    def open_(file, mode='r', *a, **k):
        if isinstance(file, (str, bytes, os.PathLike)) and any(c in str(mode) for c in 'wax+'):
            _checar(file, 'gravar')
        return _ORIG['open'](file, mode, *a, **k)

    def replace_(src, dst, *a, **k):
        _checar(src, 'mover'); _checar(dst, 'substituir')
        return _ORIG['replace'](src, dst, *a, **k)

    def rename_(src, dst, *a, **k):
        _checar(src, 'mover'); _checar(dst, 'renomear')
        return _ORIG['rename'](src, dst, *a, **k)

    def remove_(p, *a, **k):
        _checar(p, 'apagar')
        return _ORIG['remove'](p, *a, **k)

    def unlink_(p, *a, **k):
        _checar(p, 'apagar')
        return _ORIG['unlink'](p, *a, **k)

    def makedirs_(p, *a, **k):
        if bloqueado(p) and not os.path.isdir(p):
            _checar(p, 'criar pasta')
        return _ORIG['makedirs'](p, *a, **k)

    def mkdir_(p, *a, **k):
        _checar(p, 'criar pasta')
        return _ORIG['mkdir'](p, *a, **k)

    def rmdir_(p, *a, **k):
        _checar(p, 'apagar pasta')
        return _ORIG['rmdir'](p, *a, **k)

    def rmtree_(p, *a, **k):
        _checar(p, 'apagar pasta')
        return _ORIG['rmtree'](p, *a, **k)

    def move_(src, dst, *a, **k):
        _checar(src, 'mover'); _checar(dst, 'mover')
        return _ORIG['move'](src, dst, *a, **k)

    # no Windows o copy2 do Python novo copia pelo sistema (CopyFile2), sem passar pelo open: trava aqui também
    def _copiador(nome):
        def f(src, dst, *a, **k):
            alvo = dst
            if nome != 'copytree' and os.path.isdir(dst):
                alvo = os.path.join(dst, os.path.basename(os.fspath(src)))
            _checar(alvo, 'copiar para')
            return _ORIG[nome](src, dst, *a, **k)
        return f

    shutil.copy, shutil.copy2, shutil.copyfile, shutil.copytree = (_copiador('copy'), _copiador('copy2'),
                                                                     _copiador('copyfile'), _copiador('copytree'))
    builtins.open = open_
    os.replace, os.rename, os.remove, os.unlink = replace_, rename_, remove_, unlink_
    os.makedirs, os.mkdir, os.rmdir = makedirs_, mkdir_, rmdir_
    shutil.rmtree, shutil.move = rmtree_, move_
