# Registers the GpuSwitcher scheduled task (runs at boot as SYSTEM) and starts it now. Run as admin.
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Script = Join-Path $Dir 'gpu-switcher.ps1'

Unregister-ScheduledTask -TaskName 'GpuSwitcher' -Confirm:$false -ErrorAction SilentlyContinue

$action    = New-ScheduledTaskAction -Execute 'powershell.exe' `
               -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Script`""
$trigger   = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = 'PT2M'   # wait 2 min after boot so the display driver/desktop finish initializing first
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
               -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName 'GpuSwitcher' -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Description 'Switches GPU core clock cap between efficient and boost modes based on sustained power draw.' | Out-Null
Start-ScheduledTask -TaskName 'GpuSwitcher'
"installed" | Set-Content (Join-Path $Dir 'install-result.txt')
