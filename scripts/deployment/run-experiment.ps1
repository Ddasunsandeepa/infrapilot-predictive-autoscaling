param(
    [ValidateSet('fixed','cpu','reactive','hybrid')][string[]]$Modes = @('fixed','cpu','reactive','hybrid'),
    [ValidateRange(1,10)][int]$Repetitions = 2,
    [ValidateRange(10,600)][int]$Duration = 90,
    [ValidateRange(1,100)][int]$PeakRps = 32,
    [ValidateRange(10,1800)][int]$WarmupSeconds = 90,
    [ValidateRange(5,600)][int]$RecoverySeconds = 60,
    [Parameter(Mandatory=$true)][double]$CapacityPerPod,
    [Parameter(Mandatory=$true)][string]$CalibrationEvidence,
    [ValidateSet('constant','ramp','periodic','spike','random','sustained','recovery')][string]$Scenario = 'recovery',
    [int]$Seed = 42,
    [ValidateRange(0,1000)][int]$DelayMs = 500,
    [ValidateRange(0,100000)][int]$CpuIterations = 100000
)
. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$python = Join-Path $RepoRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the documented project .venv before benchmarking.' }
$arguments = @("$RepoRoot/scripts/verification/phase2_benchmark.py", '--repetitions', $Repetitions, '--duration', $Duration,
    '--warmup', $WarmupSeconds, '--recovery', $RecoverySeconds, '--peak-rps', $PeakRps, '--seed', $Seed,
    '--capacity-per-pod', $CapacityPerPod, '--calibration-evidence', $CalibrationEvidence,
    '--scenario', $Scenario, '--delay-ms', $DelayMs, '--cpu-iterations', $CpuIterations, '--modes') + $Modes
Invoke-Checked $python $arguments
