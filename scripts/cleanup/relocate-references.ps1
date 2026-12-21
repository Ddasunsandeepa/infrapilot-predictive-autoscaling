param([switch]$Execute)
. "$PSScriptRoot/../common.ps1"
$sourceRoot = [IO.Path]::GetFullPath($RepoRoot).TrimEnd('\')
$destinationRoot = [IO.Path]::GetFullPath('D:\reference-projects\InfraPilot').TrimEnd('\')
if ($sourceRoot -ne 'D:\projects\poc' -or $destinationRoot -ne 'D:\reference-projects\InfraPilot') {
    throw 'Unexpected source/destination boundary.'
}
for ($ancestor = $destinationRoot; $ancestor; $ancestor = Split-Path -Parent $ancestor) {
    if (Test-Path -LiteralPath (Join-Path $ancestor '.git')) { throw "Destination is inside Git repository: $ancestor" }
}
$names = @('day26','day27','day28','keda')
$inventory = @()
foreach ($name in $names) {
    $source = [IO.Path]::GetFullPath((Join-Path $sourceRoot $name))
    $destination = [IO.Path]::GetFullPath((Join-Path $destinationRoot $name))
    if ((Split-Path -Parent $source) -ne $sourceRoot -or (Split-Path -Parent $destination) -ne $destinationRoot) {
        throw 'Reference path escaped the approved boundary.'
    }
    if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw "Source missing: $source" }
    if (Test-Path -LiteralPath $destination) { throw "Refusing to overwrite existing destination: $destination" }
    $tracked = & git -C $sourceRoot ls-files -- $name
    if ($LASTEXITCODE -ne 0 -or $tracked) { throw "Reference is tracked or tracking check failed: $name" }
    $items = @(Get-ChildItem -LiteralPath $source -Recurse -Force)
    if (@($items | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count) {
        throw "Reference contains a reparse point; inspect before relocation: $name"
    }
    $files = @($items | Where-Object { -not $_.PSIsContainer } | ForEach-Object {
        [PSCustomObject]@{relative_path=$_.FullName.Substring($source.Length+1); bytes=$_.Length; sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash}
    })
    $inventory += [PSCustomObject]@{name=$name;source=$source;destination=$destination;files=$files}
    Write-Host "$name : $($files.Count) files; $source -> $destination"
}
$evidencePath = Join-Path $sourceRoot 'results/reference-relocation.json'
New-Item -ItemType Directory -Force (Split-Path -Parent $evidencePath) | Out-Null
$inventory | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $evidencePath -Encoding UTF8
if (-not $Execute) { Write-Host "Dry run complete. File hashes saved to $evidencePath"; return }
New-Item -ItemType Directory -Force $destinationRoot | Out-Null
foreach ($entry in $inventory) {
    Move-Item -LiteralPath $entry.source -Destination $entry.destination
    $actualFiles = @(Get-ChildItem -LiteralPath $entry.destination -Recurse -File -Force)
    if ($actualFiles.Count -ne $entry.files.Count) { throw "File count mismatch after relocation: $($entry.name)" }
    foreach ($file in $entry.files) {
        $actual = Join-Path $entry.destination $file.relative_path
        if (-not (Test-Path -LiteralPath $actual -PathType Leaf) -or
            (Get-Item -LiteralPath $actual).Length -ne $file.bytes -or
            (Get-FileHash -LiteralPath $actual -Algorithm SHA256).Hash -ne $file.sha256) {
            throw "Relocated file verification failed: $actual. References have not been deleted."
        }
    }
    Write-Host "Verified $($entry.name): all file hashes, names and lengths preserved."
}
Write-Host 'Reference relocation complete. No reference files were permanently deleted.'
