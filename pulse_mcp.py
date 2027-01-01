"""Processo auxiliar local do Pulse para MCP stdio e HTTP sem sessão."""
import base64
import ctypes
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading

PROTOCOL = "2025-06-18"
LOOPBACK = "127.0.0.1"
MAX_MESSAGE = 65536
MAX_RESULT = 72 * 1024 * 1024
CHANNELS = ["RGB", "R", "G", "B", "A", "L"]
MODES = ["nenhum", "cortina", "so B", "diferenca", "lado a lado"]
DIAGS = ["normal", "sombras", "realces", "saturacao", "costura", "temporal", "valores", "stops", "key", "key cor"]
BASE = {"type": ["string", "null"]}
FILES = {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 128}
MEDIA_MODES = [mode for mode in MODES if mode != "nenhum"]
MEDIA = {".exr", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp",
         ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mxf", ".mpg", ".mpeg"}
TEXT, INT, NUM, BOOL = ({"type": t} for t in ("string", "integer", "number", "boolean"))


def tool(name, description, properties, required=()):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties, "required": list(required),
        "additionalProperties": False}}


TOOLS = [
    tool("estado", "Fonte, quadro, resolução e vista atuais do Pulse.", {}),
    tool("abrir", "Abre mídia local ou um quadro de uma sequência EXR.",
         {"caminho": TEXT, "base_esperada": BASE}, ["caminho"]),
    tool("ir_para_quadro", "Vai ao quadro pelo número do arquivo ou ordinal do vídeo e pausa.",
         {"quadro": INT}, ["quadro"]),
    tool("tocar", "Toca ou pausa.", {"tocando": BOOL}, ["tocando"]),
    tool("vista", "Muda parâmetros da vista do Pulse.",
         {"canal": dict(TEXT, enum=CHANNELS), "exposicao": dict(NUM, minimum=-16, maximum=16),
          "camada": TEXT, "zoom": dict(NUM, minimum=0.01, maximum=64),
          "diagnostico": dict(TEXT, enum=DIAGS), "sem_ocio": BOOL, "entrada": TEXT,
          "display": TEXT, "view": TEXT, "look": TEXT, "leve": BOOL, "monitor": BOOL,
          "em_quadros": BOOL, "scopes": BOOL, "original": BOOL}),
    tool("capturar", "Devolve PNG da vista do Pulse. Opcionalmente cria um novo PNG local.",
         {"caminho": TEXT}),
    tool("ler_pixel", "RGBA de vídeo ou canais lineares e AOVs do EXR, com y de baixo para cima.",
         {"x": INT, "y": INT}, ["x", "y"]),
    tool("comparar", "Abre ou ajusta B em cortina, lado a lado, diferença ou só B.",
         {"caminho": TEXT, "modo": dict(TEXT, enum=MODES), "base_esperada": BASE,
          "cortina": NUM, "limpar": BOOL, "ligada": BOOL, "fechar": BOOL}),
    tool("sequencia", "Abre, consulta ou escolhe um shot num corte por nome e versão.",
         {"caminhos": FILES, "shot": INT}),
    tool("takes", "Consulta ou ajusta a grade de vídeos. Favorito alterna _FAVORITOS.txt.",
         {"caminhos": dict(FILES, minItems=2, maxItems=8), "base_esperada": BASE,
          "aberta": BOOL, "escolher": INT, "favorito": BOOL, "descartar": BOOL}),
    tool("versao", "Troca de versão mantendo o quadro.",
         {"para": {"type": ["string", "integer"]}}, ["para"]),
    tool("luzes", "Ajusta os light groups do EXR.",
         {"grupos": {"type": "object", "additionalProperties": {"type": "object",
          "properties": {"stops": NUM, "cor": {"type": "array", "items": NUM, "minItems": 3, "maxItems": 3},
                         "solo": BOOL, "mudo": BOOL}, "additionalProperties": False}},
          "original": BOOL, "aberto": BOOL}),
    tool("cripto", "Consulta os conjuntos Cryptomatte e seleciona objetos.",
         {"conjunto": TEXT, "ligado": BOOL, "nomes": {"type": ["array", "null"], "items": TEXT, "maxItems": 256},
          "exportar": TEXT}),
    tool("ficha", "Mostra a ficha da geração da fonte ou take escolhido.",
         {"aberta": BOOL, "completo": BOOL}),
    tool("exportar", "Exporta o intervalo em MP4 em segundo plano.",
         {"caminho": TEXT, "primeiro": INT, "ultimo": INT}),
    tool("notas", "Consulta notas do shot e alterna resolução pelo ID.",
         {"resolver": TEXT, "exportar": {"type": ["boolean", "string"]}}),
    tool("framestore", "Salva, mostra ou limpa os quatro slots de quadro.",
         {"salvar": dict(INT, minimum=1, maximum=4), "ativar": {"type": ["integer", "boolean", "null"]},
          "modo": dict(TEXT, enum=MEDIA_MODES), "cortina": NUM, "limpar": BOOL}),
    tool("pacote_agente", "Grava a folha, o recorte, a máscara disponível e pacote.json.",
         {"preset": dict(TEXT, enum=["livre", "corrigir_borda", "refazer_regiao", "checar_flicker"]), "pasta": TEXT}),
    tool("veredito", "Grava o veredito no board local e atualiza a linhagem.",
         {"aprovado": BOOL, "nota": TEXT, "arquivo": TEXT}, ["aprovado"]),
    tool("sessao", "Consulta, salva ou carrega sessão e modifica o marcador atual.",
         {"salvar": {"type": ["boolean", "string"]}, "carregar": TEXT, "marcador": TEXT}),
    tool("alembic", "Consulta a cena e seleciona câmera ou órbita.",
         {"pela_camera": BOOL, "enquadrar": BOOL, "camera": TEXT}),
    tool("anotacoes", "Consulta traços e marcadores do player.", {}),
]
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pulse_analise
import dependencias
TOOLS.extend(pulse_analise.tools(tool))
PAIR={"type":"array","items":NUM,"minItems":2,"maxItems":2}
view=next(t["inputSchema"]["properties"] for t in TOOLS if t["name"]=="vista")
view.update(idioma=dict(TEXT,enum=["pt","en"]), centro=PAIR, estabilizar=dict(PAIR,type=["array","boolean"]),
    hdr_tm=BOOL,ocio_video=BOOL,proxy=BOOL,qc_ativo=BOOL,decodificador=dict(TEXT,enum=["auto","cpu","gpu"]),
    area_segura=BOOL,recorte=dict(TEXT,enum=["nenhum","2.39","1.85","16:9","4:3","1:1","4:5","9:16"]),
    faixa_audio=dict(INT,minimum=0),legenda={"type":["integer","null"],"minimum":0})
