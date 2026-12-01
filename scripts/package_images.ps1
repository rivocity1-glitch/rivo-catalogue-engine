param(
    [Parameter(Mandatory = $true)]
    [string]$SourceFolder,

    [string]$OutputFolder = (Join-Path $PSScriptRoot "..\data\import\image-batches"),

    [ValidateRange(1, 100)]
    [int]$BatchSize = 100
)

$ErrorActionPreference = "Stop"

$source = (Resolve-Path -LiteralPath $SourceFolder).Path
New-Item -ItemType Directory -Force -Path $OutputFolder | Out-Null
$output = (Resolve-Path -LiteralPath $OutputFolder).Path

$extensions = @(".jpg", ".jpeg", ".png", ".webp")
$images = Get-ChildItem -LiteralPath $source -Recurse -File |
    Where-Object { $extensions -contains $_.Extension.ToLowerInvariant() } |
    Sort-Object FullName

if ($images.Count -eq 0) {
    throw "No supported JPG, PNG, or WebP images were found."
}

$batchNumber = 0
for ($offset = 0; $offset -lt $images.Count; $offset += $BatchSize) {
    $batchNumber++
    $end = [Math]::Min($offset + $BatchSize - 1, $images.Count - 1)
    $temp = Join-Path $env:TEMP ("rivo-image-batch-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $temp | Out-Null

    try {
        for ($i = $offset; $i -le $end; $i++) {
            $image = $images[$i]
            $relative = $image.FullName.Substring($source.Length).TrimStart([char[]]@("\", "/"))
            $destination = Join-Path $temp $relative
            $destinationDirectory = Split-Path -Parent $destination
            New-Item -ItemType Directory -Force -Path $destinationDirectory | Out-Null
            Copy-Item -LiteralPath $image.FullName -Destination $destination
        }

        $zipPath = Join-Path $output ("image-batch-{0:D4}.zip" -f $batchNumber)
        Compress-Archive -Path (Join-Path $temp "*") -DestinationPath $zipPath -CompressionLevel Optimal -Force
        Write-Host ("Created {0} ({1} images)" -f $zipPath, ($end - $offset + 1))
    }
    finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host ("Completed. {0} images packaged into {1} ZIP batches." -f $images.Count, $batchNumber)
