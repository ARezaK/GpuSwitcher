# Restarts the GpuSwitcher task so a new version of gpu-switcher.ps1 takes effect. Run as admin.
Stop-ScheduledTask -TaskName 'GpuSwitcher' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like '*gpu-switcher.ps1*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-Process nvidia-smi -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-ScheduledTask -TaskName 'GpuSwitcher'
