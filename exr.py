"""OpenEXR codec for the Blood player. stdout carries metadata or BGRA frames."""

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from contextlib import contextmanager
from functools import lru_cache


def processador(config, entrada, display, view, look):
    import PyOpenColorIO as ocio

    cfg = ocio.Config.CreateFromFile(config)
    entrada = entrada or cfg.getColorSpace("scene_linear").getName()
    display = display or cfg.getDefaultDisplay()
    view = view or cfg.getDefaultView(display)
    grupo = ocio.GroupTransform()
    if look and look != "-":
        grupo.appendTransform(ocio.LookTransform(src=entrada, dst=entrada, looks=look))
    grupo.appendTransform(ocio.DisplayViewTransform(src=entrada, display=display, view=view))
    return cfg.getProcessor(grupo).getDefaultCPUProcessor()


def ler_pixels(pipe, pixels):
    if pipe.readinto(memoryview(pixels).cast("B")) != pixels.nbytes:
        raise RuntimeError("Resposta incompleta do OCIO.")


def ocio_worker(args):
    import array

    entrada, saida = sys.stdin.buffer, sys.stdout.buffer
    try:
        cpu = processador(*args)
    except Exception as erro:
        saida.write(linha("ERRO", erro))
        return 2
    saida.write(b"OK\n")
    saida.flush()
    pixels = array.array("f")
    while tamanho := entrada.read(4):
        (nbytes,) = struct.unpack("<I", tamanho)
        if len(pixels) * pixels.itemsize != nbytes:
            pixels = array.array("f", [0]) * (nbytes // 4)
        if entrada.readinto(pixels) != nbytes:
            raise RuntimeError("Entrada incompleta do OCIO.")
        cpu.applyRGB(pixels)
        saida.write(pixels)
        saida.flush()
    return 0


def ambiente_ocio(python_ocio, enumerar=False):
    nukes = sorted((Path(os.environ.get("ProgramFiles", "C:/Program Files"))).glob("Nuke*"), reverse=True)
    padroes = [p for nuke in nukes for p in (nuke / "plugins/OCIOConfigs/configs").glob("*cg-config*aces-v1.3*.ocio")]
    alternativas = [p for nuke in nukes for p in (nuke / "plugins/OCIOConfigs").rglob("*.ocio")] if enumerar else []
    config = os.environ.get("OCIO") or str(next(iter(padroes), "ocio://cg-config-latest"))
    configs = list(dict.fromkeys([config, *(str(p) for p in padroes + alternativas)]))
    candidatos = []
    if python := os.environ.get("PULSE_PYTHON") or os.environ.get("ROLO_PYTHON"):
        candidatos.append((python, None))
    candidatos += [(str(nuke / "python.exe"), nuke / "pythonextensions/site-packages") for nuke in nukes]
    if instalado := python_ocio():
        candidatos.append((str(instalado), None))
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Rolo/ocio/python.exe"
    if local.is_file():
        candidatos.append((str(local), None))
    candidatos.append((sys.executable, None))
    return configs, candidatos


@contextmanager
def cor(sem_ocio, config, entrada, display, view, look):
    if sem_ocio == "1":
        yield None
        return
    # The embedded OCIO worker has no access to the Pulse script directory.
    from dependencias import python_ocio

    configs, candidatos = ambiente_ocio(python_ocio)
    caminho = config or configs[0]
    pedido = (caminho, entrada, display, view, look)
    ultimo_erro = ""
    for python, modulos in candidatos:
        ambiente = dict(os.environ)
        if modulos:
            ambiente["PYTHONPATH"] = str(modulos)
        try:
            filho = subprocess.Popen(
                [python, "-B", "-X", "utf8", __file__, "ocio", *pedido],
                env=ambiente, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            continue
        with filho:
            status = filho.stdout.readline()
            if status != b"OK\n":
                if status.startswith(b"ERRO\t"):
                    erro = status.decode("utf-8", "replace").strip().split("\t", 1)[1]
                    if "No module named" not in erro:
                        ultimo_erro = erro
                filho.stdin.close()
                continue

            def aplicar(pixels):
                filho.stdin.write(struct.pack("<I", pixels.nbytes))
                filho.stdin.write(memoryview(pixels).cast("B"))
                filho.stdin.flush()
                ler_pixels(filho.stdout, pixels)

            try:
                yield aplicar
            finally:
                filho.stdin.close()
            return
    if config or entrada or display or view or look or os.environ.get("OCIO"):
        raise ValueError(ultimo_erro or "PyOpenColorIO indisponível para a configuração pedida.")
    yield None


def separar(parte, canal):
    prefixo, _, curto = canal.rpartition(".")
    if not parte or prefixo == parte or prefixo.startswith(parte + "."):
        return prefixo or parte or "rgba", curto
    return f"{parte}.{prefixo}" if prefixo else parte, curto


def janela(header, nome):
    minimo, maximo = header[nome]
    return tuple(map(int, (*minimo, *maximo)))


def tamanho(caixa):
    x0, y0, x1, y1 = caixa
    w, h = x1 - x0 + 1, y1 - y0 + 1
    if not (0 < w <= 32768 and 0 < h <= 32768 and w * h <= 67108864):
        raise ValueError("Janela EXR fora do limite de dimensões do player.")
    return w, h


def camadas(exr):
    resultado = []
    for parte in exr.parts:
        h = parte.header
        if h["type"] not in (OpenEXR.scanlineimage, OpenEXR.tiledimage):
            continue
        grupos = {}
        for canal in sorted(h["channels"], key=lambda c: c.name):
            if canal.xSampling != 1 or canal.ySampling != 1:
                continue
            grupo, curto = separar(h.get("name", ""), canal.name)
            grupos.setdefault(grupo, {})[curto.lower()] = canal.name
        resultado.extend((nome, parte, canais) for nome, canais in grupos.items())
    if not resultado:
        raise ValueError("EXR sem canais planos legíveis.")
    return sorted(resultado, key=lambda info: info[0] != "rgba")


def papeis(canais):
    def achar(*nomes):
        return next((v for k, v in canais.items() if k in nomes), None)

    rgb = (achar("r", "red", "x", "u"), achar("g", "green", "y", "v"), achar("b", "blue", "z"))
    if sum(c is not None for c in rgb) <= 1:
        rgb = (next((c for c in rgb if c is not None), next(iter(canais.values()))),) * 3
    return rgb, achar("a", "alpha")


def quantizar(valores):
    np.fmax(valores, 0, out=valores)
    np.minimum(valores, 1, out=valores)
    valores *= 255
    valores += 0.5
    return valores.astype(np.uint8)


def srgb(rgb):
    np.clip(rgb, 0, 1, out=rgb)
    return np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)


def sobrepor(display, dados):
    x, y = max(display[0], dados[0]), max(display[1], dados[1])
    fim_x, fim_y = min(display[2], dados[2]) + 1, min(display[3], dados[3]) + 1
    if x >= fim_x or y >= fim_y:
        return None
    def relativo(caixa):
        return np.s_[y - caixa[1]:fim_y - caixa[1], x - caixa[0]:fim_x - caixa[0]]
    return relativo(display), relativo(dados)


def plano(parte, nome, dados):
    w, h = tamanho(dados)
    pixels = parte.channels[nome].pixels
    if pixels.shape != (h, w):
        raise ValueError("Canal EXR incompleto.")
    return pixels


def termos(pedido):
    campos = pedido.split("\t") if pedido else []
    if len(campos) % 4:
        raise ValueError("Pesos de light groups inválidos.")
    return {campos[i]: tuple(map(float, campos[i + 1:i + 4])) for i in range(0, len(campos), 4)}


def fontes(caminho, selecao, esperado, mix):
    info = OpenEXR.File(caminho, header_only=True)
    lista = camadas(info)
    base = next((c for c in lista if c[0] == selecao), lista[0])
    display = janela(base[1].header, "displayWindow")
    w, h = tamanho(display)
    if (w, h) != esperado:
        raise ValueError("O displayWindow mudou dentro da sequência.")
    escolhidas = [base]
    if mix and base[0] in mix:
        escolhidas.extend(c for c in lista if c[0] != base[0] and c[0] in mix)
    for _, meta, _ in escolhidas:
        tamanho(janela(meta.header, "dataWindow"))

    exr = OpenEXR.File(caminho, separate_channels=True)
    for i, (grupo, meta, nomes) in enumerate(escolhidas):
        dados = janela(meta.header, "dataWindow")
        cortes = sobrepor(display, dados)
        if cortes is None:
            continue
        destino, origem = cortes
        parte = exr.parts[meta.part_index]
        canais, alpha = papeis(nomes)
        pesos = mix.get(grupo, (1.0, 1.0, 1.0))
        cores = tuple(plano(parte, nome, dados)[origem] if nome and peso else None
                      for nome, peso in zip(canais, pesos))
        a = None if i or alpha is None else plano(parte, alpha, dados)[origem]
        yield destino, cores, a, pesos, i == 0


def linear(caminho, selecao, esperado, mix):
    for destino, cores, alpha, pesos, base in fontes(caminho, selecao, esperado, mix):
        # Independent data windows can leave light coverage outside beauty.
        rgb = np.zeros((destino[0].stop - destino[0].start,
                        destino[1].stop - destino[1].start, 3), dtype=np.float32)
        for k, (canal, peso) in enumerate(zip(cores, pesos)):
            if canal is not None:
                rgb[..., k] = canal
                rgb[..., k] *= peso
        yield destino, rgb, alpha, base


@lru_cache(maxsize=4)
def tabelas_half(ganho):
    # Every HALF bit pattern goes through the same float32 math as full frames.
    valores = np.arange(65536, dtype=np.uint16).view(np.float16).astype(np.float32)
    with np.errstate(invalid="ignore", over="ignore"):
        return quantizar(srgb(valores * ganho)), quantizar(valores)


def quadro_srgb(caminho, selecao, esperado, ganho, saida):
    for destino, cores, alpha, _, _ in fontes(caminho, selecao, esperado, {}):
        vista = saida[destino]
        tabela_rgb, tabela_alpha = tabelas_half(ganho)
        if _pack and _pack(vista, cores, alpha, tabela_rgb, tabela_alpha):
            continue
        for i, canal in enumerate(reversed(cores)):
            if canal is None:
                continue
            if canal.dtype == np.float16:
                vista[..., i] = tabela_rgb[canal.view(np.uint16)]
            else:
                valores = canal.astype(np.float32)
                valores *= ganho
                vista[..., i] = quantizar(srgb(valores))
        if alpha is None:
            vista[..., 3] = 255
        elif alpha.dtype == np.float16:
            vista[..., 3] = tabela_alpha[alpha.view(np.uint16)]
        else:
            vista[..., 3] = quantizar(alpha.astype(np.float32))


def quadro(caminho, selecao, esperado, ganho, aplicar, mix=None, visor=None):
    w, h = esperado
    tamanho((0, 0, w - 1, h - 1))
    # Fast path keeps RGB at data-window size for ordinary frames.
    if not mix:
        saida = np.zeros((h, w, 4), dtype=np.uint8)
        if aplicar is None:
            quadro_srgb(caminho, selecao, esperado, ganho, saida)
            return saida
        if visor is not None and not visor.falha:
            for destino, cores, alpha, _, _ in fontes(caminho, selecao, esperado, {}):
                if saida[destino].shape == saida.shape and visor.quadro(saida, cores, alpha, ganho):
                    return saida
            # A partial data window or FLOAT input requires the exact CPU path.
        for destino, rgb, alpha, _ in linear(caminho, selecao, esperado, {}):
            rgb *= ganho
            aplicar(rgb)
            saida[destino][..., :3] = quantizar(rgb[..., ::-1])
            saida[destino][..., 3] = 255 if alpha is None else quantizar(alpha.astype(np.float32))
        return saida
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    saida = np.zeros((h, w, 4), dtype=np.uint8)
    for destino, cores, alpha, base in linear(caminho, selecao, esperado, mix):
        rgb[destino] += cores
        if base:
            saida[destino][..., 3] = 255 if alpha is None else quantizar(alpha.astype(np.float32))
    rgb *= ganho
    if aplicar:
        aplicar(rgb)
    else:
        rgb = srgb(rgb)
    saida[..., :3] = quantizar(rgb[..., ::-1])
    return saida


def rgba_linear(caminho, selecao, esperado, mix):
    w, h = esperado
    tamanho((0, 0, w - 1, h - 1))
    rgba = np.zeros((h, w, 4), dtype="<f4")
    for destino, rgb, alpha, base in linear(caminho, selecao, esperado, mix):
        # Assignment preserves negative zero in the source; later terms are sums.
        if base:
            rgba[destino][..., :3] = rgb
            rgba[destino][..., 3] = 1 if alpha is None else alpha
        else:
            rgba[destino][..., :3] += rgb
    return rgba


def conjuntos(exr, lista, ler_manifesto=False):
    declarados = {}
    for parte in exr.parts:
        for chave, nome in parte.header.items():
            if not (chave.startswith("cryptomatte/") and chave.endswith("/name") and isinstance(nome, str)):
                continue
            ranks = [c for c in lista if c[0].startswith(nome) and
                     len(c[0]) == len(nome) + 2 and c[0][-2:].isascii() and c[0][-2:].isdigit()]
            if not ranks:
                continue
            if not ler_manifesto:
                declarados[nome] = None
                continue
            try:
                manifesto = json.loads(parte.header.get(chave[:-4] + "manifest", "{}"))
            except (ValueError, TypeError):
                manifesto = {}
            nomes = {}
            if isinstance(manifesto, dict):
                for objeto, hex_id in manifesto.items():
                    try:
                        if len(hex_id) != 8:
                            continue
                        bits = int(hex_id, 16)
                    except (ValueError, TypeError):
                        continue
                    # Cryptomatte stores IDs as normal float32 values.
                    if ((bits >> 23) & 255) in (0, 255):
                        bits ^= 1 << 23
                    nomes[bits] = objeto
            declarados[nome] = (sorted(ranks, key=lambda c: c[0]), nomes)
    return declarados


def crypto_pares(exr, ranks, display):
    for _, meta, nomes in ranks:
        dados = janela(meta.header, "dataWindow")
        cortes = sobrepor(display, dados)
        if cortes is None:
            continue
        destino, origem = cortes
        parte = exr.parts[meta.part_index]
        for id_nomes, cob_nomes in ((("r", "red"), ("g", "green")), (("b", "blue"), ("a", "alpha"))):
            id_canal = next((nomes[n] for n in id_nomes if n in nomes), None)
            cob_canal = next((nomes[n] for n in cob_nomes if n in nomes), None)
            if id_canal and cob_canal:
                ids = plano(parte, id_canal, dados)[origem]
                if ids.dtype == np.float32:
                    yield destino, ids.view(np.uint32), plano(parte, cob_canal, dados)[origem]


def png16(path, values):
    import zlib

    h, w = values.shape
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = bytes.fromhex("89504e470d0a1a0a")
    scanlines = b"".join(bytes(1) + row.tobytes() for row in values.astype(">u2"))
    with open(path, "xb") as output:
        output.write(png)
        output.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)))
        output.write(chunk(b"IDAT", zlib.compress(scanlines)))
        output.write(chunk(b"IEND", b""))


