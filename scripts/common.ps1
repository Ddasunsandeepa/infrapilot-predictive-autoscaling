$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$env:PATH = "$RepoRoot\.tools;$env:PATH"
$LocalContext = 'kind-infrapilot'
function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}
function Assert-LocalCluster {
    Invoke-Checked kubectl @('--context', $LocalContext, 'get', 'nodes')
    $nodes = & kubectl --context $LocalContext get nodes -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or @($nodes.items).Count -ne 1 -or $nodes.items[0].metadata.name -ne 'infrapilot-control-plane') {
        throw 'Expected the single-node kind infrapilot cluster. Refusing mutation.'
    }
}
