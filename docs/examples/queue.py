"""Build a local Pulse training queue. Run from plate-demo after docs/demo.ps1.

Tears of Steel © Blender Foundation | mango.blender.org | CC BY 3.0
https://creativecommons.org/licenses/by/3.0/
The clips are short holds and deliberate substitutions, not the original edit.
This fixture supplies known events. It does not detect or certify defects.
"""
import hashlib
import json
from pathlib import Path
import subprocess

root = Path.cwd() / "qc-demo"
files = [
    ("04_4b_comp_0139.exr", "7c87181536c6e005fd10293613b9cdda33d57b0e25ab336445151f5504e1e501"),
    ("03_2a_plate_0200.exr", "2adb489a4a96f4c6f6dfc7929d03764f05f5f74b073654c9061d0db03b252bd3"),
    ("03_2a_clean_0200.exr", "5b6541f5c60c3200d4f221d27a0ac42b8924936afd043b84210e33ac5ca47372"),
    ("02_3a_A_0130.exr", "e642d138466d0856346ee4aa38dacba8ac0cf7b2fedab20177a550f12e9a8810"),
    ("02_3a_B_0131.exr", "9f5398118116325eba2f37d5c46c26be9ee2d9883f9041e66a88fe7c43491b33"),
]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)


def preview(path):
    # A display proxy for the exercise, not a linear QC measurement.
    data = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-frames:v", "1",
        "-vf", "scale=960:540:force_original_aspect_ratio=decrease:flags=area,"
        "pad=960:540:(ow-iw)/2:(oh-ih)/2,format=gbrpf32le,"
        "zscale=tin=linear:t=iec61966-2-1,format=rgb24",
        "-f", "rawvideo", "pipe:1",
    ])
    if len(data) != 960 * 540 * 3:
        raise ValueError(path)
    return data


def encode(path, frames):
    subprocess.run([
        "ffmpeg", "-v", "error", "-n", "-f", "rawvideo", "-s", "960x540",
        "-pix_fmt", "rgb24", "-r", "24", "-i", "pipe:0", "-an",
        "-c:v", "libx264rgb", "-crf", "0", "-preset", "fast", str(path),
    ], input=b"".join(frames), check=True)


def pair(number, name, reference, replacements):
    folder = root / f"{number:03d}"
    folder.mkdir()
    a, b = folder / (name + "_v002.mp4"), folder / (name + "_v001.mp4")
    frames = reference.copy()
    events = []
    for ordinal, frame, box in replacements:
        frames[ordinal - 1] = frame
        events.append({"pico": {"quadro": ordinal - 1, "xywh": box}})
    encode(a, frames)
    encode(b, reference)
    hashes = {"nova": digest(a), "aprovada": digest(b)}
    save(folder / "combinado.json", {
        "versao": 1, "video": {"resolucao_wh": [960, 540], "quadros": len(frames)},
        "eventos": events, "entradas": {
            "plate": {"caminho": str(b), "sha256": hashes["aprovada"]},
            "comp": {"caminho": str(a), "sha256": hashes["nova"]},
        },
    })
    return dict(item=number, shot=name, nova=str(a), aprovada=str(b), status="ok",
                sha256=hashes, quadros=len(frames), alertas=[r[0] for r in replacements])


if __name__ == "__main__":
    for filename, expected in files:
        if digest(Path(filename)) != expected:
            raise ValueError(f"Unexpected EXR: {filename}")
    eye, raw, clean, hand_a, hand_b = [preview(path) for path, _ in files]
    root.mkdir()
    items = [
        pair(1, "03_2a", [clean] * 12, [
            (3, raw, [250, 40, 390, 175]),
            (6, hand_a, [0, 17, 960, 506]),
            (9, raw, [668, 36, 150, 280]),
        ]),
        pair(2, "02_3a", [hand_a, hand_b], [(2, hand_a, [480, 170, 315, 315])]),
        pair(3, "04_4b", [eye], []),
    ]
    save(root / "indice.json", {"versao": 1, "itens": items})
    print(root / "indice.json")
