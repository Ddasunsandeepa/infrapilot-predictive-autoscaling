. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
Write-Host 'Run each command in a separate terminal; all listeners bind to loopback:'
Write-Host 'kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/frontend 5173:8080'
Write-Host 'kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/platform-api 8000:8000'
Write-Host 'kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/prometheus-server 9090:80'
Write-Host 'kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/grafana 3000:80'
Write-Host 'kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/loadgen 8002:8000'
Write-Host 'Grafana username: admin. Retrieve its generated password locally:'
Write-Host '$encoded = kubectl --context kind-infrapilot -n infrapilot get secret grafana -o jsonpath="{.data.admin-password}"'
Write-Host '[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))'
