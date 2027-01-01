# Execute em uma pasta vazia. Nenhuma mídia externa é lida.
$ErrorActionPreference = "Stop"
$player = Join-Path $PSScriptRoot "../Pulse.exe"
if (!(Test-Path $player)) { throw "Extraia o ZIP completo do Pulse ou compile o projeto." }
if (Get-ChildItem -Force) { throw "Use uma pasta vazia para a demonstração." }
function Invoke-DemoFrame {
    & ffmpeg -v error -nostdin -n @args -frames:v 1 $outputFile
    if ($LASTEXITCODE) { throw "O FFmpeg não conseguiu gerar $outputFile" }
}
$outputFile = "Orbits_v01.png"
Invoke-DemoFrame -f lavfi -i "mandelbrot=size=1280x720:start_x=-0.745:start_y=0.113:start_scale=0.035:end_scale=0.035:rate=24"
$outputFile = "Orbits_v02.png"
Invoke-DemoFrame -i Orbits_v01.png -vf "hue=h=95:s=1.5"
$outputFile = "Orbits_v03.png"
Invoke-DemoFrame -i Orbits_v01.png -vf "format=rgb24,drawbox=x=745:y=370:w=100:h=65:color=white@0.10:t=fill"
foreach ($view in "scopes","cortina","diferenca") {
    $params = @("Orbits_v01.png","--mudo","--porta","0","--sem-ocio","--captura","$view.png")
    if ($view -eq "scopes") { $params += "--scopes" }
    else {
        $second = if ($view -eq "cortina") { "Orbits_v02.png" } else { "Orbits_v03.png" }
        $params += @("--comparar",$second,"--modo-comparacao",$view)
    }
    & $player @params | Out-Null
    if ($LASTEXITCODE -or !(Test-Path "$view.png")) { throw "Falha na captura de $view" }
}
