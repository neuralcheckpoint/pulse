# Pulse 5.1 · Windows x64 user manual

[Home and installation](../README.md) · [Português](guia.md) · [QC exercise](#qc-exercise) · [Reports](#reading-the-verdict) · [Command line](#command-line) · [Automation](#automation)

## Set up a review

Extract the complete Windows ZIP. Keep the Python scripts and both DLLs with `Pulse.exe`. Start `.\Pulse.exe --en`. **F1** shows context-sensitive shortcuts. Right-click or use **Shift+F10** for the viewer menu. The viewer menu switches between English and Portuguese. Saved notes and media names stay in their original language.

- **Video and audio** need FFmpeg and ffprobe. Use the viewer's Dependencies menu or put them on PATH or next to the player. Reopen the clip after installing. Supported video extensions include MOV, MP4, MKV, WebM, AVI, MXF and M4V. Available codecs depend on FFmpeg.
- **EXR** uses Python 3.12 with NumPy and OpenEXR. For OCIO install the `opencolorio` package or use Dependencies. `PULSE_PYTHON` selects the OCIO interpreter. Pulse also looks for a compatible Nuke installation. An invalid explicit color configuration produces an error.
- **Settings** live in `%LOCALAPPDATA%\Pulse\prefs.json`. Set `PULSE_PREFS` to a separate profile path to isolate tests. The normal window geometry, decoder and validated color choices persist. Use `--porta 0` as the only communication option for a session without preferences or an external control port.

## Playback and inspection

Drop a video or one numbered EXR into the viewer. Set a short range around the issue, play it at speed, then pause and step across the suspect frames. A frame skipped by the viewer under load can still exist in the source.

| Action | Control |
|---|---|
| Play / pause, step one or ten frames | **Space**, **← / →**, **Shift+← / →** |
| Mark in / out, jump to range endpoints | **I / O**, **Home / End** |
| Adjust speed, mute, volume | **[ / ]**, **M**, wheel over volume |
| Toggle frames and time, enter a frame number | Click or double-click the counter |
| Previous / next video in the folder | **Shift+PageUp / PageDown** |
| Pan, zoom at pointer, fit, cinema view | Drag, wheel, **F**, **Tab** |
| Aspect guides, safe area | **Q**, **Shift+Q** |
| Inspect channels and luminance, exposure | **R G B A L**, **+ / −** |
| Scopes, lightweight mode, statistics | **W**, **F2**, **F3** |
| Copy frame, save PNG, export range | **Ctrl+C**, **Ctrl+Shift+S**, **E** |

![RGB scopes next to the eye composite](images/scopes.png)

The number keys select **1** shadows, **2** highlights, **3** saturation, **4** seams, **5** temporal view, **6** values, **7** stops, **8** key and **9** key color. Use **0** for the checklist. Look at channels individually when checking edge contamination. For highlights above display white, lower exposure and check linear EXR values.

### Audio, subtitles and export

The viewer menu selects tracks. FFmpeg decodes stereo at 48 kHz. The Windows audio output clock guides frame selection. If the output fails, Pulse attempts ffplay and its own playback clock. **Y** toggles subtitles from an adjacent SRT or ASS file or an embedded text track. **E** writes the range as H.264 MP4 next to the source, with the range in its name. The viewer bars are excluded. An existing destination is preserved.

## Compare versions and takes

![Camera and cleaned plate in wipe mode](images/cortina.png)

- **A/B**. Shift-drop B over A. **C** toggles comparison. **Shift+C** cycles wipe, side by side, difference ×8 and B only. Pause with equal image dimensions for difference. It compares RGB display previews. Check the linear probe before drawing conclusions about EXR precision.
- **Versions**. **V** switches version, **Shift+V** compares against the previous one and **Alt+↑ / ↓** steps between versions. Store frames in slots with **Ctrl+1…4**, compare them with **Alt+1…4** and clear all slots from Frame Store.
- **First and last**. Ctrl-drop up to two reference PNGs. **U** toggles the overlay. **Shift+U** switches between opacity and wipe. Point to a trackable detail and press **H** to stabilize the view by translation. EXR tracking uses image planes. Check nearby frames for drift.
- **Take grid**. Drop two to eight videos. **T** toggles the grid. Select a cell and press **S** to toggle its entry in `_FAVORITOS.txt`. A supplies timing and audio. **X moves the selected file** to the shot's existing `90_DESCARTE` folder. There is no automatic undo. Pulse refuses the move if the folder is missing.
- **Shot sequence**. Alt-drop to assemble shots by name using the latest version found for each. **Ctrl+← / →** changes shot. Background analysis compares exposure, color and grain across cuts.

![Motion between two console frames in difference mode](images/diferenca.png)

## Review one shot

1. Set **I/O**. Use **F4** to find changes against B or the previous version. A change can be intentional.
2. **F5** groups QC alerts. **Shift+F5** limits the selection to severe alerts. **F6** opens thumbnails of ranges in the current review. Pick one to loop. **J / Shift+J** moves forward or back. **Esc** closes the sheet, then the review.
3. **Ctrl+drag** a box around the requested change. **Alt+drag** selects a smooth grain sample. Click with the same modifier to clear it. For a scripted comparison, `--mexeu 0.1,0.2,0.4,0.3` means x, y, width, height as fractions from the top left. Use `--grao` and `--grao-b` for the two samples. Coverage depends on frames visited.
4. Press **0** to open the version checklist. This exits lightweight and cinema modes. Wait for coverage and play any missing ranges. Separately assess highlights, blacks, spill, grain, channel masks, reference match and motion.

The nearest `rolo_entrega.json` in the media folder or its ancestors supplies optional delivery checks. Fields include `resolucao` (width and height), `fps`, `codec`, `bits` (minimum), `primeiro_quadro` and `nome_com_versao`. The bit-depth rule is skipped when unavailable for EXR.

![Four review ranges on the contact sheet, including frames 11 and 12 grouped together](images/ranges-en.png)

In the exercise below, the five flagged frames form **four ranges**. Frames 11 and 12 are adjacent, so they share one thumbnail.

## QC exercise

The **batch queue** opens a prepared `indice.json`. **F6** reviews ranges within one shot. The **checklist** exports a separate Markdown report and PNG. Use the following exercise to see all three.

1. Extract the complete Pulse 5.1 release. Follow [the EXR demo](../README.md#reproduce-the-screenshots) once. Keep the five EXRs in `plate-demo`. Use Python 3.12 and FFmpeg with `zscale` and `libx264rgb` on PATH.
2. From the application folder run the following. [queue.py](examples/queue.py) checks the EXR hashes and creates six silent 960 × 540 training proxies, local reports and a new `qc-demo` folder. It refuses an existing output folder. It inserts known events, so this exercise does not require the external `qc_combinado.py` batch scanner.

```powershell
$player = (Resolve-Path .\Pulse.exe).Path
$script = (Resolve-Path .\docs\examples\queue.py).Path
Push-Location .\plate-demo
try {
    python -B $script
    if ($LASTEXITCODE -ne 0) { throw "queue.py" }
    & $player --en --relatorio .\qc-demo\indice.json --mudo
} finally { Pop-Location }
```

![Shot list, selected peak and amber regions](images/queue-en.png)

3. Use **↑ / ↓** for shots, **← / →** for peaks, **PageUp / PageDown** for thumbnail pages and **Shift+PageUp / PageDown** for shot pages. Click a thumbnail or press **Enter**. The outer border indicates selection. The inner box marks the region to check. Pulse opens paused with new on the left and reference on the right. **Esc** returns.
![The selected frame opens in a wipe with English navigation hints](images/ab-en.png)

4. On `03_2a`, inspect frames **3** and **9** for the green background and **6** for a one-frame cut to a different shot. On `02_3a`, the hand repeats at **2**. `04_4b` is the matching control. Open frame **1** even when no alerts are listed.
5. Close the queue. Drop `plate-demo\qc-demo\001\03_2a_v002.mp4` into the normal viewer. Press **0**, wait for **12/12**, review the suspect frames and flag **Saturation and spill**. Add a note with the three frame numbers. Select **Save report**.

The queue uses local absolute paths, SHA-256 hashes and numbered folders such as `001/combinado.json`. Keep both versions and the index together. If a file moved or changed, regenerate the batch. Do not edit the hashes to silence a mismatch. The example deliberately holds and replaces frames from the open plates.

## Reading the verdict

![Checklist on frame 3, showing the returned green screen](images/report-en.png)

[Original Pulse report with local path removed](examples/review-en.md) · [Contact sheet](examples/review-en_folha.png)

| English label | Meaning |
|---|---|
| Checked during playback | Checks measured over the chosen range. They include readability, stretched edges, black, skipped or repeated frames and banding. |
| Visual checks | Visual review. Mark OK, a problem or N/A. Leave unreviewed checks pending. |
| ISSUES FOUND | At least one unresolved problem. A pending check does not override a failure. |
| INCOMPLETE | No unresolved failure, but at least one item is pending. |
| APPROVED | No remaining problems or pending checks. Review exceptions before delivery. |

The training clip contains repeated holds. The combined temporal row reports **five flagged frames**, first at **2**. The **three queue peaks** are authored substitutions. The spill failure is a visual decision. These counts answer different questions.

EXR checks also cover NaN and infinity, negative values, values above 30, bounds and premultiplication. Check the shot specification before accepting an exception. The requested-change box adds an outside-region check with separate coverage.

**Save report** normally writes Markdown under `%TEMP%\rolo_qc` and links a sibling `_folha.png` with up to 12 samples. Check that the PNG was created. Keep both files together and copy them out of the temporary folder before another export. Review source paths and notes before sharing.

## Sessions, annotations and handoff

- **Ctrl+S** saves a `.pulse.json` beside the media. Reopen it to resume. Pulse also reads `.rolo.json`. Sessions reference media in place. Keep the source files available.
- **Ctrl+M** adds a marker. Hover for text and click to pause on that frame. **D** draws on the current frame and **Shift+D** draws over the range. **Ctrl+Z** prioritizes range strokes while that pen is active. **Delete** clears strokes. Export notes and annotated frames from Session.
- **N** toggles frame notes from `_feedback/feedback.md`. **P** opens available generation metadata for video or PNG. Scroll to read it. Pulse searches up to six levels for feedback and lineage.
- **Shift+A** approves and **Shift+X** rejects in project lineage. Both write to the project. Pulse appends to `_board.jsonl` and updates matching nodes in `_LINHAGEM.json` where available. Saving a checklist is a separate action.
- **Ctrl+Shift+A** creates a local package with JSON, range sheet, 1:1 crop and a mask when applicable. The package refers to the original and copies a path message to the clipboard. It sends nothing. Use an existing folder in `PULSE_PACOTES` or find the package in Windows temp. The package menu includes edge, region and flicker requests.

## EXR, color and Alembic

Open one numbered EXR. **PageUp / PageDown** changes layers. **Shift+L** opens the light mixer when groups exist. In paused single view, **K** toggles Cryptomatte, click selects, Shift-click modifies the selection and **Shift+K** changes sets. Probe source A while paused. On a render rewrite, wait until the frame is complete and retry any unavailable reads. Reload was tested with a consistent `displayWindow`.

The Color and Exposure menu selects OCIO configuration, input, display, view and look, or resets defaults. PQ/HLG tone mapping starts on. Use `--sem-hdr-tm` or `--hdr-tm` to change it. Video OCIO takes priority when enabled by `--ocio-video`. Disable with `--sem-ocio-video`.

The accelerated EXR display uses an approximate 129³ OCIO LUT for compatible full-window contiguous HALF RGB without light mixing. FLOAT, incompatible crops and mixes use CPU color processing. For critical saturated colors, set `$env:PULSE_OCIO_EXATO = '1'` before launch. Restore the default with `Remove-Item Env:PULSE_OCIO_EXATO`. Measurements and export do not sample the display LUT.

The Alembic viewer reads Ogawa wireframes. **C** switches cameras and orbit. Left-drag rotates, middle-drag pans and the wheel zooms. Shift-drop adds a background. HDF5 and advanced camera adjustment are unsupported.

## Performance and analysis coverage

- **F3** indicates D3D11 on accelerated frames. Rendering and decoding are separate. Select the decoder from the menu. Compatible FFmpeg builds can use D3D11VA and fall back to CPU. Set `PULSE_RENDER` to `cpu` or `gpu` for a renderer preference. Remove that environment variable for automatic selection. UI panels and some diagnostics use CPU. Hidden captures normally start on CPU.
- Under heavy 4K load, audio can continue as display frames drop. Pause for frame-accurate inspection. Try **F2** or SDR playback proxy and compare **F3** statistics. The proxy returns to original resolution on pause. A and B can prefetch 2–10 full-resolution SDR frames each in addition to preview cache and decode processes.
- A's preview cache is bounded by a quarter of RAM, 16 GiB and 2,048 frames. It shrinks under pressure. F2 caps it at 2 GiB. Large EXR previews beyond cache use a sliding window up to three seconds and 2 GiB. A first seek on variable frame rate footage may wait for indexing. Two FFmpeg processes can briefly overlap when preparing a full-clip loop on eligible long constant-rate SDR MP4/MOV files.
- For video, QC can cover consecutive pairs skipped onscreen up to 50,000 pairs. EXR temporal curves can continue after general QC finishes. The temporal grid uses 16 bits. Grain, region comparisons, alpha jitter, temporal change, tracking and first/last comparisons use EXR planes. For mixed EXR/video grain checks, pause or request QC through MCP.
- To measure muted playback, set `$env:PULSE_METRICAS = '1'` and run `.\Pulse.exe .\shot.mp4 --medir 60 --mudo --porta 0`. `acelerados` counts D3D11 presentations. `intervalos_us` uses microseconds. This benchmark disables background QC and cannot establish full-load performance.

## Command line

Run from the application directory with your own paths.

~~~powershell
.\Pulse.exe .\shot_v012.mov --comparar .\shot_v011.mov --modo-comparacao lado-a-lado
.\Pulse.exe --sequencia .\shot02_v003.mp4 .\shot01_v002.mp4
.\Pulse.exe .\shot.1001.exr --quadro 1003 --camada diffuse --sem-ocio --mudo --captura .\preview.png
.\Pulse.exe .\shot.mp4 --in 3 --out 6 --quadro 4 --salvar-sessao .\range.pulse.json --mudo --captura .\range.png
.\Pulse.exe --exportar .\shot.mp4 2 5 .\clip.mp4
.\Pulse.exe .\shot.mov --mudo --medir 4 --porta 0
~~~

Video frame numbers for `--quadro`, `--in` and `--out` start at 1. EXR sequences use file numbers. Direct `--exportar` uses zero-based inclusive endpoints, so 2 through 5 exports four frames.

Comparison modes are `cortina`, `lado-a-lado`, `diferenca` and `so-b`. Select tracks with `--faixa-audio 0`, `--faixa-legenda 0` or `--legenda file.srt`. Use `--legenda off` to disable. Color options include `--ocio`, `--entrada`, `--display`, `--view`, `--look`, `--exposicao` and `--sem-ocio`.

## Automation

Use `.\Pulse.exe --mcp --sem-janela --mudo` for local stdio with Python. Query `tools/list` for argument schemas. For a read-only inspection after opening a file, request `estado`, seek with `ir_para_quadro`, then call `ler_pixel`. EXR results include linear values and AOVs. Use `key` for semitransparent alpha jitter and `fervura` for motion-compensated texture and shape changes.

| Group | Tool names |
|---|---|
| Playback / Reprodução | `estado`, `abrir`, `ir_para_quadro`, `tocar`, `vista`, `capturar`, `ler_pixel` |
| A/B | `comparar`, `sequencia`, `takes`, `versao`, `framestore`, `contra`, `diferenca` |
| EXR / 3D | `luzes`, `cripto`, `alembic` |
| QC | `revisao`, `key`, `fervura`, `qc`, `folha`, `refazer`, `checklist` |
| Project / Projeto | `ficha`, `exportar`, `notas`, `pacote_agente`, `veredito`, `sessao`, `anotacoes`, `baixar` |

`baixar` requires an explicit stdio request. No port opens by default. `--porta N` explicitly enables loopback without authentication between local processes. Use it only on a trusted machine. Port 47110 is reserved.

## Troubleshooting

| Symptom | Next check |
|---|---|
| Empty queue or validation error | Open `indice.json` rather than a shot report. Check absolute paths and restore the original batch files. |
| Checklist stays incomplete | Check range coverage, pending visual decisions and any separate request-region pass. |
| No thumbnails in the exported Markdown | Look for the sibling PNG. Repeat the export with readable source frames and a writable destination. |
| Unexpected color mismatch | Compare input, view, look, exposure and HDR settings. Inspect linear EXR values and try exact OCIO. |

*Tears of Steel* © 2012 Blender Foundation · [mango.blender.org](https://mango.blender.org/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) · [Xiph.org](https://media.xiph.org/tearsofsteel/README.txt). The images show player previews, comparisons and a training edit with held and replaced frames.
