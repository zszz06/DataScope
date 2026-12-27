param(
    [string]$OutputRoot = (Join-Path $env:LOCALAPPDATA 'DataScope\Releases'),
    [switch]$ReuseBuild
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$env:UV_PROJECT_ENVIRONMENT) {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'DataScope\build-env'
}
uv sync --locked --group dev
if ($LASTEXITCODE) { throw 'uv sync failed' }
$python = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts\python.exe'
$stage = Join-Path $OutputRoot 'DataScope'
$bin = Join-Path $stage 'DataScope.exe'
if (!$ReuseBuild) {
    if (Test-Path -LiteralPath $stage) { throw 'Choose a fresh output directory (-OutputRoot)' }
    & $python -m PyInstaller --windowed --onedir --name DataScope --specpath build --distpath $OutputRoot --paths src --add-data "$PSScriptRoot/src/datascope/web:web" --collect-data jieba --exclude-module PySide6.QtQuick3D --exclude-module PySide6.QtPdfWidgets src\datascope\app.py
    if ($LASTEXITCODE) { throw 'PyInstaller failed' }
}
Copy-Item -LiteralPath 'README.md','LICENSE','THIRD_PARTY.md' -Destination $stage
$licenses = Join-Path $stage 'licenses'
[void][IO.Directory]::CreateDirectory($licenses)
$packages = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Lib\site-packages'
foreach ($pkg in Get-ChildItem -Path $packages -Directory -Filter '*.dist-info') {
    $docs = @(Get-ChildItem -LiteralPath $pkg.FullName -Recurse -File | Where-Object { $_.Name -match '^(LICENSE|LICENCE|COPYING|NOTICE)' })
    if ($docs.Count) {
        $folder = Join-Path $licenses $pkg.Name
        [void][IO.Directory]::CreateDirectory($folder)
        foreach ($f in $docs) { Copy-Item -LiteralPath $f.FullName -Destination $folder }
    }
}
$homeTest = Join-Path $PSScriptRoot 'build\release-smoke'
$run = Start-Process -FilePath $bin -ArgumentList @('--home', ('"'+$homeTest+'"'), '--smoke') -PassThru -WindowStyle Hidden
if (!$run.WaitForExit(90000) -or $run.ExitCode -ne 0) { throw "Desktop smoke test failed $($run.ExitCode)" }
Get-Content -Raw -LiteralPath "$homeTest\smoke.json" -Encoding UTF8
[void][IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot 'dist'))
$zip = Join-Path $PSScriptRoot 'dist\DataScope-Windows-x64.zip'
if (Test-Path -LiteralPath $zip) { throw 'Move the existing release zip before packaging' }
[IO.Compression.ZipFile]::CreateFromDirectory($stage,$zip,[IO.Compression.CompressionLevel]::Fastest,$true)
Get-FileHash -LiteralPath $zip
