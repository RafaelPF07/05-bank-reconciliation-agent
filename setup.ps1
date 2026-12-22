# fernrec setup. Safe to run more than once.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "== fernrec setup ==" -ForegroundColor Cyan

# 1. uv
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv is not installed. Install it with:" -ForegroundColor Yellow
    Write-Host '  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
    Write-Host "then open a new terminal and run this script again."
    exit 1
}
Write-Host "uv: $(uv --version)"

# 2. dependencies
uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

# 3. .env
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (fill in keys later; nothing needs them yet)."
} else {
    Write-Host ".env already exists, left unchanged."
}

# 4. data folders
foreach ($d in @("data\raw", "data\processed", "data\private", "data\synthetic")) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d | Out-Null }
}

# 5. git + private-data hook
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "git not found; skipping repo setup." -ForegroundColor Yellow
} else {
    if (-not (Test-Path ".git")) {
        git init -b main | Out-Null
        Write-Host "Initialised git repo."
    }
    git config core.hooksPath .githooks
    Write-Host "Pre-commit data check enabled (core.hooksPath = .githooks)."
    $hasCommit = $true
    git rev-parse --verify HEAD 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { $hasCommit = $false }
    if (-not $hasCommit) {
        git add -A
        git commit -m "chore: initial scaffold" | Out-Null
        Write-Host "Created initial commit."
    }
}

# 6. tests
uv run pytest -q
if ($LASTEXITCODE -ne 0) { throw "tests failed" }
Write-Host "Setup complete. Next: open Claude Code here and run /next" -ForegroundColor Green
