. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$directory = Join-Path $RepoRoot ('results/limits-connectivity-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
New-Item -ItemType Directory -Force $directory | Out-Null
function Snapshot([string]$Name) {
 $snapshot = @{timestamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}
 $snapshot.hpa = (& kubectl --context $LocalContext -n infrapilot get hpa keda-hpa-demo-autoscaler -o json | ConvertFrom-Json)
 $snapshot.scaledobject = (& kubectl --context $LocalContext -n infrapilot get scaledobject demo-autoscaler -o json | ConvertFrom-Json)
 $snapshot.overview = (& kubectl --context $LocalContext get --raw '/api/v1/namespaces/infrapilot/services/platform-api:8000/proxy/api/v1/overview' | ConvertFrom-Json)
 $snapshot | ConvertTo-Json -Depth 40 | Set-Content "$directory/$Name.json" -Encoding UTF8
 Write-Host "$Name desired=$($snapshot.hpa.status.desiredReplicas) capacity_limited=$($snapshot.overview.recommendation.capacity_limited)"
}
$code = "import json,urllib.request; body=json.dumps(dict(scenario='constant',duration=60,peak_rps=100,seed=42,delay_ms=100,cpu_iterations=10000)).encode(); print(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/v1/start',data=body,headers={'Content-Type':'application/json'})).read().decode())"
Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','exec','deployment/loadgen','--','python','-c',$code)
for ($i=0;$i -lt 9;$i++) { Start-Sleep -Seconds 10; Snapshot "cap-$i" }
$service = & kubectl --context $LocalContext -n infrapilot get service prometheus-server -o json | ConvertFrom-Json
$service | ConvertTo-Json -Depth 30 | Set-Content "$directory/prometheus-service-before.json" -Encoding UTF8
$selector = $service.spec.selector
$isolated = @{}
$selector.PSObject.Properties | ForEach-Object { $isolated[$_.Name] = $_.Value }
$isolated['infrapilot-fault'] = 'unmatched-connectivity-test'
function Set-Selector($value,[string]$Name) {
 $patch = ConvertTo-Json -InputObject @(@{op='replace';path='/spec/selector';value=$value}) -Depth 10
 [IO.File]::WriteAllText("$directory/$Name.json",$patch,(New-Object Text.UTF8Encoding $false))
 Invoke-Checked kubectl @('--context',$LocalContext,'-n','infrapilot','patch','service','prometheus-server','--type=json','--patch-file',"$directory/$Name.json")
}
try {
 Set-Selector $isolated 'isolate-selector'
 for ($i=0;$i -lt 7;$i++) { Start-Sleep -Seconds 10; Snapshot "prometheus-unreachable-$i" }
} finally { Set-Selector $selector 'restore-selector' }
Start-Sleep -Seconds 10
Snapshot 'connectivity-restored'
Write-Host "Evidence: $directory"
