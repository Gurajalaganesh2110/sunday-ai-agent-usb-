# SUNDAY Setup Script
# Run from E:\sunday\SUNDAY_USB\ in PowerShell
# Finds your downloaded files and puts them in the right folders

$ROOT = $PSScriptRoot
if (-not $ROOT) { $ROOT = Get-Location }

Write-Host "`n[SUNDAY] Auto-setup starting..." -ForegroundColor Cyan

# ── 1. Create proper __init__.py files (Python-safe, no BOM) ──────────────────
$dirs = @("ui", "vision", "memory", "logs")
foreach ($d in $dirs) {
    $path = Join-Path $ROOT $d
    New-Item -ItemType Directory -Path $path -Force | Out-Null
    $init = Join-Path $path "__init__.py"
    [System.IO.File]::WriteAllText($init, "")  # no BOM
    Write-Host "  [OK] $d\__init__.py" -ForegroundColor Green
}

# ── 2. Find downloaded files ──────────────────────────────────────────────────
$SearchDirs = @(
    "$env:USERPROFILE\Downloads",
    "$env:USERPROFILE\Desktop",
    "C:\Users\Public\Downloads",
    $ROOT
)

function Find-File($name) {
    foreach ($dir in $SearchDirs) {
        $p = Join-Path $dir $name
        if (Test-Path $p) { return $p }
    }
    return $null
}

# ── 3. Copy each file to its correct location ─────────────────────────────────
$jobs = @(
    @{ src = "dashboard_ui.py";      dst = "ui\dashboard.py"           },
    @{ src = "globe_dashboard.html"; dst = "ui\globe_dashboard.html"   },
    @{ src = "security.py";          dst = "vision\security.py"        }
)

$missing = @()
foreach ($job in $jobs) {
    $found = Find-File $job.src
    $target = Join-Path $ROOT $job.dst
    if ($found) {
        Copy-Item -Path $found -Destination $target -Force
        Write-Host "  [OK] $($job.src)  →  $($job.dst)" -ForegroundColor Green
    } else {
        Write-Host "  [!!] NOT FOUND: $($job.src)" -ForegroundColor Red
        $missing += $job.src
    }
}

# ── 4. Summary ────────────────────────────────────────────────────────────────
Write-Host ""
if ($missing.Count -eq 0) {
    Write-Host "[SUNDAY] All files placed. Run:  python sunday.py --dashboard" -ForegroundColor Cyan
} else {
    Write-Host "[SUNDAY] Missing files — download these from Claude and put in Downloads:" -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "         $_" -ForegroundColor Yellow }
    Write-Host ""
    Write-Host "         Then run this script again." -ForegroundColor Gray
}

# ── 5. Show final tree ────────────────────────────────────────────────────────
Write-Host ""
Write-Host "Current structure:" -ForegroundColor Gray
Get-ChildItem $ROOT -Recurse -Include "*.py","*.html","*.bat","*.json","*.txt" |
    Where-Object { $_.FullName -notlike "*__pycache__*" } |
    ForEach-Object {
        $rel = $_.FullName.Replace($ROOT.ToString(), "").TrimStart("\")
        $size = "{0,5} KB" -f [math]::Round($_.Length/1024,1)
        Write-Host "  $size  $rel" -ForegroundColor DarkGray
    }
Write-Host ""
