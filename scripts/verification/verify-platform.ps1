. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
Invoke-Checked kubectl @('--context', $LocalContext, 'get', 'pods', '-A')
Invoke-Checked kubectl @('--context', $LocalContext, 'get', 'namespaces')
foreach ($deployment in @('demo-app','forecast-service','platform-api','frontend','loadgen')) {
    $timeout = if ($deployment -eq 'forecast-service') { '720s' } else { '180s' }
    Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'rollout', 'status', "deployment/$deployment", "--timeout=$timeout")
}
Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'get', 'hpa,scaledobjects')
Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'get', 'events', '--sort-by=.lastTimestamp')
& "$PSScriptRoot/verify-metrics.ps1"
# The API image embeds config/scaling-policy.json; fail if the running API disagrees
# with the repository (a stale image once showed a superseded capacity on the dashboard).
$policy = Get-Content -LiteralPath "$RepoRoot/config/scaling-policy.json" -Raw | ConvertFrom-Json
$overview = & kubectl --context $LocalContext get --raw '/api/v1/namespaces/infrapilot/services/platform-api:8000/proxy/api/v1/overview' | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read the platform API overview.' }
$expected = "capacity $($policy.capacity_per_pod_rps) RPS/pod"
if ($overview.recommendation.explanation -notlike "*$expected*") {
    throw "Running platform API capacity does not match config/scaling-policy.json ($expected). Rebuild and redeploy the API image."
}
Write-Host "Platform API capacity matches policy: $expected"
