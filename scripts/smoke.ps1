# Run after starting both local servers.
$ErrorActionPreference = 'Stop'

foreach ($origin in 'http://127.0.0.1:8000', 'http://127.0.0.1:5173') {
    $health = Invoke-RestMethod -Uri "$origin/health" -TimeoutSec 10
    if ($health.status -ne 'ok') {
        throw "Unexpected health response from $origin"
    }
    Write-Output "Healthy GET $origin/health"
}

$page = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5173/' -TimeoutSec 10
if ($page.StatusCode -ne 200 -or $page.Content -notmatch '<title>WarmGrid AI') {
    throw 'Expected the WarmGrid AI landing page.'
}
Write-Output 'WarmGrid AI HTML served on port 5173.'
