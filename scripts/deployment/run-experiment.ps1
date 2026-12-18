param(
    [ValidateSet('fixed','cpu','reactive','hybrid')][string[]]$Modes = @('fixed','reactive','hybrid'),
    [ValidateRange(30,600)][int]$Duration = 120,
    [ValidateRange(1,100)][int]$PeakRps = 40,
    [ValidateRange(15,180)][int]$WarmupSeconds = 30,
    [ValidateRange(60,180)][int]$RecoverySeconds = 90
)
. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$outputPath = Join-Path $RepoRoot "results/kubernetes-$runId"
New-Item -ItemType Directory -Force $outputPath | Out-Null
function Invoke-LocalService {
    param([string]$Service,[string]$Endpoint,[object]$Body)
    $uri = "/api/v1/namespaces/infrapilot/services/${Service}:8000/proxy$Endpoint"
    if ($null -ne $Body) {
        $requestFile = Join-Path $outputPath 'request.json'
        $Body | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $requestFile -Encoding UTF8
        $encodedBody = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 10)))
        $requestCode = "import base64,urllib.request; data=base64.b64decode('$encodedBody'); print(urllib.request.urlopen(urllib.request.Request('http://${Service}:8000$Endpoint',data=data,headers={'Content-Type':'application/json'}),timeout=10).read().decode())"
        $response = & kubectl --context $LocalContext -n infrapilot exec deployment/loadgen -- python -c $requestCode
    } else {
        $response = & kubectl --context $LocalContext get --raw $uri
    }
    if ($LASTEXITCODE -ne 0) { throw "Local service request failed: $Service$Endpoint" }
    return ($response | ConvertFrom-Json)
}
$records = @()
$forecastInfo = Invoke-LocalService 'forecast-service' '/api/v1/forecast/latest' $null
if (-not $forecastInfo.valid) { throw 'A fresh forecast is required before running the comparison.' }
$horizonSeconds = $forecastInfo.horizon_seconds
$profile = @{scenario='recovery';duration=$Duration;peak_rps=$PeakRps;seed=42;delay_ms=100;cpu_iterations=10000}
$configuration = @{environment='local-kubernetes';run_id=$runId;status='running';modes=$Modes;profile=$profile;warmup_seconds=$WarmupSeconds;recovery_seconds=$RecoverySeconds;forecast_horizon_seconds=$horizonSeconds;model_version=$forecastInfo.model_version;note='Measured local experiment. Threshold10RPS/pod remains experimental. Shared pre-existing forecast history and single runs limit comparability. Replica integration approximates pod-hours; not cloud billing.'}
$configuration | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath "$outputPath/configuration.json" -Encoding UTF8
function Get-PrometheusScalar {
    param([string]$Query)
    $encoded = [Uri]::EscapeDataString($Query)
    $response = & kubectl --context $LocalContext get --raw "/api/v1/namespaces/infrapilot/services/prometheus-server:80/proxy/api/v1/query?query=$encoded"
    if ($LASTEXITCODE -ne 0) { throw 'Prometheus query failed during experiment' }
    $data = $response | ConvertFrom-Json
    if ($data.status -eq 'success' -and @($data.data.result).Count -eq 1) {
        $value = [double]$data.data.result[0].value[1]
        if (-not [double]::IsNaN($value) -and -not [double]::IsInfinity($value)) { return $value }
    }
    return $null
}
foreach ($mode in $Modes) {
    & "$PSScriptRoot/set-scaling-mode.ps1" -Mode $mode
    Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'rollout', 'status', 'deployment/platform-api', '--timeout=120s')
    $warmup = @{scenario='constant';duration=$WarmupSeconds;peak_rps=2;seed=42;delay_ms=100;cpu_iterations=10000}
    $null = Invoke-LocalService 'loadgen' '/api/v1/start' $warmup
    for ($remaining = $WarmupSeconds + 3; $remaining -gt 0; $remaining -= 5) { Start-Sleep -Seconds ([Math]::Min(5,$remaining)) }
    $null = Invoke-LocalService 'loadgen' '/api/v1/start' $profile
    $started = [DateTimeOffset]::UtcNow
    while (([DateTimeOffset]::UtcNow - $started).TotalSeconds -lt ($Duration + $RecoverySeconds)) {
        $snapshot = Invoke-LocalService 'platform-api' '/api/v1/overview' $null
        $record = [PSCustomObject]@{
            environment='local-kubernetes'; run_id=$runId; mode=$mode
            timestamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
            actual_rps=$snapshot.actual_rps.value; forecast_rps=$snapshot.forecast_rps.value
            forecast_generated_at=$snapshot.forecast_generated_at.value; horizon_seconds=$horizonSeconds
            available_replicas=$snapshot.actual_replicas.value; desired_replicas=$snapshot.desired_replicas.value
            total_replicas=(Get-PrometheusScalar 'kube_deployment_status_replicas{namespace="infrapilot",deployment="demo-app"}')
            namespace_cpu_cores=(Get-PrometheusScalar 'sum(rate(container_cpu_usage_seconds_total{namespace="infrapilot",container!=""}[1m]))')
            namespace_memory_bytes=(Get-PrometheusScalar 'sum(container_memory_working_set_bytes{namespace="infrapilot",container!=""})')
            platform_health=$snapshot.platform_health
        }
        $records += $record
        Write-Host "$mode actual=$($record.actual_rps) forecast=$($record.forecast_rps) available=$($record.available_replicas) desired=$($record.desired_replicas)"
        $records | Export-Csv -LiteralPath "$outputPath/replicas.csv" -NoTypeInformation
        Start-Sleep -Seconds 5
    }
    $result = Invoke-LocalService 'loadgen' '/api/v1/results' $null
    $result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath "$outputPath/$mode-load.json" -Encoding UTF8
    Invoke-Checked kubectl @('--context', $LocalContext, '-n', 'infrapilot', 'get', 'hpa,scaledobjects', '-o', 'yaml')
}
$configuration.status = 'completed'
$configuration | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath "$outputPath/configuration.json" -Encoding UTF8
Write-Host "Experiment measurements saved to $outputPath"