SCHEMAS = {entry["name"]: entry["inputSchema"] for entry in TOOLS}


def local_path(value, *, output=False, suffixes=None, directory=False, check_media=True):
    if not value or len(value) > 8192 or any(ord(char) < 32 for char in value):
        raise ValueError("Caminho ausente ou inválido.")
    path = Path(value)

    def validate(candidate):
        if (not candidate.is_absolute() or len(candidate.drive) != 2
                or candidate.drive[1] != ":" or ":" in str(candidate)[2:]
                or candidate.is_reserved()):
            raise ValueError("Use um caminho absoluto em disco local.")
        if sys.platform == "win32":
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(candidate.anchor))
            if drive_type not in (2, 3, 5, 6):
                raise ValueError("O disco precisa ser local.")

    validate(path)
    validate(path.resolve(strict=False))
    if suffixes and not any(path.name.lower().endswith(suffix) for suffix in suffixes):
        raise ValueError("Use uma extensão aceita: " + ", ".join(suffixes) + ".")
    if output:
        parent = path.parent.resolve(strict=True)
        validate(parent)
        return parent / path.name
    path = path.resolve(strict=True)
    validate(path)
    if directory:
        if not path.is_dir():
            raise ValueError("Selecione uma pasta local.")
    elif not path.is_file() or (check_media and path.suffix.lower() not in MEDIA):
        raise ValueError("Selecione um arquivo aceito pelo Pulse.")
    return path


