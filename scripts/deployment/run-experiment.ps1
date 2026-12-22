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
    [ValidateRange(0,100000)][int]$CpuIterations = 100000,
    [ValidateRange(30,1800)][int]$PeriodSeconds = 600
)
. "$PSScriptRoot/../common.ps1"
Assert-LocalCluster
$python = Join-Path $RepoRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the documented project .venv before benchmarking.' }
$arguments = @("$RepoRoot/scripts/verification/phase2_benchmark.py", '--repetitions', $Repetitions, '--duration', $Duration,
    '--warmup', $WarmupSeconds, '--recovery', $RecoverySeconds, '--peak-rps', $PeakRps, '--seed', $Seed,
    '--capacity-per-pod', $CapacityPerPod, '--calibration-evidence', $CalibrationEvidence,
    '--scenario', $Scenario, '--delay-ms', $DelayMs, '--cpu-iterations', $CpuIterations, '--period-seconds', $PeriodSeconds, '--modes') + $Modes
# A laptop entering Modern Standby froze a 2026-12-22 run mid-trial. Hold a
# keep-awake request (system + display) only while the benchmark runs; no power
# settings are changed and the request ends with this process.
Add-Type -Namespace InfraPilot -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$continuous = [uint32]2147483648
[void][InfraPilot.Power]::SetThreadExecutionState($continuous -bor [uint32]3)
try {
    Invoke-Checked $python $arguments
} finally {
    [void][InfraPilot.Power]::SetThreadExecutionState($continuous)
}
