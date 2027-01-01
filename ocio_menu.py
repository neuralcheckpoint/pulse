"""Lista e valida escolhas de cor no mesmo ambiente usado pelo leitor EXR."""

import json
import os
from pathlib import Path
import subprocess
import sys

from dependencias import python_ocio
from exr import ambiente_ocio, processador


def catalogo(config, entrada, display, view, look):
    import PyOpenColorIO as ocio

    cfg = ocio.Config.CreateFromFile(config)
    entradas = list(cfg.getColorSpaceNames())
    displays = [dict(nome=d, views=list(cfg.getViews(d))) for d in cfg.getDisplays()]
    looks = list(cfg.getLookNames())
    linear = cfg.getColorSpace("scene_linear")
    if not entradas or not displays or linear is None:
        raise ValueError("A configuração precisa de espaço scene_linear e display.")
    display = display or cfg.getDefaultDisplay()
    entrada = entrada or linear.getName()
    view = view or cfg.getDefaultView(display)
    if not any(d["nome"] == display and view in d["views"] for d in displays):
        raise ValueError("Display ou view indisponível.")
    if cfg.getColorSpace(entrada) is None or (look and look != "-" and look not in looks):
        raise ValueError("Espaço de entrada ou look indisponível.")
    processador(config, entrada, display, view, look)
    return dict(entradas=entradas, displays=displays, looks=looks, config=config,
                entrada=entrada, display=display, view=view, look="" if look == "-" else look)


def consultar(config, entrada, display, view, look):
    configs, candidatos = ambiente_ocio(python_ocio, enumerar=True)
    config = config or configs[0]
    if config not in configs:
        configs.insert(0, config)
    erro = ""
    for python, modulos in candidatos:
        if modulos is not None and not modulos.is_dir():
            continue
        env = dict(os.environ)
        if modulos:
            env["PYTHONPATH"] = str(modulos)
        try:
            p = subprocess.run([python, "-B", "-X", "utf8", __file__, "worker", config, entrada, display, view, look],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=3,
                               env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            dados = json.loads(p.stdout)
            if p.returncode == 0 and "entradas" in dados:
                dados["configs"] = [
                    dict(nome=Path(c).name if not c.startswith("ocio://") else c[7:], valor=c)
                    for c in configs
                ]
                return dados
            if "erro" in dados and "No module named" not in dados["erro"]:
                erro = dados["erro"]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    return {"erro": erro or "PyOpenColorIO indisponível para a configuração pedida."}


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        resultado = catalogo(*args[1:]) if args[0] == "worker" else consultar(*args)
    except Exception as e:
        resultado = {"erro": str(e)}
    print(json.dumps(resultado, ensure_ascii=True))