def validate_value(value, rule, field):
    types = rule["type"]
    if isinstance(types, str):
        types = [types]
    valid = (
        ("string" in types and type(value) is str and "\\x00" not in value)
        or ("boolean" in types and type(value) is bool)
        or ("integer" in types and type(value) is int and 0 <= value <= 2**53 - 1)
        or ("number" in types and type(value) in (int, float)
            and abs(value) <= 2**53 - 1 and math.isfinite(value))
        or ("null" in types and value is None)
        or ("array" in types and type(value) is list)
        or ("object" in types and type(value) is dict)
    )
    if not valid or ("enum" in rule and value not in rule["enum"]):
        raise ValueError(f"Argumento inválido: {field}.")
    if type(value) in (int, float) and not rule.get("minimum", -math.inf) <= value <= rule.get("maximum", math.inf):
        raise ValueError(f"Argumento fora da faixa: {field}.")
    if type(value) is list:
        if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", math.inf):
            raise ValueError(f"Tamanho inválido: {field}.")
        for item in value:
            validate_value(item, rule["items"], field)
    if type(value) is dict:
        props = rule.get("properties", {})
        for key, item in value.items():
            subrule = props.get(key, rule.get("additionalProperties", False))
            if not subrule:
                raise ValueError(f"Argumento desconhecido: {field}.{key}.")
            validate_value(item, subrule, f"{field}.{key}")


def validated_args(name, args):
    schema = SCHEMAS[name]
    props = schema["properties"]
    if not isinstance(args, dict) or args.keys() - props.keys():
        raise ValueError("Argumentos desconhecidos ou inválidos.")
    if set(schema["required"]) - args.keys():
        raise ValueError("Faltam argumentos obrigatórios.")
    for field, value in args.items():
        validate_value(value, props[field], field)
    return args


def preparar_args(name, args):
    args = args.copy()
    if ("base_esperada" in args and args["base_esperada"] is not None):
        args["base_esperada"] = str(local_path(args["base_esperada"], check_media=False))
    if "caminhos" in args:
        args["caminhos"] = [str(local_path(path)) for path in args["caminhos"]]
    if name in ("comparar", "abrir") and "caminho" in args:
        args["caminho"] = str(local_path(args["caminho"], check_media=name != "abrir",
                                         suffixes=MEDIA | {".abc"} if name == "abrir" else MEDIA))
    if name == "veredito" and args.get("arquivo"):
        args["arquivo"] = str(local_path(args["arquivo"]))
    if name == "exportar" and args.get("caminho"):
        args["caminho"] = str(local_path(args["caminho"], output=True, suffixes={".mp4"}))
    if name == "cripto" and args.get("exportar"):
        args["exportar"] = str(local_path(args["exportar"], output=True, suffixes={".png"}))
    if name == "notas" and type(args.get("exportar")) is str and args["exportar"]:
        args["exportar"] = str(local_path(args["exportar"], output=True, directory=True, check_media=False))
    if name == "pacote_agente" and args.get("pasta"):
        args["pasta"] = str(local_path(args["pasta"], directory=True, check_media=False))
    if name == "sessao":
        suffixes = {".pulse.json", ".rolo.json"}
        if args.get("carregar"):
            path = local_path(args["carregar"], suffixes=suffixes, check_media=False)
            args["carregar"] = str(path)
            with path.open("rb") as source:
                doc = json.loads(source.read(MAX_MESSAGE + 1))
            if not isinstance(doc, dict) or type(doc.get("arquivo")) is not str:
                raise ValueError("Sessão inválida.")
            doc["arquivo"] = str(local_path(doc["arquivo"], check_media=False, suffixes=MEDIA | {".abc"}))
            if doc.get("comparacao") is not None:
                pair = doc["comparacao"]
                if not isinstance(pair, dict) or type(pair.get("caminho")) is not str:
                    raise ValueError("Comparação inválida na sessão.")
                pair["caminho"] = str(local_path(pair["caminho"]))
            if doc.get("cor") is not None:
                color = doc["cor"]
                if not isinstance(color, dict):
                    raise ValueError("Cor inválida na sessão.")
                if color.get("config") is not None:
                    if type(color["config"]) is not str:
                        raise ValueError("Configuração inválida na sessão.")
                    color["config"] = str(local_path(color["config"], check_media=False, suffixes={".ocio"}))
            args["documento"] = doc
        if type(args.get("salvar")) is str and args["salvar"]:
            args["salvar"] = str(local_path(args["salvar"], output=True, suffixes=suffixes))
    return args


