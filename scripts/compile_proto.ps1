# Compiles official Star Citizen Telemetry .proto files into src/sc_proto/
# Usage: .\scripts\compile_proto.ps1 -ProtoDir "C:\path\to\starcitizen-sdk\crates\sc-telemetry-proto\proto"
param(
    [Parameter(Mandatory = $true)]
    [string]$ProtoDir
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $ProtoDir)) {
    throw "Proto directory not found: $ProtoDir"
}
$ProtoDir = (Resolve-Path $ProtoDir).Path

$OutDir = Join-Path $PSScriptRoot "..\src\sc_proto"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$ProtoFiles = Get-ChildItem -Path $ProtoDir -Recurse -Filter "*.proto" | ForEach-Object { $_.FullName }
if (-not $ProtoFiles -or $ProtoFiles.Count -eq 0) {
    throw "No .proto files found in $ProtoDir"
}

$PythonExe = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Write-Host "Compiling $($ProtoFiles.Count) proto file(s) into $OutDir..." -ForegroundColor Cyan
& $PythonExe -m grpc_tools.protoc `
    -I "$ProtoDir" `
    --python_out="$OutDir" `
    --grpc_python_out="$OutDir" `
    @ProtoFiles

if ($LASTEXITCODE -ne 0) {
    throw "protoc compilation failed with exit code $LASTEXITCODE"
}

Write-Host "Done! Restart the app and disable Telemetry Simulator in Settings." -ForegroundColor Green
