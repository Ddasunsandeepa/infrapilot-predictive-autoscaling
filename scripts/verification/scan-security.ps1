param([ValidateSet('api','demo','forecast','frontend','loadgen')][string]$Component = 'api')
. "$PSScriptRoot/../common.ps1"
$output = Join-Path $RepoRoot 'results/security'
$cache = Join-Path $RepoRoot '.tools/trivy-cache'
New-Item -ItemType Directory -Force $output,$cache | Out-Null
$archive = Join-Path $output "$Component-image.tar"
$image = Get-ProjectImage $Component
Invoke-Checked docker @('save', $image, '-o', $archive)
Invoke-Checked docker @('run', '--rm', '-v', "${output}:/scan", '-v', "${cache}:/root/.cache/trivy", 'aquasec/trivy:0.59.1',
    'image', '--input', "/scan/$Component-image.tar", '--scanners', 'vuln', '--format', 'json',
    '--output', "/scan/$Component-vulnerabilities.json", '--severity', 'HIGH,CRITICAL', '--exit-code', '1', '--timeout', '5m', '--no-progress')
