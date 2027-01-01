"""Rode o QC combinado em série e abra os alertas de um par no Pulse."""

import argparse
import csv
from hashlib import file_digest
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote


SCRIPT = Path(__file__).resolve()
QC = SCRIPT.with_name("qc_combinado.py")
PULSE = SCRIPT.with_name("Pulse.exe")
CABECALHO = {"shot", "aprovada", "nova"}
ATALHO_FILA = "Revisar no Pulse.lnk"

# FFmpeg and FFprobe inherit the QC process's hidden console on Windows.
def opcoes_qc() -> dict:
    if sys.platform != "win32":
        return {}
    inicio = subprocess.STARTUPINFO()
    inicio.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    inicio.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": inicio, "creationflags": subprocess.CREATE_NEW_CONSOLE}


def ler_pares(arquivo: Path) -> list:
    with arquivo.open(encoding="utf-8-sig", newline="") as stream:
        leitor = csv.reader(stream, strict=True)
        colunas = next(leitor, [])
        if len(colunas) != len(CABECALHO) or set(colunas) != CABECALHO:
            raise ValueError("O cabeçalho do CSV deve conter shot,aprovada,nova.")
        linhas = []
        while True:
            try:
                linha = next(leitor, None)
            except csv.Error as erro:
                linhas.append((leitor.line_num, {}, str(erro)))
                continue
            if linha is None:
                break
            if linha:
                campos = dict(zip(colunas, linha))
                erro = "" if len(linha) == len(colunas) else "Esperadas três colunas no par."
                linhas.append((leitor.line_num, campos, erro))
        if not linhas:
            raise ValueError("O CSV não contém pares.")
        return linhas


def ler_json(arquivo: Path) -> dict:
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    if not isinstance(dados, dict):
        raise ValueError(f"JSON inválido em {arquivo}.")
    return dados


def dados_qc(arquivo: Path, item: dict) -> tuple[dict, int, list[int]]:
    dados = ler_json(arquivo)
    try:
        if dados["versao"] != 1:
            raise ValueError("versão desconhecida")
        somas = {}
        for nome, papel in (("aprovada", "plate"), ("nova", "comp")):
            entrada = dados["entradas"][papel]
            if Path(entrada["caminho"]) != Path(item[nome]):
                raise ValueError(f"caminho divergente para {nome}")
            soma = entrada["sha256"]
            if not re.fullmatch(r"[a-f0-9]{64}", soma):
                raise ValueError(f"SHA-256 inválido para {nome}")
            somas[nome] = soma
        quadros = dados["video"]["quadros"]
        if type(quadros) is not int or quadros < 1:
            raise ValueError("contagem de quadros inválida")
        eventos = dados["eventos"]
        if not isinstance(eventos, list):
            raise ValueError("lista de eventos inválida")
        alertas = set()
        for evento in eventos:
            q = evento["pico"]["quadro"]
            if type(q) is not int or not 0 <= q < quadros:
                raise ValueError("quadro de pico inválido")
            alertas.add(q + 1)
    except (KeyError, TypeError, ValueError) as erro:
        raise ValueError(f"Relatório do QC inválido ({erro}).") from erro
    return somas, quadros, sorted(alertas)


def fim_log(log: Path) -> str:
    with log.open("rb") as stream:
        stream.seek(max(0, log.stat().st_size - 4096))
        linhas = stream.read().decode("utf-8", errors="replace").strip().splitlines()
    return linhas[-1][:1000] if linhas else "Consulte o log do processo."


def comparar(csv_pasta: Path, pasta: Path, item: dict, campos: dict, erro_linha: str) -> None:
    num = f"{item['item']:03d}"
    try:
        if erro_linha:
            raise ValueError(erro_linha)
        if any(not valor.strip() for valor in campos.values()):
            raise ValueError("Preencha shot, aprovada e nova.")
        for nome in ("aprovada", "nova"):
            valor = Path(campos[nome].strip())
            if valor.anchor and not valor.is_absolute():
                raise ValueError(f"Caminho ambíguo para {nome}. Use um caminho absoluto ou relativo ao CSV.")
            caminho = (csv_pasta / valor).resolve()
            item[nome] = str(caminho)
            if not caminho.is_file():
                raise ValueError(f"Arquivo de {nome} indisponível: {caminho}")
        log = pasta / f"{num}.log"
        item["log"] = log.name
        with log.open("xb") as stream:
            resultado = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(QC),
                 "--plate", item["aprovada"], "--comp", item["nova"],
                 "--out", str(pasta / num)],
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                **opcoes_qc(),
            )
        bruto = pasta / num / "combinado.json"
        if bruto.is_file():
            item["qc"] = bruto.relative_to(pasta).as_posix()
        if resultado.returncode:
            raise ValueError(f"QC saiu com código {resultado.returncode}. {fim_log(log)}")
        somas, quadros, alertas = dados_qc(bruto, item)
        item.update(status="ok", sha256=somas, quadros=quadros, alertas=alertas)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as erro:
        item.update(status="erro", erro=str(erro))


