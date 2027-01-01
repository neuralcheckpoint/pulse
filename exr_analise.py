"""Compact analysis samples from the EXR data window, in Rolo's precision."""

import json
import struct
import sys

import numpy as np
import OpenEXR
import exr


def _camada(caminho, camada):
    exr.OpenEXR = OpenEXR
    exr.np = np
    lista = exr.camadas(OpenEXR.File(caminho, header_only=True))
    return lista, next((c for c in lista if c[0] == camada), lista[0])


class PlanosHalf:
    """Materialize only the requested coordinates, preserving HALF precision."""
    def __init__(self, planes, h, w):
        self.planes = planes
        self.shape = (h,w,4)

    def __getitem__(self, key):
        y,x,*channels = key
        subset = self.planes[channels[0]] if channels else self.planes
        return np.stack([p[y,x] for p in subset],axis=-1,dtype=np.float32)


def ler_planos(caminho, camada, mix="", amostrar=False):
    """RGBA float32 with half precision, display size and data-window origin."""
    caminho = str(caminho)
    lista, (nome, meta, canais) = _camada(caminho, camada)
    dados = exr.janela(meta.header, "dataWindow")
    display = exr.janela(meta.header, "displayWindow")
    w, h = exr.tamanho(dados)
    dw, dh = exr.tamanho(display)
    partes = OpenEXR.File(caminho, separate_channels=True).parts
    nomes, alfa = exr.papeis(canais)
    termos = exr.termos(mix)
    if amostrar and nome not in termos and w*h >= 1920*1080:
        zero = np.broadcast_to(np.float16(0), (h,w))
        planes = [exr.plano(partes[meta.part_index],c,dados) if c is not None else zero
                  for c in (*nomes,alfa)]
        if all(p.dtype==np.float16 and p.shape==(h,w) for p in planes):
            return PlanosHalf(planes,h,w), (dw,dh), (dados[0]-display[0],dados[1]-display[1])
    rgba = np.zeros((h,w,4), np.float32)
    if nome in termos:
        # Rust sums the raw planes and rounds once, retaining the base alpha.
        for grupo, pesos in termos.items():
            item = next((c for c in lista if c[0] == grupo), None)
            if item is None or exr.janela(item[1].header, "dataWindow") != dados:
                continue
            parte = partes[item[1].part_index]
            for k, (canal, peso) in enumerate(zip(exr.papeis(item[2])[0], pesos)):
                if canal is not None:
                    rgba[..., k] += exr.plano(parte, canal, dados).astype(np.float32) * np.float32(peso)
    else:
        for k, canal in enumerate(nomes):
            if canal is not None:
                rgba[..., k] = exr.plano(partes[meta.part_index], canal, dados)
    if alfa is not None:
        rgba[..., 3] = exr.plano(partes[meta.part_index], alfa, dados)
    # Rust saturates finite floats at half range, keeping NaN/Inf as-is.
    np.clip(rgba, -65504, 65504, out=rgba, where=np.isfinite(rgba))
    return rgba.astype(np.float16).astype(np.float32), (dw, dh), (dados[0] - display[0], dados[1] - display[1])


def codifica(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= np.float32(0.0031308), np.float32(12.92) * v,
                    np.float32(1.055) * np.power(v, np.float32(1.0 / 2.4)) - np.float32(0.055))


def luma(rgb):
    return np.float32(0.2126) * rgb[..., 0] + np.float32(0.7152) * rgb[..., 1] + np.float32(0.0722) * rgb[..., 2]


def arredonda(v):
    return np.floor(np.asarray(v, dtype=np.float64) + 0.5)


