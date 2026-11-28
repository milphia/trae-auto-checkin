$ErrorActionPreference = "Stop"

$LatestApi = "https://api.github.com/repos/milphia/trae-auto-checkin/releases/latest"
$WorkDir = Join-Path $env:TEMP ("trae-auto-checkin-update-" + [guid]::NewGuid().ToString("N"))
$DownloadFile = Join-Path $WorkDir "trae-auto-checkin.zip"
$ExtractDir = Join-Path $WorkDir "extract"
$SourceDir = Join-Path $ExtractDir "trae-auto-checkin"

try {
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
    Write-Host "Downloading latest Release..."
    $latest = Invoke-RestMethod -Uri $LatestApi -Headers @{Accept="application/vnd.github+json"} -UseBasicParsing
    $asset = @($latest.assets) | Where-Object { $_.name -eq "trae-auto-checkin.zip" } | Select-Object -First 1
    if (-not $asset.browser_download_url) { throw "Latest Release does not contain trae-auto-checkin.zip" }
    $downloadUrl = $asset.browser_download_url
    Invoke-WebRequest -Uri $downloadUrl -OutFile $DownloadFile -UseBasicParsing

    Write-Host "Extracting update..."
    Expand-Archive -LiteralPath $DownloadFile -DestinationPath $ExtractDir -Force
    if (-not (Test-Path -LiteralPath $SourceDir)) {
        throw "Unexpected Release package structure"
    }

    foreach ($file in @("checkin.py", "trae_alert.py", "install.bat", "uninstall.bat", "install-windows.ps1", "uninstall-windows.ps1", "README.md", "LICENSE")) {
        $source = Join-Path $SourceDir $file
        if (-not (Test-Path -LiteralPath $source)) { throw "Missing file in Release package: $file" }
        Copy-Item -LiteralPath $source -Destination (Join-Path $PSScriptRoot $file) -Force
    }
    Write-Host "Files updated."
}
finally {
    Remove-Item -LiteralPath $WorkDir -Recurse -Force -ErrorAction SilentlyContinue
}
