param([switch]$IncludeTerraform)
. "$PSScriptRoot/../common.ps1"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$toolsPath = Join-Path $RepoRoot '.tools'
New-Item -ItemType Directory -Force $toolsPath | Out-Null
function Get-VerifiedDownload {
    param([string]$Url,[string]$ChecksumUrl,[string]$FileName,[string]$ChecksumPattern)
    $destination = Join-Path $toolsPath $FileName
    $stagedDownload = "$destination.download"
    $checksumPath = "$destination.sha256"
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $stagedDownload -TimeoutSec 120
    Invoke-WebRequest -UseBasicParsing -Uri $ChecksumUrl -OutFile $checksumPath -TimeoutSec 60
    $lines = @(Get-Content -LiteralPath $checksumPath | Where-Object { $_ -match $ChecksumPattern })
    if ($lines.Count -ne 1) { throw "Expected exactly one SHA256 checksum for $FileName" }
    $expectedHash = ($lines[0] -split '\s+')[0].ToLowerInvariant()
    $actualHash = (Get-FileHash -LiteralPath $stagedDownload -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($expectedHash -notmatch '^[a-f0-9]{64}$' -or $actualHash -ne $expectedHash) {
        throw "SHA256 verification failed for $FileName"
    }
    # Never expose a partially downloaded executable to concurrent verification.
    Move-Item -LiteralPath $stagedDownload -Destination $destination -Force
    Write-Host "Verified SHA256 $FileName : $actualHash"
    return $destination
}
$null = Get-VerifiedDownload 'https://github.com/kubernetes-sigs/kind/releases/download/v0.27.0/kind-windows-amd64' 'https://github.com/kubernetes-sigs/kind/releases/download/v0.27.0/kind-windows-amd64.sha256sum' 'kind.exe' '^[a-fA-F0-9]{64}'
$null = Get-VerifiedDownload 'https://dl.k8s.io/release/v1.32.8/bin/windows/amd64/kubectl.exe' 'https://dl.k8s.io/release/v1.32.8/bin/windows/amd64/kubectl.exe.sha256' 'kubectl.exe' '^[a-fA-F0-9]{64}'
$helmArchive = Get-VerifiedDownload 'https://get.helm.sh/helm-v3.17.3-windows-amd64.zip' 'https://get.helm.sh/helm-v3.17.3-windows-amd64.zip.sha256sum' 'helm.zip' '^[a-fA-F0-9]{64}'
Expand-Archive -LiteralPath $helmArchive -DestinationPath "$toolsPath/helm-unpacked" -Force
Copy-Item -LiteralPath "$toolsPath/helm-unpacked/windows-amd64/helm.exe" -Destination "$toolsPath/helm.exe" -Force
if ($IncludeTerraform) {
    $terraformArchive = Get-VerifiedDownload 'https://releases.hashicorp.com/terraform/1.11.4/terraform_1.11.4_windows_amd64.zip' 'https://releases.hashicorp.com/terraform/1.11.4/terraform_1.11.4_SHA256SUMS' 'terraform.zip' 'terraform_1\.11\.4_windows_amd64\.zip$'
    Expand-Archive -LiteralPath $terraformArchive -DestinationPath $toolsPath -Force
}
Invoke-Checked kind @('version')
Invoke-Checked kubectl @('version', '--client=true')
Invoke-Checked helm @('version', '--short')
if ($IncludeTerraform) { Invoke-Checked terraform @('version') }
