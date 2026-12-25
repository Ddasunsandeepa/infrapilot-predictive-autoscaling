param([ValidateSet('fixed','cpu','reactive','hybrid')][string]$Mode = 'reactive', [switch]$SkipBuild)
. "$PSScriptRoot/../common.ps1"
Push-Location $RepoRoot
try {
    & "$RepoRoot/scripts/setup/verify-environment.ps1" -RequirePlatform
    & "$PSScriptRoot/create-cluster.ps1"
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', 'kubernetes/namespaces/namespace.yaml')
    foreach ($service in @(@('demo-app','demo'),@('forecast-service','forecast'),@('platform-api','api'),@('frontend','frontend'),@('loadgen','loadgen'))) {
        $dockerfile = if ($service[0] -eq 'frontend') { 'frontend/Dockerfile' } else { "services/$($service[0])/Dockerfile" }
        $image = Get-ProjectImage $service[1]
        if (-not $SkipBuild) { Invoke-Checked docker @('build', '-f', $dockerfile, '-t', $image, '.') }
        Invoke-Checked kind @('load', 'docker-image', $image, '--name', 'infrapilot')
    }
    Invoke-Checked helm @('repo', 'add', 'prometheus-community', 'https://prometheus-community.github.io/helm-charts', '--force-update')
    Invoke-Checked helm @('repo', 'add', 'grafana', 'https://grafana.github.io/helm-charts', '--force-update')
    Invoke-Checked helm @('repo', 'add', 'kedacore', 'https://kedacore.github.io/charts', '--force-update')
    Invoke-Checked helm @('repo', 'add', 'metrics-server', 'https://kubernetes-sigs.github.io/metrics-server/', '--force-update')
    Invoke-Checked helm @('repo', 'update')
    Invoke-Checked helm @('upgrade', '--install', 'prometheus', 'prometheus-community/prometheus', '--version', '27.20.0', '--kube-context', $LocalContext, '-n', 'infrapilot', '-f', 'helm/prometheus/values.yaml', '--wait', '--timeout', '5m')
    # Begin collecting offered-demand history while installing the remaining platform.
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', 'kubernetes/applications/loadgen.yaml')
    $dashboard = & kubectl --context $LocalContext -n infrapilot create configmap infrapilot-dashboards --from-file=monitoring/dashboards --dry-run=client -o yaml
    if ($LASTEXITCODE -ne 0) { throw 'Cannot generate dashboard ConfigMap.' }
    $dashboard | & kubectl --context $LocalContext apply -f -
    if ($LASTEXITCODE -ne 0) { throw 'Cannot apply dashboard ConfigMap.' }
    Invoke-Checked helm @('upgrade', '--install', 'grafana', 'grafana/grafana', '--version', '9.2.10', '--kube-context', $LocalContext, '-n', 'infrapilot', '-f', 'helm/grafana/values.yaml', '--wait', '--timeout', '5m')
    Invoke-Checked helm @('upgrade', '--install', 'keda', 'kedacore/keda', '--version', '2.18.1', '--kube-context', $LocalContext, '-n', 'keda', '--create-namespace', '-f', 'helm/keda/values.yaml', '--wait', '--timeout', '5m')
    Invoke-Checked helm @('upgrade', '--install', 'metrics-server', 'metrics-server/metrics-server', '--version', '3.12.2', '--kube-context', $LocalContext, '-n', 'kube-system', '-f', 'helm/metrics-server/values.yaml', '--wait', '--timeout', '5m')
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', 'kubernetes/security/observer-rbac.yaml')
    # Namespace ingress allow-list (kindnet enforces NetworkPolicy; see docs/security.md).
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', 'kubernetes/security/network-policies.yaml')
    & "$PSScriptRoot/publish-reports.ps1"
    Invoke-Checked kubectl @('--context', $LocalContext, 'apply', '-f', 'kubernetes/applications/')
    if (-not $SkipBuild) {
        foreach ($deployment in @('demo-app','forecast-service','platform-api','frontend','loadgen')) {
            Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'rollout', 'restart', "deployment/$deployment")
        }
    }
    & "$PSScriptRoot/set-scaling-mode.ps1" -Mode $Mode
    & "$RepoRoot/scripts/verification/verify-platform.ps1"
    $python = Join-Path $RepoRoot '.venv/Scripts/python.exe'
    if (Test-Path -LiteralPath $python) { Invoke-Checked $python @('scripts/verification/verify_network_policies.py') }
    else { Write-Warning 'Project .venv not found: NetworkPolicy enforcement was not verified.' }
    Write-Host 'Use scripts/deployment/start-demo.ps1 to print local access commands.'
} finally { Pop-Location }