def grade(rgba):
    h, w = rgba.shape[:2]
    gw, gh = 256, max(1, 256 * h // w)
    if gw * gh > 1048576:
        raise ValueError("Grade EXR acima do limite do player.")
    xs = np.arange(gw * 4).reshape(gw, 4) * w // (gw * 4)
    ys = np.arange(gh * 4).reshape(gh, 4) * h // (gh * 4)
    y_acc = np.zeros((gh, gw), np.float32)
    a_acc = np.zeros_like(y_acc)
    for j in range(4):
        for i in range(4):
            pixels = rgba[ys[:, j, None], xs[None, :, i]]
            y_acc += codifica(luma(pixels))
            a_acc += np.clip(pixels[..., 3], 0, 1)
    return tuple(arredonda(np.nan_to_num(v, nan=0.0) * np.float32(65535.0 / 16)).astype("<u2")
                 for v in (y_acc, a_acc))


def ruido(rgba, display, origem, regiao):
    h, w = rgba.shape[:2]
    dw, dh = display
    ox, oy = origem
    x, y, rw, rh = map(np.float32, regiao)
    x, y = np.float32(np.clip(x, 0, 1)), np.float32(np.clip(y, 0, 1))
    rw = np.float32(np.clip(rw, 0, np.float32(1) - x))
    rh = np.float32(np.clip(rh, 0, np.float32(1) - y))

    def ponto(f, d, o, n):
        return min(n, max(0, int(arredonda(f * np.float32(d))) - o))

    x0, y0 = ponto(x, dw, ox, w), ponto(y, dh, oy, h)
    w, h = ponto(x + rw, dw, ox, w) - x0, ponto(y + rh, dh, oy, h) - y0
    if min(w, h) < 16:
        return None
    if w * h > 1_000_000:
        escala = np.sqrt(np.float32(1_000_000) / np.float32(w * h))
        cw, ch = max(16, int(np.float32(w) * escala)), max(16, int(np.float32(h) * escala))
        x0, y0 = x0 + (w - cw) // 2, y0 + (h - ch) // 2
        w, h = cw, ch
    rgb = codifica(rgba[y0:y0+h, x0:x0+w, :3])
    if not np.isfinite(rgb).all():
        return None
    y = luma(rgb)

    def sigma(plano):
        soma = np.zeros((h-2, w-2), dtype=np.float32)
        for j in range(3):
            for i in range(3):
                soma += plano[j:j+h-2, i:i+w-2]
        centro = plano[1:-1, 1:-1]
        residuos = (centro - (soma - centro) / np.float32(8)).reshape(-1)
        n = residuos.size // 2
        residuos.partition(n)
        desvios = np.abs(residuos - residuos[n])
        desvios.partition(n)
        return desvios[n] * np.float32(1.4826) / np.sqrt(np.float32(1.125))

    sr, sb = sigma(rgb[..., 0] - y), sigma(rgb[..., 2] - y)
    return sigma(y), np.sqrt((sr * sr + sb * sb) / np.float32(2))


def grade_pedido(rgba, gw, gh):
    h, w = rgba.shape[:2]
    x = (2 * np.arange(gw) + 1) * w // (2 * gw)
    y = (2 * np.arange(gh) + 1) * h // (2 * gh)
    valores = np.nan_to_num(luma(rgba[y[:, None], x]), nan=0.0)
    ind = arredonda(np.clip(valores, 0, 1) * np.float32(16384)).astype(np.intp)
    curva = arredonda(codifica(np.arange(16385, dtype=np.float32) / np.float32(16384)) * np.float32(255))
    return curva[ind].astype(np.uint8)


def grao_worker(entrada, saida):
    for linha in entrada:
        pedido = json.loads(linha)
        with np.errstate(invalid="ignore"):
            for fonte in pedido:
                medida = None
                if fonte:
                    caminho, camada, mix, *regiao = fonte
                    try:
                        medida = ruido(*ler_planos(caminho, camada, mix, amostrar=True), list(map(float, regiao)))
                    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
                        pass
                saida.write(struct.pack("<Bff", 1, *medida) if medida is not None else bytes(9))
        saida.flush()
    return 0


def main(args):
    if hasattr(OpenEXR, "set_global_thread_count"):
        OpenEXR.set_global_thread_count(3)
    if args == ["grao-worker"]:
        return grao_worker(sys.stdin.buffer, sys.stdout.buffer)
    modo, camada, mix, caminho, *resto = args
    saida = sys.stdout.buffer
    with np.errstate(invalid="ignore"):
        if modo == "grade":
            def read(arquivo):
                try:
                    with np.errstate(invalid="ignore"):
                        return grade(ler_planos(arquivo, camada, mix, amostrar=True)[0])
                except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
                    return None
            for sample in exr.analisar_em_ordem((caminho, *resto),read):
                if sample is None:
                    saida.write(struct.pack("<I", 0))
                else:
                    l,a = sample
                    saida.write(struct.pack("<I", l.shape[0]))
                    saida.write(l.tobytes())
                    saida.write(a.tobytes())
                saida.flush()
        elif modo == "grao":
            medida = ruido(*ler_planos(caminho, camada, mix, amostrar=True), list(map(float, resto)))
            if medida is not None:
                saida.write(struct.pack("<ff", *medida))
        elif modo == "pedido":
            outro, wa, ha, wb = resto
            # An empty path identifies a video whose sample is computed by Blood.
            a = ler_planos(caminho, camada, mix)[0] if caminho else None
            b = ler_planos(outro, camada)[0] if outro else None
            aw, ah = (int(wa), int(ha)) if a is None else (a.shape[1], a.shape[0])
            bw = int(wb) if b is None else b.shape[1]
            gw = min(aw, bw, 960)
            gh = max(1, gw * ah // aw)
            if not (0 < gw and gw * gh <= 32_000_000):
                raise ValueError("Grade do pedido acima do limite do player.")
            saida.write(struct.pack("<II", gw, gh))
            for pixels in (a, b):
                if pixels is not None:
                    saida.write(grade_pedido(pixels, gw, gh).tobytes())
        else:
            return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        raise SystemExit(2)