def crypto_cobertura(exr, ranks, window, ids):
    w, h = tamanho(window)
    if w * h > 16_000_000:
        raise ValueError("A máscara Cryptomatte excede 16 milhões de pixels.")
    cobertura = np.zeros((h, w), dtype=np.float32)
    for destino, canal, peso in crypto_pares(exr, ranks, window):
        cobertura[destino] += np.where(np.isin(canal, ids), peso, 0)
    return np.clip(np.nan_to_num(cobertura), 0, 1)


def cryptomatte(caminho, selecao, conjunto, ids, acao, x, y, esperado):
    info = OpenEXR.File(caminho, header_only=True)
    lista = camadas(info)
    declarados = conjuntos(info, lista, ler_manifesto=True)
    if conjunto not in declarados:
        raise ValueError("O quadro não tem esse conjunto Cryptomatte.")
    ranks, manifesto = declarados[conjunto]
    base = next((c for c in lista if c[0] == selecao), lista[0])
    display = janela(base[1].header, "displayWindow")
    w, h = tamanho(display)
    if (w, h) != esperado:
        raise ValueError("O displayWindow mudou dentro da sequência.")
    for _, parte, _ in ranks:
        tamanho(janela(parte.header, "dataWindow"))
    mcp = json.loads(acao[4:]) if acao.startswith("mcp:") else None
    if mcp is not None and "nomes" in mcp:
        inverso = {nome: valor for valor, nome in manifesto.items()}
        pedidos = mcp["nomes"] or []
        desconhecidos = [n for n in pedidos if n not in inverso]
        if desconhecidos:
            raise ValueError("Objeto Cryptomatte não encontrado: " + ", ".join(desconhecidos))
        ids = list(dict.fromkeys(inverso[nome] for nome in pedidos))
    precisa_ler = bool(ids) or acao in ("pick", "toggle")
    exr = OpenEXR.File(caminho, separate_channels=True) if precisa_ler else None
    if acao in ("pick", "toggle"):
        escolhido, maior = None, 0.0
        for (sy, sx), canal, cobertura in crypto_pares(exr, ranks, display):
            if sx.start <= x < sx.stop and sy.start <= y < sy.stop:
                ponto = y - sy.start, x - sx.start
                if cobertura[ponto] >= maior and cobertura[ponto] > 0:
                    escolhido, maior = int(canal[ponto]), cobertura[ponto]
        if acao == "pick":
            ids = [] if escolhido is None else [escolhido]
        elif escolhido in ids:
            ids.remove(escolhido)
        elif escolhido is not None:
            ids.append(escolhido)
    mascara = None
    if ids:
        cobertura = crypto_cobertura(exr, ranks, display, ids)
        dentro = cobertura >= 0.5
        lados = np.pad(dentro, 1)
        borda = dentro & ~(lados[:-2, 1:-1] & lados[2:, 1:-1] & lados[1:-1, :-2] & lados[1:-1, 2:])
        mascara = (cobertura * 90).astype(np.uint8)
        mascara[borda] = 255
    ids_txt = ",".join(f"{i:08x}" for i in ids)
    selecionados = [manifesto.get(i, f"{i:08x}") for i in ids]
    nomes = " + ".join(selecionados)
    if mcp is not None:
        exportar = mcp.get("exportar")
        if exportar:
            if not ids:
                raise ValueError("Nenhum objeto selecionado para exportar.")
            primeiro = janela(ranks[0][1].header, "dataWindow")
            if any(janela(p.header, "dataWindow") != primeiro for _, p, _ in ranks):
                raise ValueError("Os ranks Cryptomatte têm data windows diferentes.")
            exportada = crypto_cobertura(exr, ranks, primeiro, ids)
            import ctypes

            relogio = ctypes.windll.kernel32.GetTickCount64
            relogio.restype = ctypes.c_uint64
            if relogio() >= x:
                raise ValueError("A janela do Pulse excedeu 60 s.")
            png16(exportar, np.rint(exportada * 65535))
        nomes = sorted(manifesto.values())
        lista_limitada = []
        bytes_lista = 0
        for nome in nomes:
            if bytes_lista + len(json.dumps(nome)) > 100_000:
                break
            bytes_lista += len(json.dumps(nome)) + 1
            lista_limitada.append(nome)
        resumo = {"nomes": lista_limitada, "nomes_total": len(nomes), "selecionados": selecionados,
                  "texto": " + ".join(selecionados), "exportado": exportar}
        return ids_txt, json.dumps(resumo, ensure_ascii=True, separators=(",", ":")), mascara
    return ids_txt, nomes, mascara