def call_player(player, name, args):
    path = None
    args = preparar_args(name, args)
    fields=pulse_analise.fields(name,args,local_path)
    if name=="baixar":
        if not getattr(player,"stdio",False):
            raise ValueError("O download requer uma chamada explícita por stdio.")
        return {"content":[{"type":"text","text":json.dumps(dependencias.baixar(args["o_que"]))}]}
    if fields is not None:
        pass
    elif name == "capturar":
        if "caminho" in args:
            path = local_path(args["caminho"], output=True, suffixes={".png"})
        fields = []
    elif name == "ir_para_quadro":
        fields = [args["quadro"]]
    elif name == "tocar":
        fields = [int(args["tocando"])]
    elif name == "ler_pixel":
        fields = [args["x"], args["y"]]
    elif name == "estado":
        fields = []
    else:
        fields = [json.dumps(args, ensure_ascii=False, separators=(",", ":"), allow_nan=False)]
    kind, data = player.request(name, fields)
    if kind == "ERR":
        raise ValueError(data.decode("utf-8"))
    if kind == "IMG":
        return pulse_analise.image_result(name,args,data,local_path)
    if kind == "PNG":
        if path is not None:
            with path.open("xb") as target:
                target.write(data)
        return {"content": [{"type": "image", "mimeType": "image/png",
                             "data": base64.b64encode(data).decode("ascii")}]}
    payload = data.decode("utf-8")
    if name=="ler_pixel":
        payload=json.dumps(pulse_analise.pixel(json.loads(payload)),ensure_ascii=False,allow_nan=False)
    if name in ("key","fervura","qc"):
        payload=json.dumps(pulse_analise.results(name,json.loads(payload)),ensure_ascii=False)
    if name=="estado":
        state=json.loads(payload)
        state["baixando"]=dependencias.andamento()
        payload=json.dumps(state,ensure_ascii=False)
    return {"content": [{"type": "text", "text": payload}]}


def rpc(player, raw):
    def error(rid, code, msg):
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}

    try:
        request = json.loads(raw)
    except (ValueError, RecursionError):
        return error(None, -32700, "JSON inválido.")
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
        return error(None, -32600, "Pedido JSON-RPC inválido.")
    rid = request.get("id")
    method = request.get("method")
    params = request.get("params", {})
    if type(rid) not in (str, int, type(None)) or not isinstance(method, str):
        return error(None, -32600, "Pedido JSON-RPC inválido.")
    if "id" not in request:
        return None
    if not isinstance(params, dict):
        return error(rid, -32602, "Parâmetros devem ser um objeto.")
    if method == "initialize":
        result = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "Pulse", "version": "0.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in SCHEMAS:
            return error(rid, -32602, "Ferramenta desconhecida.")
        try:
            result = call_player(player, name, validated_args(name, params.get("arguments", {})))
        except (ValueError, OSError, TimeoutError) as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    else:
        return error(rid, -32601, "Método desconhecido.")
    return {"jsonrpc": "2.0", "id": rid, "result": result}


