# Stops ThinkOS: only the server that runs from the folder of this script.
# Never "whoever holds the port" and never "any python running main.py": a Javis OS install, or a second
# ThinkOS, can live on the same computer. ASCII only: PowerShell 5.1 reads this file in the ANSI code page.
$root = $PSScriptRoot.TrimEnd('\')
$killed = $false

function Get-ServerPort {
  $v = $env:JAVIS_PORT
  $envFile = Join-Path $root ".env"
  if (-not $v -and (Test-Path -LiteralPath $envFile)) {
    $line = Get-Content -LiteralPath $envFile | Where-Object { $_ -match '^\s*JAVIS_PORT\s*=' } | Select-Object -Last 1
    if ($line) { $v = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'") }
  }
  $n = 0
  if ([int]::TryParse("$v", [ref]$n)) { return $n }
  return 7787
}

function Test-Contains([string]$Text, [string]$Part) {
  return $Text.Replace('/', '\').IndexOf($Part, [StringComparison]::OrdinalIgnoreCase) -ge 0
}

function Stop-Server([int]$ProcessId) {
  Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
  Write-Host "  - Da tat ThinkOS (PID $ProcessId)"
  $script:killed = $true
}

# The python of a venv only launches the real one as a CHILD, and the child holds the port. Both carry the same
# command line, so look at that and not at the path of the .exe.
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
  Where-Object { Test-Contains "$($_.CommandLine)" "$root\server\main.py" } |
  ForEach-Object { Stop-Server $_.ProcessId }

# A server started by hand (python -m uvicorn main:app) has no path in its command line: it is ours when it, or the
# launcher above it, is the python of this folder.
$port = Get-ServerPort
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$_" -ErrorAction SilentlyContinue
    if ($p) {
      $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)" -ErrorAction SilentlyContinue
      $ours = @($p, $parent) | Where-Object {
        $_ -and "$($_.ExecutablePath)".StartsWith("$root\.venv\", [StringComparison]::OrdinalIgnoreCase)
      }
      if ($ours) { Stop-Server $p.ProcessId }
      elseif (-not $p.ExecutablePath -and -not $p.CommandLine) {
        Write-Host "  [!] Cong $port do PID $($p.ProcessId) giu, chay bang quyen khac nen khong doc duoc no la gi."
        Write-Host "      Neu do la ThinkOS bat bang quyen Administrator thi tat bang cua so Administrator."
      }
      else { Write-Host "  [!] Cong $port dang do chuong trinh khac giu: $($p.Name) (PID $($p.ProcessId)). Khong dung toi no." }
    }
  }
if (-not $killed) { Write-Host '  (Khong thay ThinkOS nao dang chay)' }
# Stopped on purpose: tell javis-watchdog.ps1 to leave it down. start-javis.vbs removes this file right
# after its own stop step, so a restart through start-javis.vbs never leaves the watchdog silenced.
$stateDir = $env:JAVIS_STATE_DIR
if (-not $stateDir) { $stateDir = Join-Path $root "server" }
try { Set-Content -Path (Join-Path $stateDir "stopped-on-purpose") -Value (Get-Date -Format s) -Encoding ASCII -ErrorAction Stop } catch { }
exit 0
