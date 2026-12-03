# Sets how long after boot the GpuSwitcher task waits before applying GPU settings. Run as admin.
# Usage: set-startup-delay.ps1 [-Minutes 2]
param([int]$Minutes = 2)
$t = Get-ScheduledTask -TaskName 'GpuSwitcher' -ErrorAction Stop
$t.Triggers[0].Delay = "PT${Minutes}M"
Set-ScheduledTask -InputObject $t | Out-Null
$now = (Get-ScheduledTask -TaskName 'GpuSwitcher').Triggers[0].Delay
"GpuSwitcher startup delay is now: $now" | Set-Content (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'startup-delay-result.txt')
