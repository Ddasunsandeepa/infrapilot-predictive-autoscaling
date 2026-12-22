$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$env:PATH = "$RepoRoot\.tools;$env:PATH"
$LocalContext = 'kind-infrapilot'
function Get-ProjectImage {
    param([string]$Component)
    $versions = Get-Content -LiteralPath "$RepoRoot/config/images.json" -Raw | ConvertFrom-Json
    $version = $versions.$Component
    if (-not $version -or $version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid image version for $Component" }
    return "infrapilot/${Component}:$version"
}
function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}
function Assert-LocalCluster {
    $configuration = & kubectl --context $LocalContext config view --minify -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or @($configuration.clusters).Count -ne 1) { throw 'Cannot resolve intended local context.' }
    $server = [Uri]$configuration.clusters[0].cluster.server
    if (-not $server.IsLoopback) { throw 'Expected a loopback kind API endpoint. Refusing to contact an external cluster.' }
    Invoke-Checked kubectl @('--context', $LocalContext, 'get', 'nodes')
    $nodes = & kubectl --context $LocalContext get nodes -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or @($nodes.items).Count -ne 1 -or $nodes.items[0].metadata.name -ne 'infrapilot-control-plane') {
        throw 'Expected the single-node kind infrapilot cluster. Refusing mutation.'
    }
}
