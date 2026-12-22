. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$arguments = @('--context',$LocalContext,'-n','infrapilot','create','configmap','infrapilot-experiment-reports','--dry-run=client','-o','yaml')
foreach ($entry in @(@('baseline','docs/assets/experiment-summary.json'),@('phase2','docs/assets/phase2-experiment-summary.json'))) {
    $path = Join-Path $RepoRoot $entry[1]
    if (Test-Path -LiteralPath $path) { $arguments += "--from-file=$($entry[0]).json=$path" }
}
$manifest = & kubectl @arguments
if ($LASTEXITCODE -ne 0) { throw 'Cannot generate experiment report ConfigMap' }
$manifest | & kubectl --context $LocalContext apply -f -
if ($LASTEXITCODE -ne 0) { throw 'Cannot publish experiment reports' }