SCRIPT_ATALHOS = """
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$dados = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd())
$shell = New-Object -ComObject WScript.Shell
foreach ($entrada in $dados.links) {
    if (Test-Path -LiteralPath $entrada.caminho) {
        throw "O atalho já existe: $($entrada.caminho)"
    }
    $pasta = [System.IO.Path]::GetDirectoryName($entrada.caminho)
    [System.IO.Directory]::CreateDirectory($pasta) | Out-Null
    $atalho = $shell.CreateShortcut($entrada.caminho)
    $atalho.TargetPath = $entrada.alvo
    $atalho.Arguments = $entrada.argumentos
    $atalho.WorkingDirectory = $dados.pasta
    $atalho.Save()
}
"""


def criar_atalhos(pasta: Path, itens: list[dict]) -> str | None:
    if sys.platform != "win32":
        return None
    links = []
    for item in itens:
        if item["status"] == "ok":
            for quadro in item["alertas"] or [1]:
                relativo = f"Abrir/{item['item']:03d} - Q{quadro:04d}.lnk"
                argumentos = ["-B", "-X", "utf8", str(SCRIPT), "abrir",
                              str(pasta), str(item["item"]), str(quadro)]
                links.append((item, quadro, relativo, subprocess.list2cmdline(argumentos)))
    atalho_fila = {
        "caminho": str(pasta / ATALHO_FILA),
        "alvo": str(PULSE),
        "argumentos": subprocess.list2cmdline(["--relatorio", str(pasta / "indice.json")]),
    }
    individuais = [{"caminho": str(pasta / relativo), "alvo": sys.executable,
                    "argumentos": argumentos} for _, _, relativo, argumentos in links]
    dados = {"pasta": str(pasta), "links": [atalho_fila, *individuais]}
    aviso = None
    try:
        resultado = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT_ATALHOS],
            input=json.dumps(dados).encode("utf-8"), capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if resultado.returncode:
            detalhe = resultado.stderr.decode("utf-8", errors="replace").strip()
            aviso = detalhe or f"PowerShell saiu com código {resultado.returncode}."
        elif any(not Path(entrada["caminho"]).is_file() for entrada in dados["links"]):
            aviso = "O Windows não gravou todos os atalhos."
    except (OSError, subprocess.SubprocessError) as erro:
        aviso = str(erro)
    for item, quadro, relativo, _ in links:
        if (pasta / relativo).is_file():
            item.setdefault("atalhos", []).append({"quadro": quadro, "caminho": relativo})
    return aviso


def texto_md(valor: str) -> str:
    linha = " ".join(valor.split())
    return re.sub(r"([\\`*_{}\[\]<>()#~])", r"\\\1", linha)


def resumo(indice: dict) -> str:
    itens = indice["itens"]
    totais = len(itens)
    erros = sum(item["status"] == "erro" for item in itens)
    total_alertas = sum(len(item.get("alertas", [])) for item in itens)
    linhas = [
        "# Triagem de revisão",
        "",
        f"{totais} pares · {erros} erros · {total_alertas} quadros com alertas",
        "",
        "Os alertas orientam a revisão visual. A aprovação é manual, inclusive em pares sem alertas.",
        "A numeração de itens e quadros começa em 1.",
        "",
        "Para abrir pelo terminal, execute `python lote.py abrir PASTA ITEM [QUADRO]`.",
        "",
    ]
    if atalho_fila := indice.get("atalho_fila"):
        linhas += [f"Abra a fila pelo atalho [Revisar no Pulse]({quote(atalho_fila)}).", ""]
    else:
        linhas += ["Arraste [indice.json](indice.json) para a janela do Pulse para abrir a fila.", ""]
    if aviso := indice.get("aviso_atalhos"):
        linhas += [f"Atalhos incompletos ou indisponíveis. {texto_md(aviso)}", ""]
    for item in itens:
        linhas += [f"## {item['item']:03d} · {texto_md(item['shot'])}", ""]
        if item["status"] == "erro":
            linhas.append(f"Erro na triagem. {texto_md(item['erro'])}")
        else:
            quadros = item["quadros"]
            alertas = item["alertas"]
            lista = ", ".join(map(str, alertas))
            linhas.append(f"{quadros} quadros · Alertas nos quadros {lista}." if alertas
                          else f"{quadros} quadros · Sem alertas.")
            if atalhos := item.get("atalhos"):
                links = " · ".join(f"[Q{a['quadro']:04d}]({quote(a['caminho'])})" for a in atalhos)
                linhas.append(f"Abrir no Pulse · {links}")
        for nome, titulo in (("qc", "QC original"), ("log", "Log")):
            if nome in item:
                linhas.append(f"[{titulo}]({quote(item[nome])})")
        linhas.append("")
    return "\n".join(linhas)


