"""Contratos MCP de revisão. A janela mantém as medições e a mídia."""
import base64
import json
from pathlib import Path
import statistics
import tempfile
# Carregue as extensões antes de a thread stdio bloquear em os.read no Windows.
try:
    import OpenEXR
    import numpy as np
except (ImportError, OSError):
    OpenEXR = np = None

TEXT = {"type":"string"}
BOOL = {"type":"boolean"}
UNIT = {"type":"number","minimum":0,"maximum":1}
BOX = {"type":["array","null"],"items":UNIT,"minItems":4,"maxItems":4}
POINT = {"type":"array","items":{"type":"number"},"minItems":2,"maxItems":2}
STROKE = {"type":"array","items":POINT,"minItems":3}


def tools(tool):
    return [
        tool("baixar","Baixa uma dependência opcional para uso no Pulse com autorização explícita.",
             {"o_que":dict(TEXT,enum=["ffmpeg","ocio"])},["o_que"]),
        tool("revisao","Escolhe o filtro ou navega pelos trechos da revisão.",
             {"acao":dict(TEXT,enum=["estado","mudancas","alertas","graves","fora","folha","proximo","anterior","fechar"])}),
        tool("key","Tremor do alpha semitransparente entre quadros consecutivos exibidos.",{}),
        tool("fervura","Mudança temporal de textura e forma com compensação de câmera.",
             {"quadro":{"type":"integer","minimum":0}}),
        tool("contra","Compara os extremos do plano com referências aprovadas. Caminho vazio remove.",
             {"first":TEXT,"last":TEXT,"ligado":BOOL,"modo":dict(TEXT,enum=["transparencia","cortina"]),"cortina":UNIT}),
        tool("qc","Consulta alertas. pedido e grao usam [x,y,largura,altura] em frações, origem superior esquerda.",
             {"pedido":BOX,"grao":{"type":["object","null"],"properties":{"a":BOX,"b":BOX},"required":["a"]}}),
        tool("diferenca","Mostra a diferença ampliada em relação à versão anterior.",{"ligada":BOOL},["ligada"]),
        tool("folha","Folha de contato PNG do intervalo ou trechos da revisão.",
             {"trechos":BOOL,"caminho":TEXT,"quadros":{"type":"integer","minimum":1,"maximum":64},
              "largura":{"type":"integer","minimum":64,"maximum":4096},"colunas":{"type":"integer","minimum":1,"maximum":16}}),
        tool("refazer","Gera máscara PNG dos traços do intervalo, em coordenadas do Nuke.",
             {"caminho":TEXT,"tracos":{"type":"array","items":STROKE}}),
        tool("checklist","Marca conferências visuais e exporta o relatório da versão.",
             {"marcar":{"type":"object","additionalProperties":dict(TEXT,enum=["ok","problema","na","pendente"])},
              "aceitar":{"type":"object","additionalProperties":BOOL},"nota":TEXT,"zerar":BOOL,
              "relatorio":{"type":["boolean","string"]},"aberto":BOOL}),
    ]


def fields(name, args, local_path):
    if name in ("refazer","folha"):
        if args.get("caminho"):
            dest=local_path(args["caminho"],output=True,suffixes={".png"})
            if dest.exists():
                raise ValueError("O PNG de destino já existe.")
        if name=="refazer":
            return [json.dumps(args.get("tracos",[]),allow_nan=False,separators=(",",":"))]
        return [args.get("quadros",12),args.get("colunas",4),args.get("largura",1280),int(args.get("trechos",False))]
    if name=="contra":
        parts=[]
        for key in ("first","last"):
            value=args.get(key)
            parts.append(str(local_path(value,suffixes={".png",".jpg",".jpeg"})) if value else ("-" if value=="" else ""))
        return [*parts,int(args["ligado"]) if "ligado" in args else "",args.get("modo",""),args.get("cortina","")]
    if name=="qc":
        def rect(value):
            if value is None:
                return "[]"
            x,y,w,h=value
            if w<=0 or h<=0 or x+w>1.0000001 or y+h>1.0000001:
                raise ValueError("A região precisa caber na imagem e ter área positiva.")
            return json.dumps(value,separators=(",",":"))
        grain=args.get("grao")
        if grain is not None and not grain.get("a"):
            raise ValueError("Escolha a região de grão da fonte A.")
        return [rect(args["pedido"]) if "pedido" in args else "",
                rect(grain["a"]) if grain else ("[]" if "grao" in args else ""),
                rect(grain.get("b") or grain["a"]) if grain else ""]
    if name=="diferenca":
        return [int(args["ligada"])]
    if name=="revisao":
        return [args.get("acao","estado")]
    if name in ("key","fervura"):
        return [args.get("quadro","")]
    if name=="checklist":
        if type(args.get("relatorio")) is str and args["relatorio"]:
            args["relatorio"]=str(local_path(args["relatorio"],output=True,suffixes={".md"}))
        return [json.dumps(args,ensure_ascii=False,separators=(",",":"))]
    return None


def image_result(name,args,data,local_path):
    info, image=data.split(b"\n",1)
    meta=json.loads(info)
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("PNG incompleto.")
    if args.get("caminho") or name=="refazer":
        path=(local_path(args["caminho"],output=True,suffixes={".png"}) if args.get("caminho")
              else Path(tempfile.mkdtemp(prefix="pulse_refazer_"))/"mascara.png")
        with path.open("xb") as f:
            f.write(image)
        meta["mascara" if name=="refazer" else "caminho"]=str(path)
    content=[{"type":"text","text":json.dumps(meta,ensure_ascii=False)}]
    if name=="folha":
        content.insert(0,{"type":"image","mimeType":"image/png","data":base64.b64encode(image).decode("ascii")})
    return {"content":content}


