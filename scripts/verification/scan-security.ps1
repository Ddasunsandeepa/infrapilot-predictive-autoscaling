param([ValidateSet('api','demo','forecast','frontend','loadgen')][string]$Component = 'api')
. "$PSScriptRoot/../common.ps1"
$output = Join-Path $RepoRoot 'results/security'
$cache = Join-Path $RepoRoot '.tools/trivy-cache'
New-Item -ItemType Directory -Force $output,$cache | Out-Null
# Refresh the vulnerability DB first and verify it before trusting any scan:
# an interrupted download once left a 16 KB DB that reported zero findings.
Invoke-Checked docker @('run', '--rm', '-v', "${cache}:/root/.cache/trivy", 'aquasec/trivy:0.59.1',
    'image', '--download-db-only', '--no-progress')
$db = Join-Path $cache 'db/trivy.db'
if (-not (Test-Path $db) -or (Get-Item $db).Length -lt 100MB) {
    throw "Trivy vulnerability DB missing or implausibly small ($db); results would not be trustworthy. Delete the cache and retry."
}
$archive = Join-Path $output "$Component-image.tar"
$image = Get-ProjectImage $Component
Invoke-Checked docker @('save', $image, '-o', $archive)
Invoke-Checked docker @('run', '--rm', '-v', "${output}:/scan", '-v', "${cache}:/root/.cache/trivy", 'aquasec/trivy:0.59.1',
    'image', '--skip-db-update', '--input', "/scan/$Component-image.tar", '--scanners', 'vuln', '--format', 'json',
    '--output', "/scan/$Component-vulnerabilities.json", '--severity', 'HIGH,CRITICAL', '--exit-code', '1', '--timeout', '5m', '--no-progress')
