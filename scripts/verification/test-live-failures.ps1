. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$directory = Join-Path $RepoRoot ('results/failures-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
New-Item -ItemType Directory -Force $directory | Out-Null
function Save-Snapshot([string]$Name) {
 $state = [ordered]@{timestamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}
 $state.scaledobject = (& kubectl --context $LocalContext -n infrapilot get scaledobject demo-autoscaler -o json | ConvertFrom-Json)
 $state.hpa = (& kubectl --context $LocalContext -n infrapilot get hpa keda-hpa-demo-autoscaler -o json | ConvertFrom-Json)
 $state.deployment = (& kubectl --context $LocalContext -n infrapilot get deployment demo-app -o json | ConvertFrom-Json)
 $state.overview = (& kubectl --context $LocalContext get --raw '/api/v1/namespaces/infrapilot/services/platform-api:8000/proxy/api/v1/overview' | ConvertFrom-Json)
 $state | ConvertTo-Json -Depth 40 | Set-Content "$directory/$Name.json" -Encoding UTF8
 Write-Host "$Name saved"
}
try {
 Save-Snapshot 'baseline'
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','scale','deployment/forecast-service','--replicas=0')
 Start-Sleep -Seconds 10
 Save-Snapshot 'forecast-unavailable'
 [IO.File]::WriteAllText("$directory/request.json", (@{scenario='constant';duration=45;peak_rps=40;seed=42;delay_ms=100;cpu_iterations=10000} | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
 $requestCode = "import json,urllib.request; body=json.dumps(dict(scenario='constant',duration=45,peak_rps=40,seed=42,delay_ms=100,cpu_iterations=10000)).encode(); print(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/v1/start',data=body,headers={'Content-Type':'application/json'})).read().decode())"
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','exec','deployment/loadgen','--','python','-c',$requestCode)
 for ($i=0;$i -lt 8;$i++) { Start-Sleep -Seconds 10; Save-Snapshot "forecast-outage-$i" }
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','scale','deployment/forecast-service','--replicas=1')
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','rollout','status','deployment/forecast-service','--timeout=180s')
 Save-Snapshot 'forecast-restored'
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','scale','deployment/loadgen','--replicas=0')
 for ($i=0;$i -lt 7;$i++) { Start-Sleep -Seconds 10; Save-Snapshot "actual-outage-$i" }
} finally {
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','scale','deployment/loadgen','deployment/forecast-service','--replicas=1')
 Write-Host "Evidence: $directory"
}
Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','rollout','status','deployment/loadgen','--timeout=180s')
Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','rollout','status','deployment/forecast-service','--timeout=720s')
Save-Snapshot 'all-restored'
