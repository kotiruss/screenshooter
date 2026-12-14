#requires -Version 5.1
<#
.SYNOPSIS
    Builds the portable Windows package of ScreenShoter.

.DESCRIPTION
    Runs the test suite (unless -SkipTests), builds a PyInstaller one-folder
    distribution, copies documentation/licences/config example next to the
    executable, optionally bundles the local OCR pack and produces
    dist\ScreenShoter-<version>-win64.zip.

.EXAMPLE
    .\packaging\build_portable.ps1

.EXAMPLE
    .\packaging\build_portable.ps1 -WithOcr

.EXAMPLE
    .\packaging\build_portable.ps1 -Python python -SkipTests
#>
[CmdletBinding()]
param(
    [switch]$WithOcr,
    [switch]$SkipTests,
    [string]$Python = "",
    [string]$TesseractDir = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
$Dist = Join-Path $Root "dist"
$Build = Join-Path $Root "build"
$AppDist = Join-Path $Dist "ScreenShoter"
$Spec = Join-Path $Root "packaging\ScreenShoter.spec"

function Resolve-Python {
    param([string]$Preferred)

    if ($Preferred) {
        if (-not (Test-Path $Preferred)) {
            throw "Python not found: $Preferred"
        }
        return (Resolve-Path $Preferred).Path
    }

    $venv = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venv) {
        return $venv
    }

    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    throw "Python was not found. Pass -Python <path> or create .venv first."
}

function Get-AppVersion {
    param([string]$PythonExe)
    Push-Location $Root
    try {
        $value = & $PythonExe -c "from src import version; print(version.__version__)"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to read src/version.py"
        }
        return $value.Trim()
    }
    finally {
        Pop-Location
    }
}

function Copy-ItemIfExists {
    param([string]$Source, [string]$Destination)
    if (Test-Path $Source) {
        Copy-Item -Path $Source -Destination $Destination -Force
    }
}

function Copy-ProjectDocs {
    param([string]$Target)

    $docs = Join-Path $Root "docs"

    foreach ($name in @(
        "LICENSE",
        "README.md",
        "config.example.json"
    )) {
        Copy-ItemIfExists (Join-Path $Root $name) $Target
    }

    foreach ($name in @(
        "THIRD_PARTY_NOTICES.md",
        "README.en.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "SECURITY.md"
    )) {
        Copy-ItemIfExists (Join-Path $docs $name) $Target
    }

    Copy-ItemIfExists (Join-Path $docs "CODE_OF_CONDUCT.md") $Target
}

function Copy-PythonLicences {
    param([string]$PythonExe, [string]$Target)

    $sitePackages = (& $PythonExe -c "import sysconfig; print(sysconfig.get_paths()['purelib'])").Trim()
    if (-not (Test-Path $sitePackages)) {
        Write-Warning "site-packages not found: $sitePackages"
        return
    }

    $wanted = @(
        "customtkinter", "darkdetect", "packaging", "pillow", "mss",
        "pystray", "six", "numpy", "opencv_python", "pytesseract"
    )

    $licenseRoot = Join-Path $Target "licenses"
    New-Item -ItemType Directory -Force -Path $licenseRoot | Out-Null

    foreach ($distInfo in Get-ChildItem -Path $sitePackages -Directory -Filter "*.dist-info") {
        $name = ($distInfo.Name -split "-")[0].ToLowerInvariant()
        if ($wanted -notcontains $name) {
            continue
        }

        $packageRoot = Join-Path $licenseRoot $name
        New-Item -ItemType Directory -Force -Path $packageRoot | Out-Null

        $licensesDir = Join-Path $distInfo.FullName "licenses"
        if (Test-Path $licensesDir) {
            Copy-Item -Path (Join-Path $licensesDir "*") -Destination $packageRoot -Recurse -Force
        }

        Get-ChildItem -Path $distInfo.FullName -File | Where-Object {
            $_.Name -match "^(LICENSE|COPYING|NOTICE|AUTHORS)"
        } | ForEach-Object {
            Copy-Item -Path $_.FullName -Destination $packageRoot -Force
        }
    }
}

