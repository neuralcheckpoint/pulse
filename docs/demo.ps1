#requires -Version 7.0
# Tears of Steel (CC) Blender Foundation | mango.blender.org
# CC BY 3.0 https://creativecommons.org/licenses/by/3.0/
# Downloads five EXRs from Xiph.org (~204 MB). Run in an empty directory.
param([string]$Player = (Join-Path $PSScriptRoot '../Pulse.exe'))
$ErrorActionPreference = 'Stop'
$Player = (Resolve-Path -LiteralPath $Player).Path
if (Get-ChildItem -Force) { throw 'Run in an empty directory.' }
$ProgressPreference = 'SilentlyContinue'
$base = 'https://media.xiph.org/tearsofsteel/tearsofsteel-'
function Get-Plate($file, $source, $sha) {
    Write-Host "Downloading $file"
    Invoke-WebRequest -Uri ($base + $source) -OutFile $file -TimeoutSec 180
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $sha) {
        throw "Unexpected SHA-256 for $file"
    }
}
Get-Plate '04_4b_comp_0139.exr' 'frames-exr/04_4b/final/04_4b_000139.exr' '7c87181536c6e005fd10293613b9cdda33d57b0e25ab336445151f5504e1e501'
Get-Plate '03_2a_plate_0200.exr' 'footage-exr/03_2a/linear/03_2a_00200.exr' '2adb489a4a96f4c6f6dfc7929d03764f05f5f74b073654c9061d0db03b252bd3'
Get-Plate '03_2a_clean_0200.exr' 'cleaned-exr/03_2a/linear/03_2a_0200.exr' '5b6541f5c60c3200d4f221d27a0ac42b8924936afd043b84210e33ac5ca47372'
Get-Plate '02_3a_A_0130.exr' 'footage-exr/02_3a/linear/02_3a_00130.exr' 'e642d138466d0856346ee4aa38dacba8ac0cf7b2fedab20177a550f12e9a8810'
Get-Plate '02_3a_B_0131.exr' 'footage-exr/02_3a/linear/02_3a_00131.exr' '9f5398118116325eba2f37d5c46c26be9ee2d9883f9041e66a88fe7c43491b33'

function Save-View($name, $first, $second) {
    $options = @($first, '--en', '--mudo', '--porta', '0', '--sem-ocio', '--captura', "$name.png")
    if ($second) { $options += @('--comparar', $second, '--modo-comparacao', $name) }
    else { $options += '--scopes' }
    & $Player @options | Out-Null
    if ($LASTEXITCODE -or !(Test-Path "$name.png")) { throw "Capture failed for $name" }
}
Save-View 'scopes' '04_4b_comp_0139.exr'
Save-View 'cortina' '03_2a_plate_0200.exr' '03_2a_clean_0200.exr'
Save-View 'diferenca' '02_3a_A_0130.exr' '02_3a_B_0131.exr'
