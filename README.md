# Pulse

**English** · [Português (Brasil)](README.pt-BR.md)

Review VFX shots on Windows x64. Play video and OpenEXR sequences, compare versions and attach notes to individual frames. Pulse is the [Rolo](https://github.com/neuralcheckpoint/rolo) player ported to Blood.

[Download for Windows](https://github.com/neuralcheckpoint/pulse/releases/latest) · [English manual](docs/manual.md) · [Manual em português](docs/guia.md) · [Reproduce the screenshots](#reproduce-the-screenshots)

![Pulse displaying a close-up of a mechanical eye in Tears of Steel, with RGB scopes on the right](docs/images/scopes.png)

*Shot `04_4b`, frame 139, from [Tears of Steel](https://mango.blender.org/) by Blender Foundation ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).* Press **W** to bring up the scopes. Look for the thin red peaks in the waveform at the position of the illuminated digits.

## First review

1. Download **Pulse-v5.1.0-windows-x64.zip** from the release and extract the entire **Pulse** folder. Keep the DLLs and scripts next to `Pulse.exe`.
2. For video, use **Dependencies** to install FFmpeg or put `ffmpeg.exe` and `ffprobe.exe` on your PATH. For EXR, use Python 3.12 with `numpy` and `OpenEXR`. OCIO color management also needs `opencolorio`.
3. Start `.\Pulse.exe --en` for English controls. You can also switch languages from the viewer menu. Drop a video or the first EXR onto the window. Press **Space** to play or pause and **←** / **→** to step through frames.
4. Set in and out points with **I** and **O**. Press **Ctrl+S** to save. The `.pulse.json` session references the original media, so keep it in place.

## Compare a camera plate with a cleanup

Hold **Shift** while dropping the second version. **C** toggles comparison. **Shift+C** cycles through wipe, side by side, amplified difference and B only.

![Vertical wipe across a practical set, with the green screen and lighting equipment on the left and the isolated set on the right](docs/images/cortina.png)

In shot `03_2a`, frame 200, the left side shows the camera plate. The right side shows the cleaned foreground against black. Follow the railing across the wipe, then check the gaps between the bars for leftover green. Both source EXRs are 4096 × 2160.

## Check motion between frames

![Eightfold difference between frames 130 and 131 with a bright moving hand over the console](docs/images/diferenca.png)

Pause on two equally sized images and select **Difference ×8**. Here, frames 130 and 131 of `02_3a` show a hand moving over a console. The fingertips stand out. The thinner outlines around the controls show that other pixels changed too. Black means the RGB previews match. For exact EXR values, use the linear pixel probe.

## Explore the QC queue

![Pulse QC queue with three shots and thumbnails for frames 3, 6 and 9 of shot 03_2a](docs/images/queue-en.png)

Select a shot with **↑ / ↓**, pick a thumbnail with **← / →** and press **Enter**. The outer border marks the selection. The amber box inside points to the area to check. Pulse pauses on the frame with the new version on the left and the reference on the right. **Esc** returns to the queue.

| Training shot | What to look for |
|---|---|
| `03_2a` | The green screen returns on frames **3** and **9**. Frame **6** cuts to the console for a single frame. |
| `02_3a` | Frame **2** repeats the first frame. Compare the hand with the reference. |
| `04_4b` | Both clips match. Open frame **1** to check the control. |

We held and substituted frames from *Tears of Steel* for this exercise. The [example generator](docs/examples/queue.py) supplies known alert positions. These are training cases, not defects attributed to the film or results of an automatic batch scan.

<details>
<summary>See frame 3 against the clean reference</summary>

![New plate on the left and clean reference on the right, with frame 3 flagged](docs/images/ab-en.png)

Use **F7 / F8** to step through flagged frames. **Esc** returns to the shot list.

</details>

## Read a shot report

![Pulse checklist showing 12 of 12 frames measured, a failed temporal check and a manual spill flag](docs/images/report-en.png)

Open `03_2a_v002.mp4` on its own and press **0**. In this run Pulse measured **12/12 frames**. Its temporal check flagged five frames, starting with a repeat at frame 2. The held frames explain those alerts. We marked saturation and spill manually. The queue's three thumbnails identify the deliberately substituted frames.

<details>
<summary>Read the report summary and inspect the contact sheet</summary>

**03_2a_v002 · Issues found** · 960 × 540 · Frames 1–12

| Check | Result |
|---|---|
| Readability, stretched edges, banding | Passed across all 12 frames |
| Black frames, jumps or repeats | Failed on 5 frames. First finding at 2, identical to the previous frame. |
| Saturation and spill | Failed visual check |
| Highlights, blacks, grain, mask channels, reference match and playback | Pending |

**Reviewer note** — Green screen at 3 and 9. Wrong shot at 6. Restore the clean plate.

![Pulse contact sheet in reading order, four frames per row](docs/examples/review-en_folha.png)

</details>

[Open the exported Markdown report](docs/examples/review-en.md) · [Inspect the 12-frame contact sheet](docs/examples/review-en_folha.png) · [Run the exercise](docs/manual.md#qc-exercise)

The checklist and report follow the viewer language. The [English manual](docs/manual.md#reading-the-verdict) explains the other statuses and how to export the pair.

## From a QC alert to a report

| Task | Shortcut | Result |
|---|---|---|
| Find revisions | **F4** | Lists ranges that changed against the reference. |
| Filter QC alerts | **F5** or **Shift+F5** | Groups alerts or shows only severe ones. |
| Inspect a range | **F6**, then **J** or **Shift+J** | Opens thumbnails and steps through ranges. |
| Annotate | **D** or **Shift+D** | Draws on a frame or across a range. |
| Save a report | **0** → **Save report** | Writes a Markdown checklist and a PNG contact sheet. |

QC runs in the background. Check the analyzed frame count before signing off. With two 4K streams, scopes, stabilization and QC active, the viewer may skip frames while audio continues. **F3** shows playback statistics. **F2** toggles lightweight mode.

The visual queue reads existing JSON reports. Creating new batches with `lote.py` requires an external script, `qc_combinado.py`, which is not included. The player's built-in QC works independently.

## Reproduce the screenshots

*Tears of Steel* © 2012 Blender Foundation · [mango.blender.org](https://mango.blender.org/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) · [Xiph.org](https://media.xiph.org/tearsofsteel/README.txt)

Pulse displays the EXRs as sRGB previews with OCIO disabled. The screenshots show the player UI, a wipe and an amplified difference. [The demo script](docs/demo.ps1) downloads five EXRs from [the Xiph archive](https://media.xiph.org/tearsofsteel/) (about 204 MB), verifies their SHA-256 hashes and captures three PNGs. The EXRs stay on your machine.

Use PowerShell 7 with the EXR dependencies above. Run the following from the extracted Pulse 5.1 folder. Both demo scripts are included.

```powershell
$player = (Resolve-Path .\Pulse.exe).Path
$demo = (Resolve-Path .\docs\demo.ps1).Path
New-Item -ItemType Directory .\plate-demo -ErrorAction Stop
Push-Location .\plate-demo
try { & $demo -Player $player } finally { Pop-Location }
```

## Build from source

On Windows x64, install PowerShell 7, Git, Python, the Windows SDK and Visual Studio C++ build tools. The tested toolchain uses Blood SDK v0.0.25 and LLVM with Clang, LLD and llvm-ar. Set `PULSE_TOOLCHAIN` to a directory outside the clone containing `sdk\bin\blood.exe` and `llvm\bin\clang.exe`.

```powershell
$env:PULSE_TOOLCHAIN = 'D:\toolchain'
pwsh -NoProfile -File .\compilar.ps1
```

The script compiles shaders and native libraries, runs Blood tests, check and lint, and writes `Pulse.exe`, two DLLs and `MANIFESTO.sha256` to the repository root. Install dependencies separately.

| Area | Entry points |
|---|---|
| UI and playback | [janela.blood](janela.blood), [transporte.blood](transporte.blood), [video.blood](video.blood) |
| Audio, prefetch and GPU | [audio_pcm.cpp](audio_pcm.cpp), [prefetch.cpp](prefetch.cpp), [gpu.hlsl](gpu.hlsl) |
| EXR and analysis | [exr.py](exr.py), [analises.blood](analises.blood), [revisao.blood](revisao.blood) |
| Local automation | [pulse_mcp.py](pulse_mcp.py), [Automation guide](docs/manual.md#automation) |
