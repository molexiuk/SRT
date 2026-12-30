# Local CI check runner for SRT (Windows PowerShell 5.1)
param(
    [switch]$WithDocker,
    [switch]$WithSpectral,
    [switch]$WithOasdiff,
    [string]$BaseRef = "origin/main",
    [switch]$WithTestcontainers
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

if ($WithOasdiff) {
    Write-Host "==> 4b. Checking OpenAPI breaking changes vs $BaseRef (oasdiff)" -ForegroundColor Cyan
    git -C "$RepoRoot" rev-parse --verify "$BaseRef^{commit}" > $null 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Base ref '$BaseRef' not found; skipping oasdiff."
    } else {
        $hasLocalOasdiff = $null -ne (Get-Command oasdiff -ErrorAction SilentlyContinue)
        $baseDir = Join-Path ([System.IO.Path]::GetTempPath()) ("srt-oasdiff-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $baseDir | Out-Null
        $failed = $false
        try {
            $specFiles = Get-ChildItem "$RepoRoot\contracts\openapi\*.yaml"
            foreach ($sf in $specFiles) {
                $relPath = "contracts/openapi/$($sf.Name)"
                git -C "$RepoRoot" cat-file -e "${BaseRef}:$relPath" 2> $null
                if ($LASTEXITCODE -ne 0) {
                    Write-Host "  New spec (not in $BaseRef), skipping: $relPath"
                    continue
                }
                git -C "$RepoRoot" diff --quiet $BaseRef -- $relPath
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "  Unchanged: $relPath"
                    continue
                }
                $baseFile = Join-Path $baseDir $sf.Name
                cmd /c "git -C `"$RepoRoot`" show `"${BaseRef}:$relPath`" > `"$baseFile`""
                if ($LASTEXITCODE -ne 0) {
                    $failed = $true
                    continue
                }
                Write-Host "  Checking: $relPath"
                if ($hasLocalOasdiff) {
                    oasdiff breaking --fail-on ERR "$baseFile" "$($sf.FullName)"
                } else {
                    docker run --rm -v "${RepoRoot}:/repo:ro" -v "${baseDir}:/base:ro" tufin/oasdiff breaking --fail-on ERR "/base/$($sf.Name)" "/repo/$relPath"
                }
                if ($LASTEXITCODE -ne 0) { $failed = $true }
            }
        } finally {
            Remove-Item -Path $baseDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        if ($failed) { exit 1 }
    }
}

Write-Host "==> 5. Building BFF & Web SPA" -ForegroundColor Cyan
npm --prefix "$RepoRoot\bff\web" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\bff\public-intake" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\services\org-entitlement-service\bff" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\services\org-entitlement-service\frontend" run build:all
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\services\document-service\bff" run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm --prefix "$RepoRoot\services\document-service\frontend" run build:all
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

if ($WithTestcontainers) {
    Write-Host "==> 7. Running Testcontainers suite (ephemeral Postgres/Redis/RabbitMQ)" -ForegroundColor Cyan
    $TcPy = "$RepoRoot\.venv-tc\Scripts\python.exe"
    if (-not (Test-Path $TcPy)) { $TcPy = "python" }
    & $TcPy -m pytest -c "$RepoRoot\tests\testcontainers\pytest.ini" "$RepoRoot\tests\testcontainers"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "`nAll requested SRT CI checks passed!" -ForegroundColor Green
