# Stops and removes the GpuSwitcher task and restores stock GPU settings:
# 600W power limit, no clock cap, no clock offsets, fans on the card's automatic curve. Run as admin.
Stop-ScheduledTask -TaskName 'GpuSwitcher' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'GpuSwitcher' -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like '*gpu-switcher.ps1*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
& 'C:\Windows\System32\nvidia-smi.exe' -rgc
& 'C:\Windows\System32\nvidia-smi.exe' -pl 600
& (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'restore-fans.ps1')
# Clock offsets reset to 0 on reboot (they are not persistent); reboot after uninstalling to clear them.
