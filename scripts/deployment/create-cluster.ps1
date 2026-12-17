. "$PSScriptRoot/../common.ps1"
Invoke-Checked docker @('info', '--format', '{{.ServerVersion}}')
$clusters = & kind get clusters
if ($LASTEXITCODE -ne 0) { throw 'Cannot list kind clusters.' }
if ($clusters -notcontains 'infrapilot') {
    Invoke-Checked kind @('create', 'cluster', '--name', 'infrapilot', '--config', "$RepoRoot/kubernetes/kind/cluster.yaml", '--wait', '180s')
}
Assert-LocalCluster
Invoke-Checked kubectl @('--context', $LocalContext, 'wait', '--for=condition=Ready', 'node/infrapilot-control-plane', '--timeout=180s')
