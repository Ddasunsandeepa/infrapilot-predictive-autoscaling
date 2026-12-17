param([switch]$RequirePlatform, [switch]$CheckCluster)
. "$PSScriptRoot/../common.ps1"
$missing = @()
foreach ($tool in @('python', 'git', 'docker', 'kubectl', 'kind', 'helm', 'terraform', 'node', 'npm')) {
    $entry = Get-Command $tool -ErrorAction SilentlyContinue
    if ($entry) { Write-Host "$tool : $($entry.Source)" } else { Write-Host "$tool : MISSING"; $missing += $tool }
}
Invoke-Checked python @('--version')
Invoke-Checked git @('--version')
Invoke-Checked docker @('version')
Invoke-Checked kubectl @('version', '--client=true')
if ($RequirePlatform -and ($missing -contains 'kind' -or $missing -contains 'helm')) {
    throw 'Install missing kind/Helm tools; see docs/environment.md.'
}
if ($CheckCluster) { Assert-LocalCluster }
