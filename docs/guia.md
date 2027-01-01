# Pulse 5 · Manual para Windows x64

[Início e instalação](../README.pt-BR.md) · [English](manual.md) · [Exercício de QC](#exercício-de-qc) · [Relatório](#interpretar-o-veredito) · [Linha de comando](#exemplos-no-powershell) · [Automação](#automação)

Abra com `.\Pulse.exe --pt`. Pressione **Shift+F10** para acessar o menu do visor pelo teclado. Os formatos de vídeo incluem MOV, MP4, MKV, WebM, AVI, MXF e M4V, conforme os codecs disponíveis no FFmpeg.

Abra **Pulse.exe** e solte uma mídia na janela. O botão direito abre o menu e **F1** mostra os atalhos. Para usar o ZIP, extraia a pasta inteira e mantenha os arquivos Python e as DLLs ao lado do executável.

O player e a interface são escritos em Blood. O visor usa Direct3D 11, C++ e shaders HLSL pré-compilados. A janela e os controles continuam em Win32/GDI. A abertura de mídia usa `ffmpeg.exe` e `ffprobe.exe`. O FFmpeg decodifica o som em estéreo a 48 kHz. O Pulse usa a posição da saída de áudio do Windows para escolher o quadro. Se a saída não abrir, tenta usar `ffplay.exe` e o relógio do player. Use o PATH, a pasta do executável ou a instalação local do Pulse. Em **Dependências**, escolha FFmpeg ou OpenColorIO e confirme o download. Reabra a mídia após a instalação. A instalação do Rolo em Rust não é usada nem substituída.

**Reprodução em 4K.** O som continua quando a imagem atrasa. Com dois vídeos, scopes, H e QC juntos, o visor pode pular quadros. Pause para julgar um quadro específico. Em vídeo, o QC também mede os pares consecutivos que o visor pulou, até o limite de 50 mil pares. Em EXR, as curvas temporais podem continuar sendo calculadas após o QC geral chegar ao fim. Confira a cobertura antes de concluir a revisão.

## GPU e cor na versão 5

Abra o Pulse normalmente e pressione **F3**. O indicador mostra **D3D11** nos quadros desenhados com aceleração. Se o driver ou a combinação de ferramentas não for compatível, o visor usa a CPU. Há caminhos em CPU para painéis, scopes, algumas comparações e diagnósticos. Capturas automáticas e o MCP sem janela começam na CPU para facilitar a reprodução de resultados.

O visor de EXR pode usar na GPU a mesma LUT OCIO de 129³ entradas do Rolo em Rust. É uma aproximação. Em cores saturadas, use a transformação exata para decidir a aprovação. A opção abaixo vale apenas para o processo PowerShell atual e os programas iniciados nele. Execute na pasta extraída.

```powershell
$env:PULSE_OCIO_EXATO = '1'
.\Pulse.exe
```

Para remover a opção, use `Remove-Item Env:PULSE_OCIO_EXATO`. Para selecionar o desenho do visor, defina `$env:PULSE_RENDER = 'cpu'` ou `'gpu'`. Para restaurar a escolha automática, use `Remove-Item Env:PULSE_RENDER`. Essas variáveis são independentes do decodificador de vídeo. A LUT acelerada atende RGB HALF contíguo com janela completa, sem mistura de luzes. O processamento de FLOAT, recortes incompatíveis e mix de luzes preserva o caminho de cor pela CPU. As medições lineares de EXR e a exportação não são obtidas da LUT de exibição.

## Análise e reprodução

- Com som, o Pulse pode pular quadros para acompanhar a faixa A. Pause para conferir um quadro específico. As curvas temporais comparam somente quadros consecutivos. A varredura de QC tem seu próprio contador de cobertura.
- A e B podem antecipar a leitura de vídeo SDR em resolução integral. Cada fila comporta de dois a dez quadros conforme o tamanho do quadro e a RAM livre. Essas filas e os processos de decodificação consomem memória além do cache de prévias.
- Na tela simples e na cortina SDR com dimensões iguais, os scopes podem acompanhar o visor D3D11. A CPU calcula os scopes sobre os pixels de origem da prévia. Em EXR, o grão é medido em segundo plano durante a reprodução. Para medir um par misto de EXR e vídeo, pause ou solicite o QC pelo MCP.

- A análise de grão, a comparação da região do pedido, o tremor de alpha, a variação temporal, a estabilização e a comparação de primeiro e último quadro leem os planos do EXR. A análise temporal usa uma grade de 16 bits. Grão e pedido podem levar mais tempo ao iniciar uma leitura.
- A leitura contínua de EXR envia a lista de caminhos uma vez e antecipa quadros em fila limitada. Em reprodução maior que o cache, prévias grandes usam uma janela de até três segundos e 2 GiB. Ao buscar em vídeo de taxa variável, o primeiro salto pode aguardar o índice.
- Em vídeos MOV ou MP4 SDR de 8 bits com taxa constante e pelo menos 240 quadros, o Pulse pode adiantar o início do vídeo perto do fim. Isso vale para o plano inteiro quando o primeiro quadro não está mais no cache e o arquivo tem contagem e tempo inicial compatíveis. É normal ver dois processos FFmpeg por um instante. O recorte de IN/OUT continua usando a busca normal.
- Para medir em mudo e sem janela, defina `$env:PULSE_RENDER = 'gpu'`, `$env:PULSE_METRICAS = '1'` e execute `.\Pulse.exe 'D:\midia\exemplo.mp4' --medir 60 --mudo --porta 0`. O contador registra apresentações concluídas. O campo `acelerados` conta as que passaram pelo desenho D3D11. A lista `intervalos_us` usa microssegundos. O teste desliga o QC em segundo plano.

## Controles e preferências

- Clique num marcador da linha do tempo para pausar nele. Passe o cursor para ler o texto. Com a caneta de trecho ativa, Ctrl+Z prioriza o traço de intervalo.
- Em **Sessão**, exporte notas e quadros anotados. Em **Frame Store**, limpe todos os slots. **Pacote e linhagem** reúne os pedidos de correção de borda, região e flicker, além da avaliação da mídia.
- Em **Cor e exposição**, escolha a configuração OCIO, entrada, display, view e look ou restaure o padrão. O Pulse salva as escolhas validadas, o decodificador e a geometria da janela normal.
- Durante a regravação de um EXR, o MCP pode informar que o quadro está indisponível. Aguarde a gravação e repita o pedido.

## Revisar um plano

| Ação | Controle |
| --- | --- |
| Tocar ou pausar, avançar um quadro ou dez | Espaço, ← / →, Shift+← / → |
| Definir entrada e saída, voltar a esses pontos | I / O, Home / End |
| Velocidade, mudo e volume | [ / ], M, roda sobre o volume |
| Ver quadros ou tempo, ir para um número | Clique ou duplo clique no contador |
| Mover, ampliar, enquadrar, modo cinema | Arrastar, roda, F, Tab |
| Canais, exposição e checklist de QC | R / G / B / A / L, + / −, 0 |
| Diagnósticos, scopes, guias e área segura | 1 a 9, W, Q, Shift+Q |
| Modo leve e estatísticas | F2, F3 |
| Vídeo anterior ou seguinte na pasta | Shift+PageUp / PageDown |
| Copiar quadro ou salvar PNG | Ctrl+C, Ctrl+Shift+S |
| Alternar legendas ou exportar o intervalo | Y, E |

![Scopes RGB ao lado do olho mecânico](images/scopes.png)

As teclas numéricas selecionam **1** sombras, **2** realces, **3** saturação, **4** costura, **5** temporal, **6** valores, **7** stops, **8** key e **9** key por cor. Use **0** para o checklist. Observe cada canal separadamente para verificar contaminação de borda. Para conferir os realces acima do branco de exibição, reduza a exposição e consulte os valores lineares do EXR.

A exportação cria um MP4 H.264 junto à fonte, com o intervalo no nome. Preserva o destino se ele já existir. A legenda pode vir de um SRT ou ASS ao lado do vídeo ou de uma faixa de texto embutida. A exportação usa a mídia e o intervalo, sem gravar as barras da janela.

## Comparar

![Cortina entre o plate de câmera e o cenário tratado](images/cortina.png)

- **Shift+soltar** abre uma segunda fonte. C alterna a comparação. Shift+C percorre cortina, lado a lado, diferença ampliada 8 vezes e só B. A diferença usa a prévia RGB de dimensões iguais com o vídeo pausado.
- **V** alterna a versão, **Shift+V** compara com a anterior e **Alt+↑ / ↓** navega nas versões. **Ctrl+1 a 4** guarda quadros na memória. **Alt+1 a 4** chama esses quadros.
- **Ctrl+soltar** carrega até duas imagens de referência para o primeiro e o último quadro. Use PNG. U alterna a sobreposição e Shift+U troca transparência e cortina. H estabiliza a visualização por translação a partir do detalhe sob o cursor. Em EXR, o rastreio usa os planos da imagem. Confira se o detalhe se mantém alinhado nos quadros vizinhos.
- Solte de dois a oito vídeos para montar a grade. T alterna a grade. Selecione uma célula e use S para marcar ou desmarcar em `_FAVORITOS.txt`. **Cuidado com X**. Move o arquivo selecionado para o `90_DESCARTE` já existente no shot. Se faltar a pasta, a operação é recusada. Não há desfazer automático. A referência de tempo e áudio é a fonte A.
- **Alt+soltar** cria uma sequência de planos por nome com a versão mais recente encontrada de cada plano. Ctrl+← / → muda de plano. A análise em segundo plano compara exposição, cor e grão nas emendas.

![Movimento da mão na diferença ampliada](images/diferenca.png)

## Revisão de VFX e QC

1. Abra um vídeo ou uma sequência EXR e delimite o intervalo com **I** e **O**. A medição automática pode continuar em segundo plano. Confira a cobertura antes de fechar o parecer.
2. Use **F4** para localizar mudanças contra B ou a versão anterior. **F5** agrupa alertas de QC. **Shift+F5** filtra os graves.
3. **F6** abre a folha com miniaturas dos trechos. Selecione uma para repetir o trecho. Use **J** e **Shift+J** para avançar e voltar. **Esc** encerra a revisão.
4. **0** abre o checklist. Marque as verificações visuais, registre notas e ressalvas e use **Gravar relatório**. Guarde o Markdown junto com a folha PNG. O checklist mantém os dados por versão.
5. Se já tiver o JSON de uma fila de QC, solte o relatório na janela ou use `--relatorio caminho.json`. Escolha o shot e uma miniatura. A borda indica a seleção, o retângulo interno indica a região suspeita. O player abre pausado, com a nova versão à esquerda. **Esc** volta à fila. O JSON de lote é diferente do relatório Markdown de um único plano.

O Pulse procura o arquivo opcional `rolo_entrega.json` na pasta da mídia e nas pastas acima. A ficha mais próxima define os requisitos. Os campos reconhecidos são `resolucao` (largura e altura), `fps`, `codec`, `bits` (mínimo), `primeiro_quadro` e `nome_com_versao`. Se a profundidade não estiver disponível no EXR, a regra de bits fica de fora.

No visor, **Ctrl+arrastar** delimita a caixa do pedido e **Alt+arrastar** escolhe uma região de grão. Um clique com o mesmo modificador limpa a seleção. Para informar os valores na comparação A/B, use `--mexeu 0.1,0.2,0.4,0.3` para indicar onde a alteração era esperada. A ordem é x, y, largura e altura em frações da imagem, com origem no canto superior esquerdo. Para o grão, escolha áreas lisas com `--grao` e, se necessário, `--grao-b`. A medição das regiões depende dos quadros visitados. O MCP também expõe os resultados de variação temporal, tremor de alpha e alinhamento com as referências de primeiro e último quadro.

## Exercício de QC

A **fila de shots** lê um `indice.json` preparado. A folha do **F6** mostra os trechos de um único plano. O **checklist** exporta Markdown e PNG. Para testar os três recursos, use os cinco EXRs de *Tears of Steel*.

1. Use os scripts do [repositório atual](https://github.com/neuralcheckpoint/pulse) junto do aplicativo extraído. Siga a [demonstração com EXRs](../README.pt-BR.md#reproduzir-as-capturas) uma vez. Mantenha os arquivos em `plate-demo`. Use Python 3.12 e FFmpeg com `zscale` e `libx264rgb` no PATH.
2. Na pasta do aplicativo, rode o bloco abaixo. O [queue.py](examples/queue.py) verifica os hashes dos EXRs e cria seis vídeos de exercício sem áudio em 960 × 540, os relatórios locais e o índice. Se a pasta `qc-demo` já existir, ele recusa a gravação. O exercício informa eventos conhecidos e funciona sem o analisador externo `qc_combinado.py`.

```powershell
$player = (Resolve-Path .\Pulse.exe).Path
$script = (Resolve-Path .\docs\examples\queue.py).Path
Push-Location .\plate-demo
try {
    python -B $script
    if ($LASTEXITCODE -ne 0) { throw "queue.py" }
    & $player --relatorio .\qc-demo\indice.json --mudo
} finally { Pop-Location }
```

![Fila de shots, miniatura selecionada e caixas de inspeção](images/queue.png)

3. **↑ / ↓** troca o plano. **← / →** troca o alerta. **PageUp / PageDown** percorre as páginas de miniaturas. Com **Shift**, muda a página de planos. Clique na miniatura ou use **Enter**. A borda externa indica a seleção, a caixa interna marca onde conferir. A versão nova abre pausada à esquerda e a referência à direita. **Esc** volta à fila.
4. Em `03_2a`, confira o chroma nos quadros **3** e **9** e o console no **6**. Em `02_3a`, a mão repete a posição anterior no quadro **2**. Em `04_4b`, abra o quadro **1** para conferir o controle sem alertas.
5. Feche a fila e abra `plate-demo\qc-demo\001\03_2a_v002.mp4` no visor normal. Pressione **0** e aguarde **12/12**. Confira os quadros, marque o problema em **Saturação e spill**, anote os números e clique em **Gravar relatório**.

O índice depende dos caminhos absolutos locais, dos hashes SHA-256 e das pastas numeradas, como `001/combinado.json`. Preserve as duas versões. Se a mídia mudou de lugar ou de conteúdo, gere o lote novamente. Os clipes do exercício usam repetições e trocas de quadro intencionais.

## Interpretar o veredito

![Checklist no quadro 3, com o chroma de volta](images/report.png)

[Relatório do Pulse com o caminho local omitido](examples/review.md) · [Folha de contato](examples/review_folha.png)

Abrir o checklist desativa o modo leve e o modo cinema. O Pulse guarda as decisões por versão. Confira a cobertura do intervalo e reproduza as partes faltantes.

| Resultado | Como interpretar |
|---|---|
| Medidos no play | Leitura, bordas esticadas, quadro preto, salto ou repetição e banding. Confira o primeiro quadro indicado e os vizinhos. |
| Conferidos no olho | Verifique realces, pretos, saturação e spill, grão, máscaras nos canais, referência e reprodução. Marque OK, problema ou não se aplica. Deixe pendente o que ainda não viu. |
| COM PROBLEMAS | Há uma falha sem resolução, mesmo que outros itens estejam pendentes. |
| INCOMPLETO | Restam itens pendentes e nenhuma falha aberta. |
| APROVADO | Não restam problemas nem pendências. Confira as exceções aceitas antes de entregar. |

No exercício, a verificação temporal sinalizou **cinco quadros**, com a primeira repetição no **2**. Mantivemos o plate parado em parte do vídeo. As **três miniaturas** da fila mostram as substituições que programamos. A marca de spill vem da conferência visual.

Em EXR, o checklist também verifica NaN, infinito, negativos, valores acima de 30, limites da imagem e premultiplicação. Confira a especificação do plano antes de aceitar uma exceção. Se houver uma caixa de pedido, a medição fora da área tem cobertura própria.

**Gravar relatório** normalmente salva o Markdown em `%TEMP%\rolo_qc` e inclui um link para `_folha.png` com até 12 amostras. Confira se o PNG saiu. Copie os dois arquivos juntos para a pasta de revisão antes de exportar novamente. Revise caminhos e notas antes de compartilhar.

## Sessão e feedback

**Ctrl+S** salva uma sessão `.pulse.json` junto à mídia. Abra o JSON para retomar. O Pulse também lê `.rolo.json`. As sessões referenciam a mídia original. Use Ctrl+M para marcar, D para desenhar no quadro e Shift+D para desenhar no intervalo. Ctrl+Z desfaz e Delete limpa traços.

**N** alterna as notas do quadro no `feedback.md` encontrado em `_feedback`. **Shift+A** aprova e **Shift+X** reprova a mídia na linhagem. Esses comandos escrevem no projeto. O veredito é anexado ao `_board.jsonl` e atualiza os nós correspondentes em `_LINHAGEM.json` quando disponíveis. A procura de feedback e linhagem sobe até seis níveis.

**P** mostra metadados de geração disponíveis no PNG ou vídeo. A roda percorre a ficha. **Ctrl+Shift+A** gera um pacote local com JSON, folha do intervalo, recorte 1:1 e máscara se houver traços aplicáveis. Referencia a mídia original. Copia uma mensagem com o caminho, sem enviar arquivos. Para escolher a pasta, defina `PULSE_PACOTES` com um diretório existente. Sem essa variável, o Pulse usa a pasta temporária do Windows.

## EXR e Alembic

Abra um quadro da sequência EXR. A numeração segue os arquivos. PageUp / PageDown troca a camada. Shift+L abre o mixer quando há grupos de luzes. No EXR pausado em vista simples, K alterna o Cryptomatte, clique seleciona, Shift+clique altera a seleção e Shift+K muda o conjunto. A sonda linear lê o quadro A pausado. O cache de prévias de A atende vídeo e EXR. Usa até um quarto da RAM, limitado a 16 GiB e 2.048 quadros. Reduz o uso se houver pressão de memória. F2 limita o cache a 2 GiB e encurta a faixa mantida em memória. O Pulse acompanha a fonte EXR A enquanto o arquivo é atualizado. A recarga foi testada mantendo o mesmo displayWindow.

O visor Alembic lê Ogawa e desenha malhas em arame. C alterna câmeras e órbita. Arraste com o botão esquerdo para girar, com o botão do meio para deslocar e use a roda para aproximar. Shift+soltar adiciona um fundo. A leitura HDF5 e os ajustes avançados de câmera ficam fora desta versão.

## Cor, idioma e reprodução

No menu do botão direito, selecione as faixas, o idioma das barras e da ajuda, o decodificador e o modo leve. Em vídeo SDR compatível, o proxy reduz a resolução durante a reprodução e o quadro volta à resolução original na pausa. Com FFmpeg compatível, a decodificação pode usar D3D11VA e voltar à CPU se necessário. O decodificador de vídeo e o desenho do visor são controles separados.

O mapeamento de tons PQ/HLG começa ligado. Use `--sem-hdr-tm` para desligar e `--hdr-tm` para ligar. O OCIO para vídeo é opcional e tem prioridade quando ativado por `--ocio-video`. Para desativar, use `--sem-ocio-video`. A escolha de idioma também aceita `--pt` e `--en`. Parte dos painéis continua em português.

## Exemplos no PowerShell

Execute na pasta do Pulse, trocando os nomes pelos arquivos reais.

~~~powershell
.\Pulse.exe .\plano_v012.mov --comparar .\plano_v011.mov --modo-comparacao lado-a-lado
.\Pulse.exe --sequencia .\plano02_v003.mp4 .\plano01_v002.mp4
.\Pulse.exe .\plano.1001.exr --quadro 1003 --camada diffuse --sem-ocio --mudo --captura .\previa.png
.\Pulse.exe .\plano.mp4 --in 3 --out 6 --quadro 4 --salvar-sessao .\corte.pulse.json --mudo --captura .\corte.png
.\Pulse.exe --exportar .\plano.mp4 2 5 .\trecho.mp4
.\Pulse.exe .\plano.mov --mudo --medir 4 --porta 0
~~~

**Numeração** — nos vídeos, `--quadro`, `--in` e `--out` começam em 1. Em uma sequência, use o número do arquivo. Somente os dois índices da chamada direta `--exportar` começam em 0 e incluem as duas pontas. O exemplo exporta quatro quadros.

A comparação aceita `cortina`, `lado-a-lado`, `diferenca` e `so-b`. Para áudio, use `--faixa-audio 0`. Para legendas, use `--legenda caminho.srt`, `--legenda off` ou `--faixa-legenda 0`. Para cor, há `--ocio`, `--entrada`, `--display`, `--view`, `--look`, `--exposicao` e `--sem-ocio`.

## Componentes e limites

- A estação de prova tem Python 3.12 no PATH. EXR usa OpenEXR e NumPy. A transformação OCIO requer PyOpenColorIO. O leitor admite `PULSE_PYTHON` para o intérprete de OCIO e procura também uma instalação compatível do Nuke. Uma configuração explícita inválida devolve erro.
- As preferências ficam em `%LOCALAPPDATA%\Pulse\prefs.json`. Para separar perfis, defina `PULSE_PREFS`. Para desativar preferências e comunicação externa do player, passe `--porta 0` sozinho como opção de comunicação.
- MCP usa Python. Para stdio oculto, execute `Pulse.exe --mcp --sem-janela --mudo`. Consulte `tools/list` para os 32 comandos. Em EXR, `ler_pixel` inclui valores lineares e AOVs. O comando `baixar` exige solicitação explícita em stdio. Nenhuma porta abre por padrão. A opção explícita `--porta N` atende em loopback, sem autenticação de outros processos locais. A porta 47110 é reservada. Use apenas em ambiente local de confiança.
- A fila visual abre relatórios JSON de lotes existentes. Para gerar novos lotes, é necessário o gerador externo `qc_combinado.py`, que não acompanha o Pulse.
- Consulte o [guia de instalação e compilação](../README.pt-BR.md).

## Automação

Consulte `tools/list` para ver os argumentos. Após abrir a mídia, peça `estado`, navegue com `ir_para_quadro` e consulte `ler_pixel` para ler a imagem. Use `key` para o tremor do alpha semitransparente e `fervura` para a mudança de textura e forma com compensação de câmera.

| Grupo | Comandos |
|---|---|
| Playback / Reprodução | `estado`, `abrir`, `ir_para_quadro`, `tocar`, `vista`, `capturar`, `ler_pixel` |
| A/B | `comparar`, `sequencia`, `takes`, `versao`, `framestore`, `contra`, `diferenca` |
| EXR / 3D | `luzes`, `cripto`, `alembic` |
| QC | `revisao`, `key`, `fervura`, `qc`, `folha`, `refazer`, `checklist` |
| Project / Projeto | `ficha`, `exportar`, `notas`, `pacote_agente`, `veredito`, `sessao`, `anotacoes`, `baixar` |

## Solução de problemas

| Sintoma | O que verificar |
|---|---|
| Fila vazia ou falha de validação | Abra `indice.json`. Verifique os caminhos absolutos e restaure os arquivos originais do lote. |
| Checklist incompleto | Confira o intervalo medido, as decisões visuais pendentes e a cobertura da caixa do pedido. |
| Markdown sem miniaturas | Procure o PNG ao lado do arquivo. Exporte de novo com os quadros legíveis e em uma pasta gravável. |
| Cores diferentes | Compare entrada, view, look, exposição e HDR. Leia os valores lineares e teste o OCIO exato. |

*Tears of Steel* © 2012 Blender Foundation · [mango.blender.org](https://mango.blender.org/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) · [Xiph.org](https://media.xiph.org/tearsofsteel/README.txt). As imagens mostram prévias do visor, comparações e uma montagem de exercício com quadros repetidos e substituídos.
