param([switch]$ConfirmDelete)
. "$PSScriptRoot/../common.ps1"
if (-not $ConfirmDelete) { throw 'Deletion requires -ConfirmDelete. Only cluster infrapilot will be deleted.' }
$reply = Read-Host 'Type infrapilot to permanently delete its local cluster'
if ($reply -cne 'infrapilot') { throw 'Deletion cancelled.' }
Invoke-Checked kind @('delete', 'cluster', '--name', 'infrapilot')
