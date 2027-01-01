"""EXR QC input for the Blood review worker. The selected data window stays linear."""
import sys
from ctypes import CDLL, c_int, c_uint64, c_void_p
from pathlib import Path

import numpy as np
import OpenEXR

import exr

exr.np = np
exr.OpenEXR = OpenEXR

try:
    _banding = CDLL(str(Path(__file__).resolve().with_name("exr_pack.dll"))).pulse_banding
    _banding.argtypes = [c_void_p, c_void_p, c_int, c_int, c_int, c_int]
    _banding.restype = c_uint64
except (OSError, AttributeError):
    _banding = None


def luma_srgb(values):
    v = np.clip(values, 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


def degraus(line):
    # The first pixel of each plateau is its reference, as in qc/banding.rs.
    if len(line) < 18:
        return 0
    line = np.asarray(line, dtype=np.float32)
    # Identical neighbors cannot start a plateau; any change can cross 0.25
    # against the plateau's first pixel, even after many small differences.
    possible = np.flatnonzero(np.any(line[1:] != line[:-1], axis=1)) + 1
    ends = []
    start = 0
    for k in possible:
        if np.any(np.abs(line[k] - line[start]) >= 0.25):
            ends.append(k)
            start = k
    starts = np.array([0, *ends])
    if len(starts) < 3:
        return 0
    lengths = np.diff(np.append(starts, len(line)))
    levels = line[starts]
    d = np.diff(levels, axis=0)
    dominant = d[np.arange(len(d)), np.argmax(np.abs(d), axis=1)]
    clear = np.all((levels > 1.0) & (levels < 254.0), axis=1)
    step = ((lengths[1:] >= 6) & (lengths[:-1] >= 6) & clear[1:] & clear[:-1] &
            (np.abs(dominant) >= 0.5) & (np.abs(dominant) <= 3.0))
    triples = np.flatnonzero(step[1:] & step[:-1] & (np.sign(dominant[1:]) == np.sign(dominant[:-1])))
    if not len(triples):
        return 0
    marked = np.unique(triples[:, None] + [0, 1, 2])
    return int(lengths[marked].sum())


def banding(rgb):
    h, w, _ = rgb.shape
    ys, xs = range(0, h, max(1, h // 120)), range(0, w, max(1, w // 120))
    scan_h = luma_srgb(np.nan_to_num(rgb[ys], nan=0.0)) * 255
    scan_v = (luma_srgb(np.nan_to_num(rgb[:, xs], nan=0.0)) * 255).swapaxes(0, 1)
    return contar_banding(scan_h, scan_v, w, h)


def contar_banding(scan_h, scan_v, w, h):
    ys, xs = scan_h, scan_v
    if _banding is not None:
        rows = np.ascontiguousarray(scan_h, dtype=np.float32)
        cols = np.ascontiguousarray(scan_v, dtype=np.float32)
        marked = _banding(rows.ctypes.data, cols.ctypes.data, w, h, len(ys), len(xs))
    else:
        marked = sum(map(degraus, scan_h)) + sum(map(degraus, scan_v))
    return marked / (len(ys) * w + len(xs) * h)


def esticada(lines, n):
    if n < 3 or len(lines) < 3 or not len(lines[0]):
        return False
    return bool(np.any(lines[0] != lines[0, 0]) and np.array_equal(lines[0], lines[1]) and np.array_equal(lines[0], lines[2]))


_half_flags = None
try:
    _half_flags = CDLL(str(Path(__file__).resolve().with_name("exr_pack.dll"))).pulse_half_flags
    _half_flags.argtypes = [c_void_p, c_void_p, c_void_p, c_int]
    _half_flags.restype = c_int
except (OSError, AttributeError):
    pass

# Index the exact same float32 transfer on the original HALF values.
with np.errstate(invalid="ignore"):
    _half_srgb = luma_srgb(np.arange(65536, dtype=np.uint16).view(np.float16).astype(np.float32))*255


def medir_half(planes, w, h):
    flags = _half_flags(*(p.ctypes.data for p in planes), w*h)
    if flags & 2:
        return None
    def sample(y, x):
        return np.stack([p[y, x] for p in planes], axis=-1, dtype=np.float32)
    y = np.arange(36) * h // 36
    x = np.arange(64) * w // 64
    mini = luma_srgb(sample(y[:, None], x) @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32))
    media = float(mini.mean())
    flags |= 1 if media < 0.002 else 0
    def scan(lines):
        return np.stack([_half_srgb[p.view(np.uint16)] for p in lines],axis=-1)
    rows = scan([p[::max(1,h//120)] for p in planes])
    cols = scan([p[:,::max(1,w//120)].T for p in planes])
    flags |= 32 if contar_banding(rows,cols,w,h) > 0.05 else 0
    for vertical in (True, False):
        n = (w if vertical else h)//4
        if n >= 3:
            for sl in (slice(3), slice(None,-4,-1)):
                edge = sample(slice(None),sl).swapaxes(0,1) if vertical else sample(sl,slice(None))
                if esticada(edge.view(np.uint32),n):
                    return media, flags | 256, mini
    return media, flags, mini


def medir(path, layer):
    header = OpenEXR.File(path, header_only=True)
    groups = exr.camadas(header)
    found = next((item for item in groups if item[0] == layer), None)
    if layer and found is None:
        raise ValueError("A camada não existe neste quadro.")
    _, meta, names = found or groups[0]
    display = exr.janela(meta.header, "displayWindow")
    data = exr.janela(meta.header, "dataWindow")
    dw, dh = exr.tamanho(display)
    w, h = exr.tamanho(data)
    pixels = OpenEXR.File(path, separate_channels=True).parts[meta.part_index]
    channels, name_a = exr.papeis(names)
    with np.errstate(over="ignore", invalid="ignore"):
        zero = np.broadcast_to(np.float32(0), (h, w))
        planes = [exr.plano(pixels, name, data) if name else zero for name in channels]
        if (_half_flags and not name_a and data == display and 1920*1080 <= w*h <= 33554432
                and all(p.dtype==np.float16 and p.shape==(h,w) and p.flags.c_contiguous
                        and p.flags.aligned for p in planes)):
            fast = medir_half(planes,w,h)
            if fast is not None:
                return fast
        rgb = np.stack(planes, axis=-1, dtype=np.float32)
        alpha = exr.plano(pixels, name_a, data).astype(np.float32, copy=False) if name_a else None
        flags = 2 if np.any(~np.isfinite(rgb)) or (alpha is not None and np.any(~np.isfinite(alpha))) else 0
        flags |= 4 if np.count_nonzero(rgb < 0) * 1000 > rgb.size else 0
        flags |= 8 if np.any(np.isfinite(rgb) & (rgb > 30.0)) else 0
        if alpha is not None:
            semi = (alpha > 0) & (alpha < 1)
            n = np.count_nonzero(semi)
            if n > 500 and np.count_nonzero(semi & np.any(rgb > alpha[..., None] + 0.002, axis=2)) / n > 0.02:
                flags |= 16
        y = np.arange(36) * h // 36
        x = np.arange(64) * w // 64
        luma = rgb[y[:, None], x] @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        mini = luma_srgb(np.nan_to_num(luma, nan=0.0, posinf=1.0, neginf=0.0))
        media = float(mini.mean())
        flags |= 1 if media < 0.002 else 0
        flags |= 32 if banding(rgb) > 0.05 else 0
    ox, oy = data[0] - display[0], data[1] - display[1]
    flags |= 128 if ox < 0 or oy < 0 or ox + w > dw or oy + h > dh else 0
    x0, x1 = max(0, -ox), min(w, dw - ox)
    y0, y1 = max(0, -oy), min(h, dh - oy)
    if x0 < x1 and y0 < y1:
        bits = rgb[y0:y1, x0:x1].view(np.uint32)
        transposed = bits.swapaxes(0, 1)
        nx = min(dw // 4, x1 - x0)
        ny = min(dh // 4, y1 - y0)
        if ((ox <= 0 and esticada(transposed, nx)) or
            (ox + w >= dw and esticada(transposed[::-1], nx)) or
            (oy <= 0 and esticada(bits, ny)) or
            (oy + h >= dh and esticada(bits[::-1], ny))):
            flags |= 256
    return media, flags, mini


def main(layer, skip, *paths):
    if hasattr(OpenEXR, "set_global_thread_count"):
        OpenEXR.set_global_thread_count(3)
    def read(path):
        try:
            return medir(path, layer)
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
            return None
    previous = None
    for i, sample in enumerate(exr.analisar_em_ordem(paths, read)):
        if sample is not None:
            media, flags, mini = sample
            dif = -1.0 if previous is None else float(np.abs(previous - mini).mean())
            previous = mini
        else:
            media, dif, flags = 0.0, -1.0, 64
            previous = None
        if i or skip == "0":
            print(f"{media:.10f},{dif:.10f},{flags}", flush=True)


def luma_da_grade(path, layer):
    headers = OpenEXR.File(path, header_only=True)
    groups = exr.camadas(headers)
    selected = next((c for c in groups if c[0] == layer), None)
    if layer and selected is None:
        raise ValueError("A camada não existe neste quadro.")
    _, meta, names = selected or groups[0]
    display = exr.janela(meta.header, "displayWindow")
    data = exr.janela(meta.header, "dataWindow")
    exr.tamanho(display)
    exr.tamanho(data)
    part = OpenEXR.File(path, separate_channels=True).parts[meta.part_index]
    rgb, _ = exr.papeis(names)
    return tuple(exr.plano(part, nome, data) if nome else None for nome in rgb), display, data


def luma_amostrada(fonte, x, y):
    planos, display, data = fonte
    # Only sample the intersection. The rest of the display is empty black.
    ix = np.flatnonzero((x >= max(display[0], data[0])) & (x <= min(display[2], data[2])))
    iy = np.flatnonzero((y >= max(display[1], data[1])) & (y <= min(display[3], data[3])))
    saida = np.zeros((len(y), len(x)), dtype=np.int16)
    if not ix.size or not iy.size:
        return saida
    coords = np.ix_(y[iy] - data[1], x[ix] - data[0])
    linear = np.zeros((len(iy), len(ix)), dtype=np.float32)
    for peso, plano in zip((0.2126, 0.7152, 0.0722), planos, strict=True):
        if plano is not None:
            linear += peso * plano[coords].astype(np.float32, copy=False)
    np.nan_to_num(linear, copy=False, nan=0.0, posinf=1.0, neginf=0.0)
    steps = np.floor(np.clip(linear, 0, 1) * 16384 + 0.5) / 16384
    saida[np.ix_(iy, ix)] = np.floor(luma_srgb(steps) * 255 + 0.5)
    return saida


def comparar(camada, *paths):
    a_path = b_path = None
    for a, b in zip(paths[::2], paths[1::2], strict=True):
        if a != a_path:
            pa = luma_da_grade(a, camada)
            a_path = a
        if b != b_path:
            pb = luma_da_grade(b, camada)
            b_path = b
        da, db = pa[1], pb[1]
        aw, ah = exr.tamanho(da)
        bw, _ = exr.tamanho(db)
        gw = min(aw, bw, 960)
        gh = min(960, max(1, gw * ah // aw))
        x = da[0] + (np.arange(gw) * 2 + 1) * aw // (2 * gw)
        y = da[1] + (np.arange(gh) * 2 + 1) * ah // (2 * gh)
        with np.errstate(over="ignore", invalid="ignore"):
            mudou = np.count_nonzero(np.abs(luma_amostrada(pa, x, y) - luma_amostrada(pb, x, y)) > 2)
        print(1 if mudou * 2000 > gw * gh else 0, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "comparar":
        comparar(*sys.argv[2:])
    else:
        main(*sys.argv[1:])
