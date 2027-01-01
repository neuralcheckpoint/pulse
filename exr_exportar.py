"""Pipe display-colored frames from the existing EXR decoder into FFmpeg."""

import subprocess
import sys

import exr
from dependencias import ffmpeg_programa


def main(args):
    manifest, layer, stops, width, height = args[:5]
    color = args[5:11]
    opcoes = args[11:]
    try:
        import numpy
        import OpenEXR

        exr.OpenEXR = OpenEXR
        exr.np = numpy
        expected = int(width), int(height)
        gain = 2 ** float(stops)
        mix = None
        if opcoes[:1] == ["--mix"]:
            mix = exr.termos(opcoes[1])
            opcoes = opcoes[2:]
        encoder = [ffmpeg_programa("ffmpeg.exe"), *opcoes]
        with open(manifest, encoding="utf-8") as paths, exr.cor(*color) as processor:
            with subprocess.Popen(
                encoder,
                stdin=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as child:
                try:
                    for path in paths:
                        pixels = exr.quadro(path.rstrip("\r\n"), layer, expected, gain, processor, mix)
                        child.stdin.write(memoryview(pixels).cast("B"))
                except BaseException:
                    child.kill()
                    raise
                child.stdin.close()
                return child.wait()
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, ImportError) as error:
        print(str(error), file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