def executar(arquivo_csv: Path, pasta: Path) -> int:
    arquivo_csv, pasta = arquivo_csv.resolve(), pasta.resolve()
    pares = ler_pares(arquivo_csv)
    pasta.mkdir(parents=True)
    indice = {"versao": 1, "csv": str(arquivo_csv), "itens": []}
    for n, (linha, campos, erro) in enumerate(pares, 1):
        item = {"item": n, "linha_csv": linha,
                "shot": campos.get("shot", "").strip() or f"Linha {linha} do CSV"}
        comparar(arquivo_csv.parent, pasta, item, campos, erro)
        indice["itens"].append(item)
    if aviso := criar_atalhos(pasta, indice["itens"]):
        indice["aviso_atalhos"] = aviso
        print(f"Atalhos indisponíveis ou incompletos. {aviso}", file=sys.stderr)
    if (pasta / ATALHO_FILA).is_file():
        indice["atalho_fila"] = ATALHO_FILA
    with (pasta / "indice.json").open("x", encoding="utf-8") as stream:
        json.dump(indice, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    with (pasta / "relatorio.md").open("x", encoding="utf-8") as stream:
        stream.write(resumo(indice))
    return int(any(item["status"] == "erro" for item in indice["itens"]))


def comando(pasta: Path, item: int, quadro: int | None = None) -> list[str]:
    """Valide as fontes da triagem e monte o argv do Pulse com quadro base 1."""
    pasta = pasta.resolve()
    indice = ler_json(pasta / "indice.json")
    itens = indice.get("itens")
    if indice.get("versao") != 1 or not isinstance(itens, list):
        raise ValueError("Índice do lote inválido ou de versão desconhecida.")
    if type(item) is not int or not 1 <= item <= len(itens):
        raise ValueError(f"Item fora do intervalo de 1 a {len(itens)}.")
    entrada = itens[item - 1]
    if not isinstance(entrada, dict) or entrada.get("item") != item:
        raise ValueError("A numeração do índice do lote é inconsistente.")
    if entrada.get("status") != "ok":
        raise ValueError(f"Item {item} com erro no QC. Consulte o relatório.")
    somas, quadros, alertas = dados_qc(pasta / f"{item:03d}" / "combinado.json", entrada)
    if (somas, quadros, alertas) != (entrada.get("sha256"), entrada.get("quadros"), entrada.get("alertas")):
        raise ValueError("O índice diverge do relatório original.")
    if quadro is None:
        quadro = alertas[0] if alertas else 1
    if type(quadro) is not int or not 1 <= quadro <= quadros:
        raise ValueError(f"Quadro fora do intervalo de 1 a {quadros}.")
    for nome, soma in somas.items():
        caminho = Path(entrada[nome])
        if not caminho.is_absolute():
            raise ValueError(f"Caminho inválido para {nome}.")
        with caminho.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != soma:
                raise ValueError(f"SHA-256 divergente para {nome}: {caminho}")
    argv = [str(PULSE), "--mudo", "--comparar", entrada["aprovada"]]
    if alertas:
        argv.extend(("--alertas", ",".join(map(str, alertas))))
    return argv + ["--quadro", str(quadro), entrada["nova"]]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["abrir"]:
        parser = argparse.ArgumentParser(prog="lote.py abrir", description="Abra um par no Pulse.")
        parser.add_argument("pasta", type=Path)
        parser.add_argument("item", type=int)
        parser.add_argument("quadro", type=int, nargs="?")
        opcoes = parser.parse_args(args[1:])
        try:
            subprocess.Popen(comando(opcoes.pasta, opcoes.item, opcoes.quadro))
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as erro:
            parser.exit(2, f"Erro ao abrir o Pulse: {erro}\n")
        return 0

    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Para revisar um item, use lote.py abrir PASTA ITEM [QUADRO]."
    )
    parser.add_argument("csv", type=Path)
    parser.add_argument("pasta_nova", type=Path)
    opcoes = parser.parse_args(args)
    try:
        resultado = executar(opcoes.csv, opcoes.pasta_nova)
    except FileExistsError as erro:
        parser.exit(2, f"A saída deve ser nova. Já existe: {erro.filename}\n")
    except (OSError, RuntimeError, ValueError, csv.Error) as erro:
        parser.exit(2, f"Erro no lote: {erro}\n")
    print(opcoes.pasta_nova.resolve() / "relatorio.md")
    return resultado


if __name__ == "__main__":
    raise SystemExit(main())
