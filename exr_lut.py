"""Bake the Pulse OCIO processor into the Rolo viewer's 3D LUT layout."""

import numpy as np


LADO = 129
LOG_MIN = -12.5
LOG_MAX = 7.5


def gerar(aplicar):
    """Return C-contiguous float16 RGBA indexed by [blue, green, red]."""
    # Match rolo_ocio.py: evaluate in double precision, then store in float32.
    eixo = np.array(
        [2.0 ** (LOG_MIN + (LOG_MAX - LOG_MIN) * i / (LADO - 1)) for i in range(LADO)],
        dtype=np.float32,
    )
    rgb = np.empty((LADO, LADO, LADO, 3), dtype=np.float32)
    rgb[..., 0] = eixo
    rgb[..., 1] = eixo[None, :, None]
    rgb[..., 2] = eixo[:, None, None]
    aplicar(rgb)
    rgba = np.empty((LADO, LADO, LADO, 4), dtype=np.float16)
    rgba[..., :3] = rgb
    rgba[..., 3] = 1
    return rgba