def linha(*campos):
    controles = str.maketrans({x: " " for x in "\t\r\n\0"})
    return ("\t".join(str(c).translate(controles) for c in campos) + "\n").encode("utf-8", "replace")


def escrever_frames(saida, caminhos, selecao, esperado, ganho, aplicar, mix, antecipar, visor=None, inicio_loop=None):
    def decodificar(caminho):
        return quadro(caminho, selecao, esperado, ganho, aplicar, mix, visor)

    def escrever(pixels):
        try:
            saida.write(memoryview(pixels).cast("B"))
            saida.flush()
        except OSError:
            if inicio_loop is None:
                raise
            # Windows can report a closed consumer as EINVAL.
            try:
                saida.close()
            except OSError:
                pass
            return False
        return True

    if inicio_loop is None:
        restantes = iter(caminhos)
    else:
        from itertools import chain, islice, repeat

        # Repeat references to the same manifest without accumulating decoded frames.
        restantes = chain(islice(caminhos, inicio_loop, None), chain.from_iterable(repeat(caminhos)))

    if not antecipar or len(caminhos) < 2 or esperado[0] * esperado[1] * 4 > 40 << 20:
        for caminho in restantes:
            if not escrever(decodificar(caminho)):
                return
        return

    # Bound the lead independently of the length of the sequence.
    from concurrent.futures import ThreadPoolExecutor

    # Only the accelerated or plain sRGB paths can overlap two frames.
    from collections import deque
    workers = 2 if (not aplicar or visor is not None) and not mix and esperado[0]*esperado[1] >= 1920*1080 else 1
    if workers == 2 and esperado[0]*esperado[1] >= 3840*2160 and (os.cpu_count() or 1) >= 12:
        workers = 3
    with ThreadPoolExecutor(max_workers=workers) as leitor:
        fila = deque(leitor.submit(decodificar, next(restantes)) for _ in range(min(workers, len(caminhos))))
        while fila:
            pixels = fila.popleft().result()
            caminho = next(restantes, None)
            if caminho is not None:
                fila.append(leitor.submit(decodificar, caminho))
            if not escrever(pixels):
                return
            del pixels


