"""Instala dependências do Pulse quando o usuário pede."""
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import sys
import tempfile
from threading import Lock, Thread
import time
from urllib.parse import urlsplit
import urllib.request
from zipfile import ZipFile

# Mesmas distribuições do Rolo em Rust, em pasta separada e sem executar os pacotes.
FFMPEG = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
PYTHON = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
OPENCOLORIO = ("https://files.pythonhosted.org/packages/08/95/"
               "fe9d212fc50e3a576883924fec9c6202bb615b0116bfc45cb36316ed8e0e/"
               "opencolorio-2.6.0-cp312-cp312-win_amd64.whl")

PECAS = {"ffmpeg": (FFMPEG,), "ocio": (PYTHON, OPENCOLORIO)}
FERRAMENTAS = {"ffmpeg.exe", "ffprobe.exe", "ffplay.exe"}
LIMITE_PACOTE = 256 * 1024**2
LIMITE_EXTRAIDO = 768 * 1024**2
BLOCO = 256 * 1024
_LOCK = Lock()
_ESTADO = None


def raiz():
    local = os.environ.get("LOCALAPPDATA", "")
    if not local or not Path(local).is_absolute():
        raise OSError("LOCALAPPDATA indisponível para instalar as ferramentas do Pulse.")
    return Path(local) / "Pulse"


def ffmpeg_programa(nome):
    exe = nome if nome.endswith(".exe") else nome + ".exe"
    if exe not in FERRAMENTAS:
        raise ValueError("Executável de vídeo desconhecido.")
    pastas = [Path(__file__).resolve().parent / "ffmpeg"]
    try:
        pastas.append(raiz() / "ffmpeg")
    except OSError:
        pass
    return next((str(pasta / exe) for pasta in pastas if (pasta / exe).is_file()), nome)


def python_ocio():
    try:
        pasta = raiz() / "ocio"
        return pasta / "python.exe" if _completo("ocio", pasta) else None
    except OSError:
        return None


def andamento():
    with _LOCK:
        return None if _ESTADO is None else dict(_ESTADO)


def baixar(o_que):
    if not isinstance(o_que, str) or o_que not in PECAS:
        raise ValueError("Escolha ffmpeg ou ocio.")
    global _ESTADO
    with _LOCK:
        if _ESTADO and _ESTADO["pronto"] is None:
            if _ESTADO["peca"] == o_que:
                return dict(_ESTADO)
            raise ValueError("Já há um download em andamento.")
        _ESTADO = dict(peca=o_que, feitos=0, total=0, pronto=None, erro=None)
        try:
            destino = raiz() / o_que
            if os.path.lexists(destino):
                _ESTADO["pronto"] = _completo(o_que, destino)
                if not _ESTADO["pronto"]:
                    _ESTADO["erro"] = "A pasta de ferramentas já existe e está incompleta."
            else:
                Thread(target=_trabalhar, args=(o_que, destino), daemon=True).start()
        except (OSError, RuntimeError, ValueError) as erro:
            _ESTADO.update(pronto=False, erro=str(erro))
        return dict(_ESTADO)


def _atualizar(**campos):
    with _LOCK:
        _ESTADO.update(campos)


def _trabalhar(peca, destino):
    try:
        _instalar(peca, destino)
    except Exception as erro:
        _atualizar(pronto=False, erro=str(erro) or erro.__class__.__name__)
    else:
        feitos = andamento()["feitos"]
        _atualizar(pronto=True, total=feitos)


def _completo(peca, pasta):
    if peca == "ffmpeg":
        return all((pasta / nome).is_file() for nome in ("ffmpeg.exe", "ffprobe.exe"))
    python = ("python.exe", "python312.dll", "python312.zip", "python312._pth")
    extensoes = list(pasta.glob("PyOpenColorIO*.pyd"))
    extensoes += list((pasta / "PyOpenColorIO").glob("*.pyd"))
    return all((pasta / nome).is_file() for nome in python) and any(p.is_file() for p in extensoes)


