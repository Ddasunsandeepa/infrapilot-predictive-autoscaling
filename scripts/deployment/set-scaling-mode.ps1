param([ValidateSet('fixed','cpu','reactive','hybrid')][string]$Mode = 'fixed')
. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$objects = & kubectl --context $LocalContext -n infrapilot get scaledobjects.keda.sh -o name
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect KEDA controllers.' }
if ($objects) {
    Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'delete', 'scaledobject', 'demo-autoscaler', '--ignore-not-found=true', '--wait=true')
}
Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'delete', 'hpa', 'demo-cpu', 'keda-hpa-demo-autoscaler', '--ignore-not-found=true', '--wait=true')
if ($Mode -eq 'fixed') {
    Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'scale', 'deployment/demo-app', '--replicas=2')
} else {
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', "$RepoRoot/kubernetes/scaling/$Mode.yaml")
}
Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'annotate', 'deployment/demo-app', "infrapilot.ai/scaling-mode=$Mode", '--overwrite')
Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'set', 'env', 'deployment/platform-api', "SCALING_MODE=$Mode")
