"""Optional Windows fast path. Preserve the NumPy implementation for other layouts."""
from ctypes import CDLL, c_int, c_void_p
from pathlib import Path
import numpy as np

try:
    _pack = CDLL(str(Path(__file__).resolve().with_suffix(".dll"))).pulse_pack
    _pack.argtypes = [c_void_p] * 7 + [c_int] * 3
    _pack.restype = None
except (OSError, AttributeError):
    _pack = None


def empacotar(dst, colors, alpha, table, alpha_table):
    if _pack is None or len(colors) != 3 or dst.ndim != 3:
        return False
    h, w, c = dst.shape
    pitch = dst.strides[0]
    if (c != 4 or not dst.flags.writeable or dst.dtype != np.uint8 or dst.strides[1:] != (4, 1)
            or not (0 < w * 4 <= pitch and 0 < h * pitch < 2**31)):
        return False
    for plane in (*colors, *((alpha,) if alpha is not None else ())):
        if (plane is None or plane.shape != (h,w) or plane.dtype != np.float16
                or not plane.flags.c_contiguous or not plane.flags.aligned):
            return False
    for lut in (table, alpha_table):
        if lut.dtype != np.uint8 or not lut.flags.c_contiguous or lut.size != 65536:
            return False
    red, green, blue = colors
    _pack(blue.ctypes.data, green.ctypes.data, red.ctypes.data, alpha.ctypes.data if alpha is not None else None,
          table.ctypes.data, alpha_table.ctypes.data, dst.ctypes.data, pitch, w, h)
    return True