def _instalar(peca, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    partes = PECAS[peca]
    with tempfile.TemporaryDirectory(prefix=f".{peca}-", dir=destino.parent) as temporario:
        temporario = Path(temporario)
        conteudo = temporario / "conteudo"
        conteudo.mkdir()
        recebidos = 0
        extraidos = 0
        for i, url in enumerate(partes):
            pacote = temporario / f"pacote-{i}.zip"

            def informar(feitos, total):
                total = recebidos + total if total and i == len(partes) - 1 else 0
                _atualizar(feitos=recebidos + feitos, total=total)

            _download(url, pacote, informar)
            recebidos += pacote.stat().st_size
            extraidos += _extrair(peca, pacote, conteudo, LIMITE_EXTRAIDO - extraidos)
            pacote.unlink()
        if not _completo(peca, conteudo):
            raise ValueError("O pacote não contém os arquivos esperados.")
        if os.path.lexists(destino):
            if _completo(peca, destino):
                return
            raise FileExistsError("A pasta já existe e está incompleta.")
        # Windows rename never replaces an existing path.
        conteudo.rename(destino)


def _origem(url):
    partes = urlsplit(url)
    return partes.scheme, partes.netloc


def _download(url, destino, progresso):
    if url not in (FFMPEG, PYTHON, OPENCOLORIO):
        raise ValueError("Origem do pacote desconhecida.")

    class RedirecionarNaOrigem(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if _origem(newurl) != _origem(url):
                raise ValueError("O pacote redirecionou para outra origem.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(RedirecionarNaOrigem())
    with opener.open(url, timeout=30) as resposta, destino.open("xb") as saida:
        informado = resposta.headers.get("Content-Length")
        total = int(informado) if informado and informado.isdecimal() else 0
        if total > LIMITE_PACOTE:
            raise ValueError("O pacote excede o limite de download.")
        feitos = 0
        progresso(feitos, total)
        while dados := resposta.read(BLOCO):
            feitos += len(dados)
            if feitos > LIMITE_PACOTE:
                raise ValueError("O pacote excede o limite de download.")
            saida.write(dados)
            progresso(feitos, total)
        if total and feitos != total:
            raise ValueError("O download do pacote ficou incompleto.")


def _componentes(item):
    nome = item.orig_filename.removesuffix("/")
    partes = nome.split("/")
    modo = stat.S_IFMT(item.external_attr >> 16)
    if item.external_attr & 0x400 or modo not in (0, stat.S_IFDIR, stat.S_IFREG):
        raise ValueError("O pacote contém um link ou arquivo especial.")
    for parte in partes:
        if (not parte or parte in (".", "..") or parte.endswith((" ", ".")) or
                any(ord(c) < 32 or c in '<>:"\\|?*' for c in parte) or
                PureWindowsPath(parte).is_reserved()):
            raise ValueError("O pacote contém um caminho inválido.")
    return partes


def _extrair(peca, pacote, pasta, limite):
    with ZipFile(pacote) as zipado:
        total = 0
        prefixo = None
        vistos = set()
        for item in zipado.infolist():
            partes = _componentes(item)
            if item.is_dir():
                continue
            if peca == "ffmpeg":
                if len(partes) != 3 or partes[1] != "bin" or partes[2] not in FERRAMENTAS:
                    continue
                if prefixo is not None and partes[0] != prefixo:
                    raise ValueError("O pacote mistura builds do FFmpeg.")
                prefixo = partes[0]
                partes = partes[2:]
            chave = tuple(parte.casefold() for parte in partes)
            if chave in vistos:
                raise ValueError("O pacote repete um arquivo.")
            vistos.add(chave)
            total += item.file_size
            if total > limite:
                raise ValueError("O conteúdo extraído excede o limite.")
            destino = pasta.joinpath(*partes)
            destino.parent.mkdir(parents=True, exist_ok=True)
            with zipado.open(item) as entrada, destino.open("xb") as saida:
                shutil.copyfileobj(entrada, saida, length=BLOCO)
        return total


def main(args):
    player = bool(args and args[0] == "--player")
    if player:
        args = args[1:]
    if len(args) != 1 or args[0] not in PECAS:
        return 2
    estado = baixar(args[0])
    anterior = None
    while True:
        if estado != anterior:
            if player:
                pronto = estado["pronto"]
                if pronto is None:
                    print("progresso", estado["feitos"], estado["total"], sep="\t", flush=True)
                elif pronto:
                    print("pronto", flush=True)
                else:
                    mensagem = " ".join((estado["erro"] or "").split())[:500]
                    print("erro", mensagem, sep="\t", flush=True)
            else:
                print(json.dumps(estado, ensure_ascii=True), flush=True)
            anterior = estado
        if estado["pronto"] is not None:
            return 0 if estado["pronto"] else 1
        time.sleep(0.25)
        estado = andamento()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

