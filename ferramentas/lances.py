"""Analisa o partida_lances.bin (módulo AppCarreiraJogo 0.19) atrás dos contadores de chutes/defesas.

Uso: python3 ferramentas/lances.py partida_lances.bin [valor_final ...]

Mostra, para cada bloco (raiz, casa, fora), os bytes/u16 que só sobem durante a partida, de pouco em pouco
(como um contador), com o valor final. Se der valores finais (ex.: chutes 14 6 e defesas 3 5 da tela de
estatísticas), mostra primeiro os que terminam nesses números. Nos blocos de time, a parte dos jogadores
(+0xA8, 40 × 0x128) é mostrada como vaga/deslocamento.
"""
import struct
import sys

NOMES = {0: 'raiz', 1: 'casa', 2: 'fora'}


def ler(caminho):
    d = open(caminho, 'rb').read()
    i, fotos = 0, []
    while i + 16 <= len(d) and d[i:i + 2] == b'PL':
        tipo, per = d[i + 2], d[i + 3]
        minu, seg = struct.unpack_from('<HH', d, i + 4)
        hora, n = struct.unpack_from('<II', d, i + 8)
        fotos.append({'tipo': tipo, 'periodo': per, 'min': minu, 'seg': seg, 'hora': hora, 'b': d[i + 16:i + 16 + n]})
        i += 16 + n
    return fotos


def onde(tipo, off):
    if tipo and off >= 0xA8 and off < 0xA8 + 40 * 0x128:
        r = off - 0xA8
        return f'vaga {r // 0x128:2d} +0x{r % 0x128:03X}'
    return f'+0x{off:04X}'


def contadores(seq, larg):
    """Offsets cujo valor nunca desce, sobe de 1 em 1 (ou 2) e termina entre 1 e 60."""
    if len(seq) < 3:
        return []
    n = min(len(b) for b in seq)
    fmt = '<H' if larg == 2 else '<B'
    out = []
    for off in range(0, n - larg + 1, larg):
        vals = [struct.unpack_from(fmt, b, off)[0] for b in seq]
        if vals[0] > 2 or not (1 <= vals[-1] <= 60):
            continue
        ok, subidas = True, 0
        for a, b in zip(vals, vals[1:]):
            if b < a or b - a > 2:
                ok = False
                break
            subidas += b > a
        if ok and subidas >= 1:
            out.append((off, vals[-1], subidas))
    return out


def main():
    fotos = ler(sys.argv[1])
    alvo = {int(x) for x in sys.argv[2:]}
    print(len(fotos), 'fotos')
    for tipo in (0, 1, 2):
        seq = [f['b'] for f in fotos if f['tipo'] == tipo]
        if not seq:
            continue
        print(f'\n== {NOMES[tipo]}: {len(seq)} fotos')
        for larg in (1, 2):
            cs = contadores(seq, larg)
            cs.sort(key=lambda c: (c[1] not in alvo, c[0]))
            for off, fim, sub in cs[:120]:
                marca = ' <==' if fim in alvo else ''
                print(f'  {onde(tipo, off):18s} u{8 * larg:<2d} fim {fim:3d} subiu {sub:2d}x{marca}')


if __name__ == '__main__':
    main()
