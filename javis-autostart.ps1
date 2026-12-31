# ============================================================
# ThinkOS - tu khoi dong cung Windows (ban sao cua bin/javis-autostart.sh ben Mac).
# Goi qua javis-autostart.bat, dung goi truc tiep tru khi biet minh dang lam gi.
#
# Cach lam (0.306.0): ghi DUNG muc ma dashboard bat/tat (HKCU\...\Run, ten "ThinkOS",
# khong can quyen admin), tro vao `wscript start-javis.vbs /open`: dang nhap may la server
# tu chay NEN roi tu mo dashboard trong cua so rieng. install.ps1 goi file nay mac dinh.
# Muc tu khoi dong va shortcut trong thu muc Startup la cua ban Javis cung may (neu co): khong dung toi.
# ============================================================
param([string]$Action = "status")

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$RunKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$Approved = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
$Name = "ThinkOS"                                  # khop _AUTOSTART_NAME trong server/main.py

switch ($Action.ToLower()) {
  "install" {
    $vbs = Join-Path $Root "start-javis.vbs"
    if (-not (Test-Path $vbs)) {
      Write-Host "Khong thay start-javis.vbs canh script nay - dat javis-autostart.ps1 o goc thu muc ThinkOS."
      exit 1
    }
    # Cung chuoi voi _autostart_command() trong server/main.py, de dashboard bao "Bat" chu khong bao "duong dan cu".
    $cmd = "wscript.exe //nologo `"$vbs`" /open"
    if (-not (Test-Path $RunKey)) { New-Item -Path $RunKey -Force | Out-Null }
    Set-ItemProperty -Path $RunKey -Name $Name -Value $cmd
    # Task Manager tat muc nay bang mot co rieng; bat lai thi go co do (giong nut trong dashboard).
    try {
      $raw = (Get-ItemProperty -Path $Approved -Name $Name -ErrorAction Stop).$Name
      if ($raw -and ($raw[0] -band 1)) {
        Set-ItemProperty -Path $Approved -Name $Name -Value ([byte[]](2,0,0,0,0,0,0,0,0,0,0,0))
      }
    } catch { }
    Write-Host "Da bat tu khoi dong cung Windows: dang nhap may la ThinkOS tu chay va tu mo dashboard."
    Write-Host "Tat: javis-autostart.bat uninstall (hoac nut trong dashboard, trang Cai dat)."
  }
  "uninstall" {
    Remove-ItemProperty -Path $RunKey -Name $Name -ErrorAction SilentlyContinue
    Write-Host "Da tat tu khoi dong cung Windows."
  }
  default {
    $val = (Get-ItemProperty -Path $RunKey -Name $Name -ErrorAction SilentlyContinue).$Name
    if ($val) {
      Write-Host "DANG bat tu khoi dong: $val"
    } else {
      Write-Host "CHUA bat tu khoi dong. Bat bang: javis-autostart.bat install"
    }
  }
}
