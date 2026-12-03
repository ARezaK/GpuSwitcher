# Hands all GPU fans back to the card's built-in automatic curve. Run as admin.
# (Used by uninstall.ps1; also handy on its own if fans ever seem stuck.)
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class NvmlFan {
    [DllImport("nvml.dll")] public static extern int nvmlInit_v2();
    [DllImport("nvml.dll")] public static extern int nvmlDeviceGetHandleByIndex_v2(uint i, out IntPtr h);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceGetNumFans(IntPtr h, out uint n);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceSetDefaultFanSpeed_v2(IntPtr h, uint fan);
}
'@
[void][NvmlFan]::nvmlInit_v2()
$h = [IntPtr]::Zero; [void][NvmlFan]::nvmlDeviceGetHandleByIndex_v2(0, [ref]$h)
$n = [uint32]0; [void][NvmlFan]::nvmlDeviceGetNumFans($h, [ref]$n)
for ($i = 0; $i -lt $n; $i++) { "fan $i -> automatic: nvml return $([NvmlFan]::nvmlDeviceSetDefaultFanSpeed_v2($h, [uint32]$i)) (0 = success)" }