class Player:
    def __init__(self, executable, args):
        self.proc = subprocess.Popen(
            [executable, "--pulse-mcp-child", *args], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=sys.stderr,
        )
        self.responses = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                line = self.proc.stdout.readline(128)
                kind, size = line.split()
                count = int(size)
                if kind not in (b"OK", b"ERR", b"PNG", b"IMG") or not 0 <= count <= MAX_RESULT:
                    break
                data = self.proc.stdout.read(count)
                if len(data) != count:
                    break
                self.responses.put((kind.decode("ascii"), data))
        except (ValueError, OSError):
            pass
        self.responses.put(None)

    def request(self, name, fields):
        ticks = ctypes.windll.kernel32.GetTickCount64
        ticks.restype = ctypes.c_uint64
        deadline = ticks() + 60000
        raw = "\t".join([name, *map(str, fields), str(deadline)]).encode("utf-8") + b"\n"
        if len(raw) > MAX_MESSAGE:
            raise ValueError("Pedido ao player excede o limite de bytes.")
        self.proc.stdin.write(raw)
        self.proc.stdin.flush()
        try:
            response = self.responses.get(timeout=60)
        except queue.Empty:
            self.close()
            raise TimeoutError("A janela do Pulse excedeu 60 s.")
        if response is None:
            raise ValueError("A janela do Pulse foi fechada.")
        return response

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def encode(message):
    return json.dumps(message, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def stdio(player):
    incoming = queue.Queue(maxsize=1)

    def read_input():
        pending = bytearray()
        fd = sys.stdin.fileno()
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                if pending:
                    incoming.put(bytes(pending))
                incoming.put(b"")
                return
            pending.extend(chunk)
            while (end := pending.find(b"\n")) >= 0:
                incoming.put(bytes(pending[:end + 1]))
                del pending[:end + 1]
            if len(pending) > MAX_MESSAGE:
                incoming.put(bytes(pending))
                return

    threading.Thread(target=read_input, daemon=True).start()
    while player.proc.poll() is None:
        try:
            raw = incoming.get(timeout=0.2)
        except queue.Empty:
            continue
        if not raw:
            break
        if len(raw) > MAX_MESSAGE:
            print("Pulse MCP: mensagem stdio excede o limite.", file=sys.stderr)
            break
        result = rpc(player, raw)
        if result is not None:
            sys.stdout.buffer.write(encode(result) + b"\n")
            sys.stdout.buffer.flush()


def request_status(path, hosts, origins, types, lengths, transfer, allowed_host, allowed_origin):
    if path != "/mcp":
        return 404, 0
    if len(hosts) != 1 or hosts[0] not in allowed_host:
        return 403, 0
    if len(origins) > 1 or (origins and origins[0] != allowed_origin):
        return 403, 0
    if transfer:
        return 400, 0
    if len(types) != 1 or types[0].split(";")[0].strip().lower() != "application/json":
        return 415, 0
    if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
        return 400, 0
    if len(lengths[0]) > 5 or int(lengths[0]) > MAX_MESSAGE:
        return 413, 0
    return (200, int(lengths[0])) if int(lengths[0]) > 0 else (400, 0)


class Handler(BaseHTTPRequestHandler):
    server_version = "PulseMCP"
    timeout = 5

    def log_message(self, *args):
        pass

    def respond(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        self.respond(405 if self.path == "/mcp" else 404)

    def do_POST(self):
        port = self.server.server_port
        headers = self.headers.get_all
        status, size = request_status(
            self.path, headers("Host", []), headers("Origin", []),
            headers("Content-Type", []), headers("Content-Length", []),
            headers("Transfer-Encoding", []), {LOOPBACK, f"{LOOPBACK}:{port}"},
            f"http://{LOOPBACK}:{port}",
        )
        if status != 200:
            self.respond(status)
            return
        versions = headers("MCP-Protocol-Version", [])
        if len(versions) > 1 or (versions and versions[0] != PROTOCOL):
            self.respond(400)
            return
        raw = self.rfile.read(size)
        if len(raw) != size:
            self.respond(400)
            return
        result = rpc(self.server.player, raw)
        self.respond(202 if result is None else 200, b"" if result is None else encode(result))


class LoopbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main(argv):
    mode, executable, *args = argv
    if mode == "stdio":
        player = Player(executable, args)
        player.stdio=True
        try:
            stdio(player)
        finally:
            player.close()
        return
    port = int(mode)
    if not 1 <= port <= 65535 or port == 47110:
        raise ValueError("Porta MCP indisponível para o Pulse.")
    with LoopbackServer((LOOPBACK, port), Handler) as server:
        player = Player(executable, args)
        server.player = player
        server.timeout = 0.2
        try:
            while player.proc.poll() is None:
                server.handle_request()
        finally:
            player.close()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        print(f"Pulse MCP: {error}", file=sys.stderr)
        sys.exit(1)
