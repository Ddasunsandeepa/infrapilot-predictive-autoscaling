param([switch]$RequireForecast)
. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$queries = @{
    'offered_demand_rps' = 'max(infrapilot_load_offered_rps)'
    'demo_scrape_up' = 'max(up{job="infrapilot-demo"})'
    'forecast_valid' = 'max(infrapilot_forecast_valid)'
    'forecast_available' = 'max(infrapilot_forecast_available)'
    'forecast_generated_timestamp' = 'max(infrapilot_forecast_generated_timestamp_seconds)'
    'available_replicas' = 'kube_deployment_status_replicas_available{namespace="infrapilot",deployment="demo-app"}'
}
foreach ($name in $queries.Keys) {
    $encodedQuery = [Uri]::EscapeDataString($queries[$name])
    $response = & kubectl --context $LocalContext get --raw "/api/v1/namespaces/infrapilot/services/prometheus-server:80/proxy/api/v1/query?query=$encodedQuery"
    if ($LASTEXITCODE -ne 0) { throw "Prometheus service proxy query failed for $name" }
    $result = $response | ConvertFrom-Json
    if ($result.status -ne 'success' -or @($result.data.result).Count -ne 1) {
        throw "Expected one measured time series for $name; received absent/ambiguous result"
    }
    $value = [double]$result.data.result[0].value[1]
    if ([double]::IsNaN($value) -or [double]::IsInfinity($value)) { throw "Invalid value for $name" }
    if ($name -eq 'demo_scrape_up' -and $value -ne 1) { throw "$name must equal one; got $value" }
    if ($RequireForecast -and $name -eq 'forecast_available' -and $value -ne 1) { throw 'No fresh raw forecast available' }
    Write-Host "$name = $value"
}
