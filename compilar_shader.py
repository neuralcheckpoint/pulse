"""Compile the display shader once during packaging, with the Windows system DLL."""
import ctypes as c
from pathlib import Path

def blob(ptr):
    vmt = c.cast(ptr, c.POINTER(c.POINTER(c.c_void_p)))[0]
    def method(index, result):
        return c.WINFUNCTYPE(result, c.c_void_p)(vmt[index])(ptr)
    try:
        return c.string_at(method(3, c.c_void_p), method(4, c.c_size_t))
    finally:
        method(2, c.c_ulong)

def main(name):
    compile_shader = c.WinDLL("d3dcompiler_47.dll", winmode=0x800).D3DCompile
    compile_shader.restype = c.c_long
    compile_shader.argtypes = (c.c_void_p,c.c_size_t,c.c_char_p,c.c_void_p,c.c_void_p,
        c.c_char_p,c.c_char_p,c.c_uint,c.c_uint,c.POINTER(c.c_void_p),c.POINTER(c.c_void_p))
    src = Path(name + ".hlsl").read_bytes()
    code, messages = c.c_void_p(), c.c_void_p()
    hr = compile_shader(src,len(src),b"pulse_gpu",None,None,b"main",b"cs_5_0",
                        (1 << 11) | (1 << 15),0,c.byref(code),c.byref(messages))
    if messages:
        print(blob(messages).decode("utf8","replace"))
    if hr < 0 or not code:
        raise RuntimeError(f"D3DCompile {hr:#x}")
    raw = blob(code)
    assert raw.startswith(b"DXBC")
    lines = [",".join(map(str,raw[i:i+24])) for i in range(0,len(raw),24)]
    Path(name + ".inc").write_text("alignas(4) static constexpr unsigned char shader_bytes[] = {\n" +
        ",\n".join(lines) + "\n};\n",encoding="ascii")

if __name__ == "__main__":
    main("gpu")
    main("lut")

