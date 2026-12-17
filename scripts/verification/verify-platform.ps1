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