_pack = None


def main(args):
    global OpenEXR, np, _pack
    saida = sys.stdout.buffer
    if args and args[0] == "ocio":
        return ocio_worker(args[1:])
    try:
        modo, sem_ocio, config, entrada, display, view, look = args[:7]
        modos_loop = {
            "frames_loop": "frames_stdin",
            "frames_gpu_loop": "frames_gpu",
            "frames_warp_loop": "frames_warp",
            "frames_mix_loop": "frames_mix_stdin",
        }
        repetir = modo in modos_loop
        modo = modos_loop.get(modo, modo)
        inicio_loop = None
        antecipar = modo in ("frames_stdin", "frames_mix_stdin", "frames_gpu", "frames_warp")
        # Read the complete pathname manifest before initializing the codec or sending pixels.
        if antecipar:
            caminhos = sys.stdin.buffer.read().decode("utf-8").split("\n")
            if caminhos.pop() or not caminhos:
                raise ValueError("Lista de quadros EXR incompleta.")
            if repetir:
                inicio_loop = int(caminhos[0])
                caminhos = caminhos[1:]
                if not 0 <= inicio_loop < len(caminhos) or not all(caminhos):
                    raise ValueError("Lista ou índice inicial do loop EXR inválido.")
        import OpenEXR
        import numpy as np

        opcoes = (sem_ocio, config, entrada, display, view, look)
        if modo == "meta":
            caminho, = args[7:]
            info = OpenEXR.File(caminho, header_only=True)
            lista = camadas(info)
            w, h = tamanho(janela(lista[0][1].header, "displayWindow"))
            with cor(*opcoes) as aplicar:
                saida.write(linha("OK", w, h, "OCIO" if aplicar else "sRGB"))
            for nome, _, _ in lista:
                if any(c in nome for c in "\t\r\n\0"):
                    raise ValueError("Nome de camada EXR inválido.")
                saida.write(linha("L", nome))
            for nome in sorted(conjuntos(info, lista)):
                if not any(c in nome for c in "\t\r\n\0"):
                    saida.write(linha("C", nome))
        elif modo in ("frames", "frames_mix", "frames_stdin", "frames_mix_stdin", "frames_gpu", "frames_warp", "still_gpu", "still_warp"):
            selecao, stops, w, h, *arquivos = args[7:]
            if antecipar and int(w)*int(h) >= 1920*1080 and hasattr(OpenEXR, "set_global_thread_count"):
                OpenEXR.set_global_thread_count(min(6, max(1, (os.cpu_count() or 2)//2)))
            try:
                from exr_pack import empacotar as _pack
            except ImportError:
                pass
            mix = termos(arquivos.pop(0)) if modo in ("frames_mix", "frames_mix_stdin") else None
            with cor(*opcoes) as aplicar:
                visor = None
                if (aplicar is not None and modo in ("frames_gpu", "frames_warp", "still_gpu", "still_warp")
                        and os.environ.get("PULSE_OCIO_EXATO") != "1"):
                    try:
                        from visor_lut import VisorLut
                        from threading import Lock
                        enviar = aplicar
                        trava = Lock()

                        def aplicar(pixels):
                            with trava:
                                enviar(pixels)

                        visor = VisorLut(aplicar, modo.endswith("_warp"))
                    except (ImportError, OSError, AttributeError):
                        pass
                try:
                    escrever_frames(saida, caminhos if antecipar else arquivos, selecao, (int(w), int(h)),
                                    2 ** float(stops), aplicar, mix, antecipar, visor, inicio_loop)
                finally:
                    if visor is not None:
                        visor.fechar()
        elif modo == "linear":
            selecao, pedido, w, h, caminho = args[7:]
            pixels = rgba_linear(caminho, selecao, (int(w), int(h)), termos(pedido))
            saida.write(memoryview(pixels).cast("B"))
        elif modo == "crypto":
            selecao, conjunto, ids, acao, x, y, w, h, caminho = args[7:]
            if acao not in ("pick", "toggle", "refresh") and not acao.startswith("mcp:"):
                raise ValueError("Ação Cryptomatte inválida.")
            ids = [int(i, 16) for i in ids.split(",")] if ids else []
            ids, nomes, mascara = cryptomatte(caminho, selecao, conjunto, ids, acao, int(x), int(y), (int(w), int(h)))
            titulo = nomes if acao.startswith("mcp:") else nomes.encode("utf-8")[:2048].decode("utf-8", "ignore")
            saida.write(linha("OK", ids, titulo))
            if mascara is not None:
                saida.write(memoryview(mascara).cast("B"))
        else:
            raise ValueError("Modo da ponte EXR inválido.")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, ImportError) as erro:
        # A failed frame must not write text into the binary pixel stream.
        if args and args[0] in ("meta", "crypto"):
            saida.write(linha("ERRO", str(erro)[:360]))
        return 2
    return 0


def analisar_em_ordem(paths, read):
    """Limit speculative work to one adjacent frame. Preserve error order."""
    if len(paths) < 2 or (os.cpu_count() or 1) < 12:
        yield from map(read, paths)
        return
    from concurrent.futures import ThreadPoolExecutor
    import OpenEXR
    # Bound the number of live source arrays for large/multilayer EXRs.
    def small(path):
        try:
            parts = OpenEXR.File(str(path), header_only=True).parts
            if len(parts) != 1:
                return False
            width, height = tamanho(janela(parts[0].header, "dataWindow"))
            return width * height <= 4096 * 2160 and len(parts[0].header["channels"]) <= 4
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = None
        for path in paths:
            if not small(path):
                if pending is not None:
                    yield pending.result()
                    pending = None
                yield read(path)
            else:
                following = pool.submit(read, path)
                if pending is not None:
                    yield pending.result()
                pending = following
        if pending is not None:
            yield pending.result()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))



