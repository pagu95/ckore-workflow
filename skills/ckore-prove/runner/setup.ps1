# Make the Playwright runner ckore-prove uses. Safe to run again: it refreshes the copied files and only installs what is missing.
#   powershell -NoProfile -File setup.ps1
# Prints PROOF_RUNNER=<runner dir> on success. Uses the installed Chrome; no browser is downloaded.
# No ErrorActionPreference 'Stop' (Windows PowerShell 5.1 turns native stderr into fatal errors); each step checks $LASTEXITCODE.

$proofHome = if ($env:CKORE_PROOF_HOME) { $env:CKORE_PROOF_HOME } else { Join-Path $env:USERPROFILE '.claude\proofs' }
$runner = Join-Path $proofHome '.runner'

if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Output 'MISSING node and npm on PATH'
    exit 1
}

$chrome = @(
    (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe'),
    (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe')
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $chrome) {
    Write-Output 'MISSING Google Chrome. Install it, then run setup again:'
    Write-Output '  winget install Google.Chrome'
    exit 1
}

New-Item -ItemType Directory -Force $runner | Out-Null
New-Item -ItemType Directory -Force (Join-Path $proofHome '.auth') | Out-Null
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
foreach ($f in 'package.json', 'playwright.config.ts', 'proof-kit.ts', 'signin.mjs') {
    Copy-Item -Force (Join-Path $src $f) $runner
}
New-Item -ItemType Directory -Force (Join-Path $runner 'selftest') | Out-Null
Copy-Item -Force (Join-Path $src 'selftest\*') (Join-Path $runner 'selftest')

if (-not (Test-Path (Join-Path $runner 'node_modules\@playwright\test'))) {
    Write-Output 'Installing Playwright test runner (first run: a minute)...'
    Push-Location $runner
    npm install --no-audit --no-fund --loglevel error
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { exit 1 }
}

# Video recording needs Playwright's small ffmpeg build (not a browser; Chrome stays the installed one). No-op when present.
Push-Location $runner
npx playwright install ffmpeg
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { exit 1 }

Write-Output "PROOF_RUNNER=$runner"
