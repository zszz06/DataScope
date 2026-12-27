$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
uv sync --locked --group dev
if ($LASTEXITCODE) { throw 'uv sync failed' }
uv run --locked ruff check .
if ($LASTEXITCODE) { throw 'Lint failed' }
uv run --locked ruff format --check .
if ($LASTEXITCODE) { throw 'Format failed' }
uv run --locked python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
uv run --locked python tests/desktop_check.py
if ($LASTEXITCODE) { throw 'GUI checks failed' }
