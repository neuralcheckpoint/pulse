"""Entregue ao Pulse os itens e as miniaturas de um lote de QC existente."""

from fractions import Fraction
import json
from pathlib import Path
import re
import stat
import subprocess
import sys

import lote
from dependencias import ffmpeg_programa


LARGURA, ALTURA = 384, 216
MAX_ITENS, MAX_PICOS = 99_999, 128
AMBAR = bytes((0, 191, 255, 255))
FUNDO = bytes((0, 0, 0, 255)) * (LARGURA * ALTURA)
CONTROLES = str.maketrans({c: " " for c in "\t\r\n\0"})


def linha(*campos: object) -> bytes:
    return ("\t".join(str(c).translate(CONTROLES) for c in campos) + "\n").encode(
        "utf-8", errors="replace"
    )


class ErroFila(ValueError):
    def __init__(self, pt: str, en: str):
        super().__init__(pt)
        self.en = en


def mensagem(erro: Exception, en: bool = False) -> str:
    if not en:
        return str(erro)[:360] or "Falha ao ler o lote de QC."
    if isinstance(erro, ErroFila):
        return erro.en[:360]
    return (str(erro) if isinstance(erro, OSError) else "Could not read the QC batch.")[:360]


def ler_json_lote(arquivo: Path) -> dict:
    try:
        return lote.ler_json(arquivo)
    except ValueError as erro:
        raise ErroFila(str(erro), f"Invalid JSON in {arquivo}.") from erro


def conferir_lote(indice: Path, numero: int) -> None:
    try:
        lote.comando(indice.parent, numero)
    except ValueError as erro:
        texto = str(erro)
        resumo = "The original QC report or one of the source files failed validation."
        if texto == "O índice diverge do relatório original.":
            resumo = "The index differs from the original QC report."
        elif texto.startswith("SHA-256 divergente para "):
            fonte = texto.removeprefix("SHA-256 divergente para ").partition(": ")[2]
            resumo = f"The source file no longer matches the QC report: {fonte}"
        raise ErroFila(texto, resumo) from erro


def ler_indice(caminho: Path) -> list[dict]:
    dados = ler_json_lote(caminho)
    itens = dados.get("itens")
    if type(dados.get("versao")) is not int or dados["versao"] != 1:
        raise ErroFila("Versão do índice inválida.", "Invalid index version.")
    if not isinstance(itens, list) or not itens:
        raise ErroFila("Índice sem lista de itens.", "The index has no item list.")
    if len(itens) > MAX_ITENS:
        raise ErroFila(f"O índice excede o limite de {MAX_ITENS} shots.", f"The index exceeds the limit of {MAX_ITENS} shots.")
    for posicao, item in enumerate(itens, 1):
        if (not isinstance(item, dict) or type(item.get("item")) is not int or
                item["item"] != posicao or not isinstance(item.get("shot"), str) or
                not item["shot"].strip()):
            raise ErroFila(f"Identificação inválida no item {posicao} do índice.", f"Invalid ID for index item {posicao}.")
    return itens


def alertas_do_item(item: dict) -> tuple[int, list[int]]:
    status = item.get("status")
    if status == "erro":
        detalhe = item.get("erro")
        if isinstance(detalhe, str) and detalhe:
            # The stored report detail is source data in its original language.
            raise ErroFila(detalhe, detalhe)
        raise ErroFila("Erro na triagem do item.", "QC analysis failed for this item.")
    if status != "ok":
        raise ErroFila("Status do item inválido.", "Invalid item status.")
    total = item.get("quadros")
    alertas = item.get("alertas")
    if type(total) is not int or total < 1 or not isinstance(alertas, list):
        raise ErroFila("Contagem de quadros ou lista de alertas inválida.", "Invalid frame count or alert list.")
    if len(alertas) > MAX_PICOS:
        raise ErroFila(f"O item excede o limite de {MAX_PICOS} quadros de pico.", f"The item exceeds the limit of {MAX_PICOS} peak frames.")
    if any(type(q) is not int or not 1 <= q <= total for q in alertas) or alertas != sorted(set(alertas)):
        raise ErroFila("Os ordinais de pico devem ser válidos, únicos e crescentes.", "Peak frame numbers must be valid, unique, and increasing.")
    return total, alertas


def listar(itens: list[dict], en: bool = False) -> bytes:
    linhas = []
    for item in itens:
        try:
            total, alertas = alertas_do_item(item)
            linhas.append(linha(item["shot"], "", total, ",".join(map(str, alertas))))
        except ValueError as erro:
            linhas.append(linha(item["shot"], mensagem(erro, en), 0, ""))
    return b"".join(linhas)


