# Verificación local reproducible: entorno, pruebas y, si se pide, mediciones de rendimiento.
# No instala, no publica ni toca la configuración de GitHub.
# Uso: .\scripts\verificar.ps1                 (entorno y pruebas)
#      .\scripts\verificar.ps1 -SinEntorno     (solo pruebas)
#      .\scripts\verificar.ps1 -Benchmarks     (además mide el flujo completo a 2 y 12 MP)
#      .\scripts\verificar.ps1 -Benchmarks -Mp 2,12,24,48
param([switch]$SinEntorno, [switch]$Benchmarks, [double[]]$Mp = @(2, 12))
$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "No existe .venv: créalo con un Python 3.14 base (python -m venv .venv) e instala requirements-dev.txt"
}

if (-not $SinEntorno) {
    & $python -X utf8 scripts\verificar_entorno.py
    if ($LASTEXITCODE -ne 0) { throw "El entorno no coincide con requirements (ver los errores de arriba)" }
}

& $python -X utf8 -m pytest
if ($LASTEXITCODE -ne 0) { throw "Las pruebas fallaron" }
if ($env:IMAGE_STUDIO_GOLDEN_DIR) {
    "Golden set incluido (IMAGE_STUDIO_GOLDEN_DIR definido)"
} else {
    "Golden set omitido: define IMAGE_STUDIO_GOLDEN_DIR para correrlo"
}

if ($Benchmarks) {
    # Los resultados van a la carpeta temporal del sistema, nunca al repositorio.
    $salida = Join-Path $env:TEMP "image-studio-bench.json"
    $argumentos = @("-X", "utf8", "scripts\bench_estabilidad.py", "--json", $salida, "--mp") + ($Mp | ForEach-Object { "$_" })
    & $python @argumentos
    if ($LASTEXITCODE -ne 0) { throw "La medición falló" }
    "Mediciones guardadas en $salida"
}
