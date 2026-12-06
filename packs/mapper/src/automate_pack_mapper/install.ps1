# Instala as dependências do /mapper com uv.
#
# Mantém a interface usada por ops.install: -CheckOnly, -SkipDocker,
# -ForceConfig, -PythonExe e -HostPython.

[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$SkipDocker,
    [switch]$ForceConfig,
    [string]$PythonExe = "",
    [string]$HostPython = ""
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$requirements = Join-Path $root "requirements.txt"
$state = if ($env:AUTOMATE_HOME) { $env:AUTOMATE_HOME } else { Join-Path $env:LOCALAPPDATA "automate" }
$workspace = if ($env:MAPPER_WORKSPACE) { $env:MAPPER_WORKSPACE } else { Join-Path $state "workspace\mapper" }
$writeConfig = Join-Path $root "scripts\write_config.py"

function Fail([string]$Message) {
    Write-Host "[XX] $Message" -ForegroundColor Red
    exit 1
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Fail "uv nao encontrado no PATH. Rode install.ps1 do Auto-Mate."
}
if (-not (Test-Path -LiteralPath $requirements)) {
    Fail "requirements.txt nao encontrado: $requirements"
}

Write-Host "==> Verificando dependencias"
if (-not $PythonExe) { $PythonExe = $HostPython }
if (-not $PythonExe) { $PythonExe = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $PythonExe) { Fail "Python nao encontrado; informe -PythonExe" }
Write-Host "    python: $PythonExe"
Write-Host "    workspace: $workspace"

New-Item -ItemType Directory -Force -Path $workspace | Out-Null

if ($CheckOnly) {
    Write-Host "[OK] dependencias e workspace prontos (check-only)"
    exit 0
}

Write-Host "==> Instalando dependencias no interpretador do CLI"
& uv pip install --python $PythonExe -r $requirements
if ($LASTEXITCODE -ne 0) { Fail "uv pip install no interpretador do CLI falhou" }

if ((Test-Path -LiteralPath $writeConfig) -and (Test-Path -LiteralPath $PythonExe)) {
    Write-Host "==> Gravando configuracao"
    $args = @($writeConfig)
    if ($ForceConfig) { $args += "--force" }
    & $PythonExe @args
    if ($LASTEXITCODE -ne 0) { Fail "write_config.py falhou" }
}

Write-Host "[OK] /mapper instalado"
exit 0
