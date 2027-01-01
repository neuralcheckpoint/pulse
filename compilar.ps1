# Execute em um processo PowerShell separado para isolar PATH e cache.
$ErrorActionPreference = 'Stop'
$work = if ($env:PULSE_TOOLCHAIN) { (Resolve-Path $env:PULSE_TOOLCHAIN).Path } else { (Resolve-Path "$PSScriptRoot/../toolchain").Path }
$build = if ($env:PULSE_BUILD_DIR) { $env:PULSE_BUILD_DIR } else { "$work/build-pulse" }
$bin = Join-Path $build ("Pulse-"+[guid]::NewGuid().ToString("N")+".exe")
New-Item -ItemType Directory -Force -Path $build | Out-Null
# O Blood exige cache fora do repositório de fontes. Isole o build do Git pai.
$src = Join-Path $build ([guid]::NewGuid().ToString('N'))
git init --quiet "$src"
if ($LASTEXITCODE) {exit 1}
Copy-Item -Path "$PSScriptRoot/*.blood","$PSScriptRoot/*.cpp","$PSScriptRoot/*.hlsl","$PSScriptRoot/compilar_shader.py" -Destination $src
$python = (Get-Command python.exe).Source
$env:BLOOD_CACHE_DIR="$build/cache"
$env:Path="$work/llvm/bin;$env:WINDIR/System32;$env:WINDIR"
$env:BLOOD_CC="$work/llvm/bin/clang.exe"
$env:TEMP=$env:TMP=$build
Set-Location $src
& $python -B -X utf8 compilar_shader.py
if ($LASTEXITCODE) {exit $LASTEXITCODE}
New-Item -ItemType Directory -Path vendor | Out-Null
& $env:BLOOD_CC -O3 -std=c++17 -fno-exceptions -fno-rtti -fno-stack-protector -c gpu.cpp -o gpu.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $env:BLOOD_CC -O3 -std=c++17 -fno-exceptions -fno-rtti -fno-stack-protector -c audio_pcm.cpp -o audio_pcm.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $env:BLOOD_CC -O3 -std=c++17 -fno-exceptions -fno-rtti -fno-stack-protector -c prefetch.cpp -o prefetch.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& "$work/llvm/bin/llvm-ar.exe" rcs vendor/pulsegpu.lib gpu.obj audio_pcm.obj prefetch.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $env:BLOOD_CC -O3 -std=c++17 -fno-exceptions -fno-rtti -fno-stack-protector -c exr_pack.cpp -o exr_pack.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& "$work/llvm/bin/lld-link.exe" /dll /noentry /nodefaultlib /timestamp:0 exr_pack.obj /out:exr_pack.dll
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $env:BLOOD_CC -O3 -std=c++17 -fno-exceptions -fno-rtti -fno-stack-protector -c lut.cpp -o lut.obj
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $env:BLOOD_CC -fuse-ld=lld -nostdlib -shared lut.obj -lkernel32 "-Wl,/noentry" "-Wl,/nodefaultlib" "-Wl,/timestamp:0" -o lut.dll
if ($LASTEXITCODE) {exit $LASTEXITCODE}
$b = "$work/sdk/bin/blood.exe"
foreach ($passo in 'test','check','lint') {
    & $b $passo
    if ($LASTEXITCODE) {exit $LASTEXITCODE}
}
& $b lint --dead
if ($LASTEXITCODE) {exit $LASTEXITCODE}
& $b build -o "$bin"
if ($LASTEXITCODE) {exit $LASTEXITCODE}
foreach ($f in Get-ChildItem -Path "$PSScriptRoot/*.blood","$PSScriptRoot/*.cpp","$PSScriptRoot/*.hlsl","$PSScriptRoot/compilar_shader.py") {
    if ((Get-FileHash $f.FullName).Hash -ne (Get-FileHash (Join-Path $src $f.Name)).Hash) {
        throw "O fonte mudou durante o build. Compile de novo."
    }
}
$destino = Join-Path $PSScriptRoot 'Pulse.exe'
Copy-Item -LiteralPath "$src/lut.dll" -Destination "$PSScriptRoot/lut.dll"
Copy-Item -LiteralPath "$src/exr_pack.dll" -Destination "$PSScriptRoot/exr_pack.dll"
Copy-Item -LiteralPath $bin -Destination $destino
$entradas = Get-ChildItem -LiteralPath $PSScriptRoot -File | Where-Object {
    $_.Extension -in '.hlsl','.cpp','.dll','.blood','.py','.ps1' -or $_.Name -eq 'Pulse.exe'
} | Sort-Object -Property Name -CaseSensitive | ForEach-Object {
    (Get-FileHash -LiteralPath $_.FullName).Hash.ToLowerInvariant() + '  ' + $_.Name
}
[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'MANIFESTO.sha256'),($entradas -join "`n")+"`n",[Text.UTF8Encoding]::new($false))
Get-FileHash -LiteralPath $destino

