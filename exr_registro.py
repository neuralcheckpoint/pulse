# Compact linear EXR samples for point tracking and approved reference comparison.
import json
import sys

import numpy as np

from exr_analise import codifica, ler_planos, luma


def recorte(rgb, origem, cx, cy, raio):
    h, w = rgb.shape[:2]
    x = np.clip(np.arange(cx - raio, cx + raio + 1) - origem[0], 0, w - 1)
    y = np.clip(np.arange(cy - raio, cy + raio + 1) - origem[1], 0, h - 1)
    return np.sqrt(np.maximum(luma(rgb[y[:, None], x]), 0))


def grade(rgb, display, origem):
    w, h = display
    th, tw = rgb.shape[:2]
    gh = max(1, 128 * h // w)
    if gh > 8192:
        raise ValueError("Grade First/Last excede o limite.")
    resultado = np.zeros((gh, 128, 3), dtype=np.float32)
    for k in range(9):
        u = (np.arange(128, dtype=np.float32) + np.float32((k % 3) / 3) + np.float32(1 / 6)) / 128
        v = (np.arange(gh, dtype=np.float32) + np.float32((k // 3) / 3) + np.float32(1 / 6)) / gh
        x = (u * w).astype(np.int32) - origem[0]
        y = (v * h).astype(np.int32) - origem[1]
        valido = (x >= 0) & (x < tw) & ((y >= 0) & (y < th))[:, None]
        a = codifica(rgb[np.clip(y, 0, th - 1)[:, None], np.clip(x, 0, tw - 1)])
        resultado += np.where(valido[..., None], a, 0) / 9
    return resultado


def medir(args):
    modo, caminho, camada, mix, *params = args
    rgba, display, origem = ler_planos(caminho, camada, mix)
    rgb = rgba[..., :3]
    w, h = map(int, params[:2])
    if display != (w, h):
        raise ValueError("O displayWindow mudou dentro da sequência.")
    if modo == "grade" and len(params) == 2:
        amostras = [grade(rgb, display, origem)]
    elif modo == "recorte" and len(params) in (5, 7):
        raio, x, y = map(int, params[2:5])
        if raio not in (16, 64) or (raio == 16 and len(params) != 5):
            raise ValueError("Raio de registro inválido.")
        amostras = [recorte(rgb, origem, x, y, raio)]
        if len(params) == 7:
            ax, ay = map(int, params[5:])
            amostras.append(recorte(rgb, origem, ax, ay, raio))
    else:
        raise ValueError("Pedido de registro inválido.")
    for a in amostras:
        # Keep invalid pixels from turning a match or an MCP number into NaN.
        if not np.isfinite(a).all():
            raise ValueError("Amostra de registro EXR não finita.")
    return amostras


def worker():
    for dado in sys.stdin.buffer:
        try:
            args = json.loads(dado)
            amostras = medir(args)
        except (OSError, RuntimeError, TypeError, ValueError) as erro:
            print(erro, file=sys.stderr)
            sys.stdout.buffer.write(b"\x00")
        else:
            sys.stdout.buffer.write(b"\x01")
            for a in amostras:
                sys.stdout.buffer.write(np.asarray(a, dtype="<f4").tobytes())
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    if sys.argv[1:] != ["worker"]:
        sys.exit(2)
    worker()