function Copy-OcrBundle {
    param([string]$Source, [string]$Target)

    if (-not (Test-Path $Source)) {
        throw "OCR source not found: $Source. Put the tessdata folder in the project root, pass -TesseractDir, or omit -WithOcr."
    }

    # Two supported layouts:
    #   1. project\texdata  -> traineddata in the root, tesseract\ subfolder
    #   2. Tesseract install -> tesseract.exe in the root, tessdata\ subfolder
    if (Test-Path (Join-Path $Source "tesseract.exe")) {
        $tessRoot = $Source
        $dataRoot = Join-Path $Source "tessdata"
    } else {
        $tessRoot = Join-Path $Source "tesseract"
        $dataRoot = $Source
    }

    if (-not (Test-Path (Join-Path $tessRoot "tesseract.exe"))) {
        throw "tesseract.exe not found in $tessRoot"
    }

    $destination = Join-Path $Target "tessdata"
    $destinationExe = Join-Path $destination "tesseract"
    New-Item -ItemType Directory -Force -Path $destinationExe | Out-Null

    # Language data used by the app.
    Get-ChildItem -Path $dataRoot -Filter "*.traineddata" -File | ForEach-Object {
        Copy-Item -Path $_.FullName -Destination $destination -Force
    }

    # Runtime only: the executable and its DLLs. Training tools and HTML
    # documentation are intentionally skipped.
    Copy-Item -Path (Join-Path $tessRoot "tesseract.exe") -Destination $destinationExe -Force
    Get-ChildItem -Path $tessRoot -Filter "*.dll" -File | ForEach-Object {
        Copy-Item -Path $_.FullName -Destination $destinationExe -Force
    }

    # The project bundle may keep language data inside tesseract\tessdata.
    $innerData = Join-Path $tessRoot "tessdata"
    if ((Test-Path $innerData) -and ($innerData -ne $dataRoot)) {
        Get-ChildItem -Path $innerData -Filter "*.traineddata" -File | ForEach-Object {
            $innerTarget = Join-Path $destinationExe "tessdata"
            New-Item -ItemType Directory -Force -Path $innerTarget | Out-Null
            Copy-Item -Path $_.FullName -Destination $innerTarget -Force
        }
    }

    $docLicense = Join-Path $tessRoot "doc\LICENSE"
    if (Test-Path $docLicense) {
        $docTarget = Join-Path $destinationExe "doc"
        New-Item -ItemType Directory -Force -Path $docTarget | Out-Null
        Copy-Item -Path $docLicense -Destination $docTarget -Force
    }
}

$PythonExe = Resolve-Python -Preferred $Python
$Version = Get-AppVersion -PythonExe $PythonExe
Write-Host "ScreenShoter $Version"
Write-Host "Python: $PythonExe"

if (-not $SkipTests) {
    Write-Host "Running tests..."
    & $PythonExe -m pytest -q
    if ($LASTEXITCODE -ne 0) {
        throw "Tests failed. Fix them or pass -SkipTests."
    }
}

Write-Host "Cleaning dist and build..."
foreach ($path in @($Dist, $Build)) {
    if (Test-Path $path) {
        Remove-Item -Path $path -Recurse -Force
    }
}

Write-Host "Building with PyInstaller..."
& $PythonExe -m PyInstaller --noconfirm --clean --distpath $Dist --workpath $Build $Spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed."
}

if (-not (Test-Path $AppDist)) {
    throw "Expected build output not found: $AppDist"
}

Write-Host "Copying documentation and licences..."
Copy-ProjectDocs -Target $AppDist
Copy-PythonLicences -PythonExe $PythonExe -Target $AppDist

if ($WithOcr) {
    $ocrSource = if ($TesseractDir) { $TesseractDir } else { Join-Path $Root "tessdata" }
    Write-Host "Bundling OCR from $ocrSource..."
    Copy-OcrBundle -Source $ocrSource -Target $AppDist
}

$zipPath = Join-Path $Dist ("ScreenShoter-{0}-win64.zip" -f $Version)
if (Test-Path $zipPath) {
    Remove-Item -Path $zipPath -Force
}

Write-Host "Creating archive: $zipPath"
Compress-Archive -Path $AppDist -DestinationPath $zipPath -CompressionLevel Optimal

$sizeMb = (Get-Item $zipPath).Length / 1MB
Write-Host ("Done: {0} ({1:N1} MB)" -f $zipPath, $sizeMb)
