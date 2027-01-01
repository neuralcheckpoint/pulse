"""Optional D3D11 LUT for the EXR display worker. Analysis and exports bypass this module."""
from pathlib import Path
import ctypes as c

import numpy as np
from exr_lut import gerar


class VisorLut:
    def __init__(self, aplicar, warp):
        self.aplicar = aplicar
        self.warp = int(warp)
        from threading import Lock
        self.lock = Lock()
        self.lut = None
        self.dll = c.CDLL(str(Path(__file__).resolve().with_name("lut.dll")))
        self.dll.pulse_lut.argtypes = [c.c_void_p] * 5 + [c.c_int, c.c_int, c.c_float, c.c_void_p, c.c_int]
        self.dll.pulse_lut.restype = c.c_int
        self.dll.pulse_lut_close.argtypes = []
        self.dll.pulse_lut_close.restype = None
        self.falha = False
        self.usos = 0

    def fechar(self):
        self.dll.pulse_lut_close()
        self.lut = None

    def quadro(self, destino, cores, alpha, ganho):
        if self.falha or len(cores) != 3 or destino.ndim != 3:
            return False
        h, w, canais = destino.shape
        if (canais != 4 or not destino.flags.c_contiguous or not destino.flags.writeable
                or destino.dtype != np.uint8 or not 0 < w * h <= 33554432):
            return False
        for plane in (*cores, *((alpha,) if alpha is not None else ())):
            if (plane is None or plane.dtype != np.float16 or plane.shape != (h, w)
                    or not plane.flags.c_contiguous or not plane.flags.aligned):
                return False
        if self.lut is None:
            with self.lock:
                if self.lut is None:
                    self.lut = gerar(self.aplicar)
        ok = self.dll.pulse_lut(*(v.ctypes.data for v in cores), alpha.ctypes.data if alpha is not None else None,
                                destino.ctypes.data, w, h, ganho, self.lut.ctypes.data, self.warp)
        self.falha = ok != 1
        self.usos += int(not self.falha)
        return not self.falha

