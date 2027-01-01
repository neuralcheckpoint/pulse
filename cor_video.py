"""Converte quadros de reprodução BGRA64 em BGRA de tela, sem perder precisão antes da curva."""

from contextlib import nullcontext
import os
import subprocess
import sys

import numpy as np

import exr
from dependencias import ffmpeg_programa


def linearizar(rgb, curva):
    if curva == 1:
        pq = np.power(rgb, 1.0 / 78.84375)
        num = np.maximum(pq - 0.8359375, 0.0)
        den = np.maximum(18.8515625 - 18.6875 * pq, 1e-6)
        return (10000.0 / 203.0) * np.power(num / den, 1.0 / 0.1593017578125)
    if curva == 2:
        return 3.7741 * np.where(
            rgb <= 0.5, rgb * rgb / 3.0,
            (np.exp((rgb - 0.55991073) / 0.17883277) + 0.28466892) / 12.0,
        )
    return np.where(rgb <= 0.04045, rgb / 12.92, np.power((rgb + 0.055) / 1.055, 2.4))


def quadro(pixels, curva, bt2020, tm, ganho, canal, aplicar):
    rgb = linearizar(pixels[:, 2::-1].astype(np.float32) / 65535.0, curva)
    if bt2020:
        matriz = np.array([
            [1.660491, -0.587641, -0.072850],
            [-0.124550, 1.132900, -0.008349],
            [-0.018151, -0.100579, 1.118730],
        ], dtype=np.float32)
        rgb = np.einsum("ij,nj->ni", matriz, rgb)
    rgb *= ganho
    if canal:
        if 1 <= canal <= 3:
            canal_rgb = rgb[:, canal - 1]
        elif canal == 4:
            canal_rgb = pixels[:, 3].astype(np.float32) * (ganho / 65535.0)
        else:
            canal_rgb = np.einsum("j,nj->n", [0.2126, 0.7152, 0.0722], rgb)
        rgb = np.repeat(canal_rgb[:, None], 3, axis=1).astype(np.float32, copy=False)
    if aplicar:
        rgb = np.ascontiguousarray(rgb)
        aplicar(rgb)
    else:
        if tm:
            x = np.maximum(rgb, 0.0)
            # Factor the fit for large linear values to avoid overflow at high gains.
            inv = 1.0 / np.maximum(x, 1.0)
            y = x * inv
            rgb = y * (2.51 * y + 0.03 * inv) / (y * (2.43 * y + 0.59 * inv) + 0.14 * inv ** 2)
        rgb = np.clip(rgb, 0.0, 1.0)
        rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * np.power(rgb, 1 / 2.4) - 0.055)
    bgra = np.empty((len(pixels), 4), dtype=np.uint8)
    bgra[:, :3] = np.floor(np.clip(np.nan_to_num(rgb[:, ::-1]), 0.0, 1.0) * 255.0 + 0.5)
    bgra[:, 3] = (pixels[:, 3].astype(np.uint32) * 255 + 32767) // 65535
    return bgra


def main(args):
    sem_ocio, config, entrada, display, view, look, w, h, curva, prim, tm, stops, canal, *ff_args = args
    tamanho = int(w) * int(h) * 8
    if not 0 < tamanho <= 536870912:
        return 2
    exr.np = np
    cor = nullcontext(None) if sem_ocio == "1" else exr.cor(sem_ocio, config, entrada, display, view, look)
    saida = sys.stdout.buffer
    ffmpeg = os.environ.get("PULSE_FFMPEG") or ffmpeg_programa("ffmpeg.exe")
    with cor as aplicar:
        if sem_ocio == "0" and aplicar is None:
            return 2
        with subprocess.Popen(
            [ffmpeg, *ff_args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
        ) as decoder:
            try:
                while dados := decoder.stdout.read(tamanho):
                    if len(dados) != tamanho:
                        return 2
                    pixels = np.frombuffer(dados, dtype="<u2").reshape((-1, 4))
                    bgra = quadro(pixels, int(curva), prim == "1", tm == "1", 2 ** float(stops), int(canal), aplicar)
                    saida.write(memoryview(bgra).cast("B"))
                    saida.flush()
                return decoder.wait()
            finally:
                if decoder.poll() is None:
                    decoder.kill()


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (BrokenPipeError, OSError, RuntimeError, ValueError, ImportError):
        raise SystemExit(2)
