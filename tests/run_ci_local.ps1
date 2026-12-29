# Local CI check runner for SRT (Windows PowerShell 5.1)
param(
    [switch]$WithDocker,
    [switch]$WithSpectral
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

Write-Host "==> 1. Compiling Python services" -ForegroundColor Cyan
python -m compileall -q "$RepoRoot\services"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 2. Running Python unit & contract tests" -ForegroundColor Cyan
python -m unittest discover -s "$RepoRoot\tests" -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 3. Running TypeScript golden AST vectors" -ForegroundColor Cyan
node "$RepoRoot\tests\test_ast_ts.mjs"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($WithSpectral) {
    Write-Host "==> 4. Running Spectral OpenAPI/AsyncAPI lint" -ForegroundColor Cyan
    $specs = Get-ChildItem "$RepoRoot\contracts\openapi\*.yaml" | Select-Object -ExpandProperty FullName
    $specs += "$RepoRoot\contracts\events\asyncapi.yaml"
    npx --yes @stoplight/spectral-cli lint --ruleset "$RepoRoot\.spectral.yaml" --fail-severity error @specs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "==> 5. Building BFF & Web SPA" -ForegroundColor Cyan
npm --prefix "$RepoRoot\bff\web" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\frontend\web" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($WithDocker) {
    Write-Host "==> 6. Running live RLS & multi-tenancy isolation suites" -ForegroundColor Cyan
    Get-Content -Raw "$RepoRoot\tests\integration\verify_rls_live.py" | docker exec -i srt-platform-org-entitlement-service-1 python -
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Get-Content -Raw "$RepoRoot\tests\integration\test_multitenancy_isolation.py" | docker exec -i srt-platform-org-entitlement-service-1 python -
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "`nAll requested SRT CI checks passed!" -ForegroundColor Green
