# Pulse

**Revisão de vídeo e sequências EXR para Windows x64**, com comparação de versões, análise de imagem e anotações por quadro. Pulse é o port do [Rolo](https://github.com/neuralcheckpoint/rolo) para Blood.

[Baixar a versão para Windows](https://github.com/neuralcheckpoint/pulse/releases/latest) · [Guia de uso](docs/guia.md) · [Reproduzir as capturas](docs/demo.ps1)

![Pulse mostrando a imagem sintética Orbits e os scopes RGB à direita](docs/images/scopes.png)

## Primeiros passos

1. Baixe o ZIP da release e extraia a pasta **Pulse** inteira. Mantenha as DLLs e os scripts junto de `Pulse.exe`.
2. Abra o executável. Se faltar o FFmpeg, abra **Dependências** e confirme a instalação, ou coloque `ffmpeg.exe` e `ffprobe.exe` no PATH. Para EXR use Python 3.12 com `numpy` e `OpenEXR`. A gestão de cor OCIO usa `opencolorio`.
3. Solte um vídeo ou o primeiro EXR de uma sequência na janela. **Espaço** toca ou pausa. Use **←** e **→** para conferir um quadro de cada vez e **W** para mostrar os scopes.
4. Marque entrada e saída com **I** e **O**. Salve com **Ctrl+S**. O arquivo `.pulse.json` guarda referências à mídia, então mantenha os originais no lugar.

## Compare duas versões

Segure **Shift** ao soltar a segunda versão. Pressione **C** para ligar ou desligar a comparação. **Shift+C** percorre cortina, lado a lado, diferença ampliada e só B.

![Cortina central com a imagem original à esquerda e uma mudança de matiz à direita](docs/images/cortina.png)

Na cortina, as duas versões ocupam o mesmo espaço. A divisão vertical revela a mudança de matiz. Para localizar uma alteração pequena, pause e escolha **Diferença ×8** com duas imagens do mesmo tamanho.

![Diferença ampliada com o retângulo alterado sobre o fundo preto](docs/images/diferenca.png)

Nesta segunda comparação, acrescentamos um retângulo translúcido de 100 × 65 pixels ao original. O preto indica pixels iguais nas prévias RGB. Use o leitor de valores lineares para verificar diferenças de precisão em EXR.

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

## Demonstração sem mídia externa

As três capturas vieram do próprio Pulse com imagens geradas pelo filtro Mandelbrot do FFmpeg. Para reproduzi-las, abra o PowerShell na pasta do aplicativo, com FFmpeg no PATH. Escolha uma pasta de demonstração nova.

```powershell
$demo = (Resolve-Path .\docs\demo.ps1).Path
New-Item -ItemType Directory .\orbits-demo
Push-Location .\orbits-demo
try { & $demo } finally { Pop-Location }
```

Para explorar a comparação interativamente depois da demonstração, execute na pasta do aplicativo

```powershell
.\Pulse.exe .\orbits-demo\Orbits_v01.png --comparar .\orbits-demo\Orbits_v02.png --modo-comparacao cortina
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