def arquivo_local(valor: object) -> Path:
    if not isinstance(valor, str) or valor != valor.translate(CONTROLES):
        raise ErroFila("Caminho inválido no lote.", "Invalid path in the batch.")
    caminho = Path(valor)
    if not caminho.is_absolute():
        raise ErroFila("O lote exige caminhos absolutos.", "The batch requires absolute paths.")
    if sys.platform == "win32":
        unidade = caminho.drive.removeprefix("\\\\?\\")
        if len(unidade) != 2 or unidade[1] != ":":
            raise ErroFila("O lote exige arquivos locais.", "The batch requires local files.")
    return caminho


def estado(caminho: Path) -> tuple[int, int, int, int, int]:
    info = caminho.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ErroFila(f"Arquivo comum esperado em {caminho.name}.", f"Expected a regular file at {caminho.name}.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def carregar_rois(relatorio: Path) -> tuple[tuple[int, int], dict[int, list[tuple[int, int, int, int]]]]:
    dados = ler_json_lote(relatorio)
    dimensoes = dados["video"]["resolucao_wh"]
    if (not isinstance(dimensoes, list) or len(dimensoes) != 2 or
            any(type(n) is not int or n < 1 for n in dimensoes)):
        raise ErroFila("Resolução inválida no relatório.", "Invalid resolution in the report.")
    largura, altura = dimensoes
    caixas = {}
    for evento in dados["eventos"]:
        pico = evento["pico"]
        caixa = pico["xywh"]
        if not isinstance(caixa, list) or len(caixa) != 4 or any(type(v) is not int for v in caixa):
            raise ErroFila("Caixa de pico inválida no relatório.", "Invalid peak region in the report.")
        x, y, w, h = caixa
        if min(x, y) < 0 or min(w, h) < 1 or x + w > largura or y + h > altura:
            raise ErroFila("Caixa de pico fora do quadro no relatório.", "A peak region in the report falls outside the frame.")
        caixas.setdefault(pico["quadro"] + 1, []).append((x, y, w, h))
    return (largura, altura), caixas


def executar_video(args: list[str]) -> bytes:
    resultado = subprocess.run(
        [ffmpeg_programa(args[0]), *args[1:]], stdin=subprocess.DEVNULL, capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    if resultado.returncode:
        erro = resultado.stderr.decode("utf-8", errors="replace").strip()
        raise ErroFila(f"{args[0]} saiu com código {resultado.returncode}. {erro}", f"{args[0]} exited with code {resultado.returncode}. {erro}")
    return resultado.stdout


def tamanho_ajustado(nova: Path, fonte: tuple[int, int]) -> tuple[int, int]:
    stream = json.loads(executar_video([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,sample_aspect_ratio", "-of", "json", str(nova),
    ]))["streams"]
    if not stream or (stream[0]["width"], stream[0]["height"]) != fonte:
        raise ErroFila("Resolução da versão nova diverge do relatório.", "The new version's resolution differs from the report.")
    proporcao = stream[0].get("sample_aspect_ratio", "N/A")
    sar = Fraction(1) if proporcao in {"N/A", "0:1"} else Fraction(proporcao.replace(":", "/"))
    dar = Fraction(*fonte) * sar
    if dar <= 0:
        raise ErroFila("Proporção de exibição inválida na versão nova.", "Invalid display aspect ratio in the new version.")
    if dar >= Fraction(LARGURA, ALTURA):
        return LARGURA, max(1, round(LARGURA / dar))
    return max(1, round(ALTURA * dar)), ALTURA


def desenhar_caixa(quadro: memoryview, caixa: tuple[int, int, int, int],
                   fonte: tuple[int, int], tamanho: tuple[int, int], margem: tuple[int, int]) -> None:
    x, y, w, h = caixa
    fw, fh = fonte
    tw, th = tamanho
    mx, my = margem
    esquerda, topo = mx + x * tw // fw, my + y * th // fh
    direita = mx + ((x + w) * tw - 1) // fw
    base = my + ((y + h) * th - 1) // fh
    traco = AMBAR * (direita - esquerda + 1)
    for y in (topo, base):
        inicio = (y * LARGURA + esquerda) * 4
        quadro[inicio:inicio + len(traco)] = traco
    for y in range(topo + 1, base):
        for x in (esquerda, direita):
            inicio = (y * LARGURA + x) * 4
            quadro[inicio:inicio + 4] = AMBAR


def miniaturas(nova: Path, fonte: tuple[int, int], ordinais: list[int],
               caixas: dict[int, list[tuple[int, int, int, int]]]) -> bytearray:
    largura, altura = tamanho_ajustado(nova, fonte)
    selecao = "+".join(f"eq(n,{q - 1})" for q in ordinais)
    # Select decoded frame numbers before scaling, with no time seek or frame duplication.
    brutos = executar_video([
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "1", "-noautorotate",
        "-protocol_whitelist", "file", "-i", str(nova), "-map", "0:v:0", "-an", "-sn", "-dn",
        "-filter_threads", "1", "-vf", f"select='{selecao}',scale={largura}:{altura}:flags=area",
        "-fps_mode", "passthrough", "-frames:v", str(len(ordinais)), "-threads", "1",
        "-pix_fmt", "bgra", "-f", "rawvideo", "pipe:1",
    ])
    passo = largura * altura * 4
    if len(brutos) != passo * len(ordinais):
        raise ErroFila("A versão nova não contém todos os quadros solicitados.", "The new version is missing requested frames.")
    saida = bytearray(len(FUNDO) * len(ordinais))
    destino, origem = memoryview(saida), memoryview(brutos)
    mx, my = (LARGURA - largura) // 2, (ALTURA - altura) // 2
    linha_pixels = largura * 4
    for indice, ordinal in enumerate(ordinais):
        inicio = indice * len(FUNDO)
        quadro = destino[inicio:inicio + len(FUNDO)]
        quadro[:] = FUNDO
        for y in range(altura):
            src = indice * passo + y * linha_pixels
            dst = ((my + y) * LARGURA + mx) * 4
            quadro[dst:dst + linha_pixels] = origem[src:src + linha_pixels]
        for caixa in caixas.get(ordinal, ()):
            desenhar_caixa(quadro, caixa, fonte, (largura, altura), (mx, my))
    return saida


def preparar(indice: Path, numero: int, mini: bool) -> tuple[bytes, bytes | bytearray]:
    if Path(indice.name) != Path("indice.json"):
        raise ErroFila("Selecione o arquivo indice.json do lote.", "Select the batch's indice.json file.")
    inicial = {indice: estado(indice)}
    itens = ler_indice(indice)
    if not 1 <= numero <= len(itens):
        raise ErroFila(f"Item fora do intervalo de 1 a {len(itens)}.", f"Item is outside the range of 1 to {len(itens)}.")
    item = itens[numero - 1]
    total, alertas = alertas_do_item(item)
    nova, aprovada = (arquivo_local(item.get(nome)) for nome in ("nova", "aprovada"))
    relatorio = indice.parent / f"{numero:03d}" / "combinado.json"
    inicial.update({p: estado(p) for p in (nova, aprovada, relatorio)})
    # Use the existing check for agreement with the original report and source hashes.
    conferir_lote(indice, numero)
    pixels = b""
    if mini:
        fonte, caixas = carregar_rois(relatorio)
        pixels = miniaturas(nova, fonte, alertas or [1], caixas)
    if any(estado(p) != antes for p, antes in inicial.items()):
        raise ErroFila("O índice, o relatório ou as fontes mudaram durante a leitura.", "The index, report, or sources changed while they were being read.")
    cabecalho = linha(item["nova"], item["aprovada"], total, ",".join(map(str, alertas)))
    return cabecalho, pixels


def main(args: list[str]) -> int:
    en = args[-1:] == ["--lang=en"]
    if en:
        args = args[:-1]
    try:
        if len(args) == 2 and args[0] == "lista":
            indice = arquivo_local(str(Path(args[1]).absolute()))
            estado(indice)
            dados, pixels = listar(ler_indice(indice), en), b""
        elif len(args) == 3 and args[0] in {"mini", "validar"} and re.fullmatch(r"[0-9]+", args[2]):
            indice = arquivo_local(str(Path(args[1]).absolute()))
            dados, pixels = preparar(indice, int(args[2]), args[0] == "mini")
        else:
            raise ErroFila("Use lista INDICE ou mini/validar INDICE ITEM.", "Use lista INDEX or mini/validar INDEX ITEM.")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError, ArithmeticError) as erro:
        sys.stdout.buffer.write(linha("ERRO", mensagem(erro, en)))
        return 2
    sys.stdout.buffer.write(dados)
    if pixels:
        sys.stdout.buffer.write(pixels)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
