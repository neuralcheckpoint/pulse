# Pulse

[English](README.md) · **Português (Brasil)**

**Revisão de vídeo e sequências EXR para Windows x64**, com comparação de versões, análise de imagem e anotações por quadro. Pulse é o port do [Rolo](https://github.com/neuralcheckpoint/rolo) para Blood.

[Baixar a versão para Windows](https://github.com/neuralcheckpoint/pulse/releases/latest) · [Manual em português](docs/guia.md) · [English manual](docs/manual.md) · [Reproduzir as capturas](#reproduzir-as-capturas)

![Close de um olho mecânico em Tears of Steel com os scopes RGB à direita](docs/images/scopes.png)

*Plano `04_4b`, quadro 139, de [Tears of Steel](https://mango.blender.org/), da Blender Foundation ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).* Pressione **W** para abrir os scopes. Observe os picos vermelhos no waveform na posição dos dígitos iluminados.

## Primeiros passos

1. Baixe o ZIP da release e extraia a pasta **Pulse** inteira. Mantenha as DLLs e os scripts junto de `Pulse.exe`.
2. Abra o executável. Se faltar o FFmpeg, abra **Dependências** e confirme a instalação, ou coloque `ffmpeg.exe` e `ffprobe.exe` no PATH. Para EXR use Python 3.12 com `numpy` e `OpenEXR`. A gestão de cor OCIO usa `opencolorio`.
3. Use `.\Pulse.exe --pt` para abrir em português. Solte um vídeo ou o primeiro EXR de uma sequência na janela. **Espaço** toca ou pausa. Use **←** e **→** para conferir um quadro de cada vez e **W** para mostrar os scopes.
4. Marque entrada e saída com **I** e **O**. Salve com **Ctrl+S**. O arquivo `.pulse.json` guarda referências à mídia, então mantenha os originais no lugar.

## Compare duas versões

Segure **Shift** ao soltar a segunda versão. Pressione **C** para ligar ou desligar a comparação. **Shift+C** percorre cortina, lado a lado, diferença ampliada e só B.

![Cortina com o chroma e os equipamentos à esquerda e o cenário isolado à direita](docs/images/cortina.png)

No quadro 200 do plano `03_2a`, a metade esquerda mostra o plate de câmera. À direita, o cenário aparece recortado sobre preto. Acompanhe o corrimão de um lado ao outro e confira se sobrou verde entre as barras. Os dois EXRs têm 4096 × 2160 pixels.

## Conferir movimento entre quadros

![Diferença ampliada entre os quadros 130 e 131, com destaque para a mão sobre o console](docs/images/diferenca.png)

Pause e escolha **Diferença ×8** com duas imagens do mesmo tamanho. Nos quadros 130 e 131 do plano `02_3a`, a mão se move sobre o console. As pontas dos dedos ficam em evidência. Os contornos finos nos controles mostram que outros pixels também mudaram. O preto indica valores iguais nas prévias RGB. Para conferir os valores exatos do EXR, use a sonda linear.

## Explorar a fila de QC

![Fila de QC com três planos e miniaturas dos quadros 3, 6 e 9 do plano 03_2a](docs/images/queue.png)

Escolha o plano com **↑ / ↓**, selecione uma miniatura com **← / →** e pressione **Enter**. A borda externa marca a seleção. O retângulo âmbar dentro da imagem indica onde olhar. O Pulse pausa no quadro com a versão nova à esquerda e a referência à direita. **Esc** volta à fila.

| Plano do exercício | O que conferir |
|---|---|
| `03_2a` | O chroma reaparece nos quadros **3** e **9**. No **6**, o console entra por um único quadro. |
| `02_3a` | O quadro **2** repete o primeiro. Compare a posição da mão com a referência. |
| `04_4b` | As duas cópias são iguais. Abra o quadro **1** para conferir o controle. |

Repetimos e substituímos quadros de *Tears of Steel* para o exercício. O [gerador do exemplo](docs/examples/queue.py) informa as posições conhecidas dos alertas. São falhas inseridas para treinamento. Elas não fazem parte do filme nem foram detectadas por uma varredura automática em lote.

## Ler o relatório de um plano

![Checklist do Pulse com 12 de 12 quadros medidos, falha temporal e marcação visual de spill](docs/images/report.png)

Abra `03_2a_v002.mp4` sozinho e pressione **0**. Nesta execução, o Pulse mediu **12/12 quadros**. A verificação temporal sinalizou cinco quadros, começando com uma repetição no quadro 2. Isso aconteceu porque mantivemos a imagem parada em parte do exercício. Marcamos saturação e spill manualmente. As três miniaturas da fila apontam os quadros que substituímos de propósito.

<details>
<summary>Ver o resumo do relatório e a folha de contato</summary>

**03_2a_v002 · Com problemas** · 960 × 540 · Quadros 1–12

| Verificação | Resultado |
|---|---|
| Leitura, bordas esticadas e banding | OK nos 12 quadros |
| Quadros pretos, saltos ou repetições | Falha em 5 quadros. Primeiro achado no 2, idêntico ao anterior. |
| Saturação e spill | Falha visual |
| Realces, pretos, grão, canais das máscaras, comparação com referência e reprodução | Pendentes |

**Nota da revisão** — Chroma nos quadros 3 e 9. Plano errado no 6. Restaurar o plate tratado.

![Folha do Pulse em ordem de leitura, com quatro quadros por linha](docs/examples/review_folha.png)

</details>

[Abrir o relatório exportado em Markdown](docs/examples/review.md) · [Ver a folha com os 12 quadros](docs/examples/review_folha.png) · [Fazer o exercício](docs/guia.md#exercício-de-qc)

O [manual em português](docs/guia.md#interpretar-o-veredito) explica os vereditos e como exportar os dois arquivos.

## Do alerta ao relatório

| Etapa | Controle | Resultado |
|---|---|---|
| Localizar alterações | **F4** | Mostra trechos que mudaram em relação à referência. |
| Filtrar alertas | **F5** ou **Shift+F5** | Agrupa os alertas de QC ou mostra apenas os graves. |
| Conferir um trecho | **F6**, depois **J** ou **Shift+J** | Abre as miniaturas e navega entre os trechos. |
| Marcar um detalhe | **D** ou **Shift+D** | Desenha no quadro ou ao longo do intervalo. |
| Registrar a revisão | **0** → **Gravar relatório** | Salva o checklist em Markdown e uma folha PNG. |

O QC roda em segundo plano. Confira a quantidade de quadros analisados antes de fechar o relatório. O áudio pode seguir enquanto o visor pula quadros sob carga. Dois fluxos 4K com scopes, estabilização e QC podem ficar abaixo da taxa original. **F3** mostra as estatísticas e **F2** alterna o modo leve.

A fila visual também abre relatórios JSON existentes. O gerador externo `qc_combinado.py` exigido por `lote.py` para criar novos lotes não acompanha o projeto. O QC integrado ao player funciona sem esse gerador.

## Reproduzir as capturas

*Tears of Steel* © 2012 Blender Foundation · [mango.blender.org](https://mango.blender.org/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) · [Xiph.org](https://media.xiph.org/tearsofsteel/README.txt)

O Pulse exibe os EXRs em sRGB com o OCIO desligado. As capturas mostram a interface, a cortina e a diferença ampliada. O [script de demonstração](docs/demo.ps1) baixa cinco EXRs do [acervo Xiph](https://media.xiph.org/tearsofsteel/) (cerca de 204 MB), confere os hashes SHA-256 e captura três PNGs. Os EXRs ficam na sua máquina.

Use PowerShell 7 e as dependências de EXR indicadas acima. O ZIP original da v5 é anterior a estes exemplos. Se você usa o ZIP, salve o [script atual](https://raw.githubusercontent.com/neuralcheckpoint/pulse/main/docs/demo.ps1) em `docs\demo.ps1` dentro da pasta extraída. Se compilou a versão atual, o script já está no lugar. Execute na pasta do aplicativo.

```powershell
$player = (Resolve-Path .\Pulse.exe).Path
$demo = (Resolve-Path .\docs\demo.ps1).Path
New-Item -ItemType Directory .\plate-demo -ErrorAction Stop
Push-Location .\plate-demo
try { & $demo -Player $player } finally { Pop-Location }
```

## Compilar a partir do código

Use Windows x64, PowerShell 7, Git, Python, Windows SDK e as ferramentas de C++ do Visual Studio. O build foi testado com o SDK Blood v0.0.25 e LLVM com Clang, LLD e llvm-ar. Aponte `PULSE_TOOLCHAIN` para uma pasta com `sdk\bin\blood.exe` e `llvm\bin\clang.exe`. Mantenha essa pasta fora do clone.

```powershell
$env:PULSE_TOOLCHAIN = 'D:\toolchain'
pwsh -NoProfile -File .\compilar.ps1
```

O script compila os shaders e as bibliotecas nativas, executa os testes Blood, o check e o lint e grava `Pulse.exe`, duas DLLs e `MANIFESTO.sha256` na raiz. O build não instala as dependências.

| Parte | Arquivos de entrada |
|---|---|
| Interface e reprodução | [janela.blood](janela.blood), [transporte.blood](transporte.blood), [video.blood](video.blood) |
| Áudio, fila de leitura e GPU | [audio_pcm.cpp](audio_pcm.cpp), [prefetch.cpp](prefetch.cpp), [gpu.hlsl](gpu.hlsl) |
| EXR e análises | [exr.py](exr.py), [analises.blood](analises.blood), [revisao.blood](revisao.blood) |
| Automação local | [pulse_mcp.py](pulse_mcp.py), [guia de uso](docs/guia.md) |
