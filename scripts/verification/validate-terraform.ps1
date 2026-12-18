. "$PSScriptRoot/../common.ps1"
Invoke-Checked terraform @('fmt', '-check', '-recursive', "$RepoRoot/infrastructure/terraform")
foreach ($root in @('bootstrap','environments/dev','environments/staging')) {
    $directory = "$RepoRoot/infrastructure/terraform/$root"
    Invoke-Checked terraform @("-chdir=$directory", 'init', '-backend=false', '-input=false')
    Invoke-Checked terraform @("-chdir=$directory", 'validate')
}