def results(name, data):
    if name=="qc":
        result=data["qc"]
        p=data["pedido"]
        if p is not None:
            samples=sorted(p.pop("amostras"))
            def entry(q,v):
                return {"quadro":int(q),"pct":round(v*100,2)}
            p.update(medidos=len(samples),limite_pct=0.05,
                     pior=entry(*max(samples,key=lambda x:x[1])) if samples else None,
                     passaram_do_limite=[entry(q,v) for q,v in samples if v>0.0005],
                     estado="medido" if samples else "aguardando referência")
        g=data["grao"]
        if g is not None:
            g["razao_a_sobre_b"]=({k:(g["a"][k]/g["b"][k] if g["b"][k]>1e-6 else None)
                                    for k in ("luma","croma")} if g["a"] and g["b"] else None)
        result.update(pedido=p,grao=g)
        return result
    rows=data["curva"]
    rows.sort()
    for r in rows:
        r[0]=int(r[0])
    def median(i):
        return statistics.median_high(r[i] for r in rows) if rows else 0
    mf=median(1)
    if name=="key":
        selected=set(data.pop("indices_salto"))
        mf=data["mediana"]
        jumps=[dict(quadro=q,tremor=t) for q,t in rows if q in selected]
        data.pop("atual",None)
        data.update(mediana=mf,saltos=jumps,intervalo_entre_saltos=[
            b["quadro"]-a["quadro"] for a,b in zip(jumps,jumps[1:])])
    else:
        mm=median(2)
        worst=sorted(rows,key=lambda r:max(r[1]/max(mf,.05),r[2]/max(mm,.05)),reverse=True)
        data.update(mediana={"fervura":mf,"morph":mm},piores=[
            dict(quadro=q,fervura=f,morph=m) for q,f,m in worst[:8]])
        now=data.get("atual")
        if now:
            values=now.pop("mapa")
            now["regioes"]="16x9"
            for i,k in enumerate(("fervura_por_regiao","morph_por_regiao")):
                now[k]=[[round(v,1) for v in values[j+i:j+32:2]] for j in range(0,len(values),32)]
    return data



def sample_exr(path, layer, mix, x, y):
    import math
    import exr
    if OpenEXR is None:
        raise ValueError("A sonda linear exige OpenEXR e NumPy.")
    exr.OpenEXR, exr.np = OpenEXR, np
    image=OpenEXR.File(path,separate_channels=True)
    layers=exr.camadas(image)
    primary=next((entry for entry in layers if entry[0]==layer),layers[0])
    display=exr.janela(primary[1].header,"displayWindow")
    xp,yp=display[0]+x,display[3]-y
    def values(entry):
        _,part,names=entry
        rect=exr.janela(part.header,"dataWindow")
        if not (rect[0]<=xp<=rect[2] and rect[1]<=yp<=rect[3]):
            return {}
        return {name:float(exr.plano(part,name,rect)[yp-rect[1],xp-rect[0]]) for name in names.values()}
    def finite(v):
        return v if math.isfinite(v) else None
    data=values(primary)
    if not data:
        raise ValueError("Pixel fora do data window.")
    rgb_names,alpha=exr.papeis(primary[2])
    rgb=[data.get(k,0.) for k in rgb_names]
    weights=exr.termos(mix)
    if primary[0] in weights:
        rgb=[0.,0.,0.]
        for entry in layers:
            if entry[0] not in weights:
                continue
            v=values(entry)
            for channel,(key,weight) in enumerate(zip(exr.papeis(entry[2])[0],weights[entry[0]])):
                rgb[channel]+=v.get(key,0.)*weight
        data=dict(zip("RGBA",[*rgb,data.get(alpha,1.)]))
    aovs={}
    for entry in layers:
        k=entry[0].lower().split('.')[-1]
        tag=('Z' if k in ('z','depth') else 'N' if k in ('n','normal','normals') else 'P' if k in ('p','position') else None)
        if tag and tag not in aovs:
            vec=list(values(entry).values())[:3]
            if vec:
                aovs[tag]=[finite(v) for v in vec]
    return {k.split('.')[-1]:finite(v) for k,v in data.items()},rgb,aovs


def pixel(data):
    import math
    if "exr" in data:
        try:
            vals,rgb,aovs=sample_exr(data.pop("exr"),data["camada"],data.pop("mix"),data["x"],data["y"])
            ref=data.pop("b")
            delta=None
            if ref:
                try:
                    _,b,_=sample_exr(ref,data["camada"],"",data["x"],data["y"])
                    delta=[v-u if math.isfinite(v-u) else None for v,u in zip(rgb,b)]
                except ValueError:
                    pass
        except (ImportError,RuntimeError,KeyError,IndexError,TypeError) as exc:
            raise ValueError("Não foi possível ler o pixel linear do EXR.") from exc
    else:
        vals={c:data[c]/255 for c in "RGBA"}
        rgb=[vals[c] for c in "RGB"]
        aovs,delta={},None
        data["camada"]="rgba"
    luma=sum(a*b for a,b in zip(rgb,(.2126,.7152,.0722)))
    data.update(valores=vals,aovs=aovs,delta_b=delta,stops=math.log2(luma/.18) if luma>0 and math.isfinite(luma) else None)
    return data

