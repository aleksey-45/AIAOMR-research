# Start (or reuse) the local review server detached from this shell, then open it in the browser.
$ErrorActionPreference = 'SilentlyContinue'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
Set-Location $root
$url = 'http://127.0.0.1:8765/'
$health = 'http://127.0.0.1:8765/api/health'
try { $r = Invoke-WebRequest -UseBasicParsing $health -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process $url; exit 0 } } catch {}
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) { Write-Host 'missing .venv; run review prepare first'; exit 1 }
$stateDir = Join-Path $root 'build\tmp\training\printed_digits'
New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
$log = Join-Path $stateDir 'server.log'
$err = Join-Path $stateDir 'server.err.log'
Start-Process -FilePath $py -ArgumentList '-X','utf8','-m','tools.training.printed_digits.review','serve','--review-root','build/tmp/training/printed_digits/review','--port','8765' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError $err | Out-Null
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Milliseconds 250
  try { $r = Invoke-WebRequest -UseBasicParsing $health -TimeoutSec 2; if ($r.StatusCode -eq 200) { break } } catch {}
}
Start-Process $url
