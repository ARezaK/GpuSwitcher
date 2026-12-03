# GPU mode switcher: efficient by default, boosts during sustained heavy (prompt-processing) load.
# Runs as SYSTEM via the "GpuSwitcher" scheduled task.
# Settings live in config.json next to this script and are re-read automatically when the file changes
# (no restart needed). Set "mode" to "manual" to pin "manual_cap_mhz" (used for benchmarking).

$Dir     = Split-Path -Parent $MyInvocation.MyCommand.Path
$Log     = Join-Path $Dir 'switcher.log'
$CfgPath = Join-Path $Dir 'config.json'
$Smi     = 'C:\Windows\System32\nvidia-smi.exe'

$Defaults = [ordered]@{
    mode              = 'auto'   # auto | manual
    power_limit_w     = 500      # efficient + manual modes
    boost_power_limit_w = 600    # boost mode
    efficient_cap_mhz = 2400
    boost_cap_mhz     = 2900
    boost_enter_w     = 150      # window avg above this while efficient -> boost
    boost_exit_w      = 120      # window avg below this while boosted  -> efficient
    window_sec        = 30
    manual_cap_mhz    = 1800
    core_offset_mhz   = 0        # V/F curve offset (driver range -1000..1000)
    mem_offset_mhz    = 0        # memory offset (driver range -2000..6000)
    fan_mode          = 'auto'   # auto = card's built-in curve | curve = fan_curve below
    fan_curve         = @(@(40,30), @(50,40), @(60,55), @(70,70), @(75,80), @(80,90), @(85,100))  # [tempC, fan%]
}

# NVML clock-offset API (nvml.dll ships with the driver in System32).
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class Nvml {
    [StructLayout(LayoutKind.Sequential)]
    public struct ClockOffset { public uint version; public int type; public int pstate;
                                public int offset; public int min; public int max; }
    [DllImport("nvml.dll")] public static extern int nvmlInit_v2();
    [DllImport("nvml.dll")] public static extern int nvmlDeviceGetHandleByIndex_v2(uint i, out IntPtr h);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceGetClockOffsets(IntPtr h, ref ClockOffset o);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceSetClockOffsets(IntPtr h, ref ClockOffset o);
    static IntPtr dev = IntPtr.Zero;
    static IntPtr Dev() {
        if (dev == IntPtr.Zero) { nvmlInit_v2(); nvmlDeviceGetHandleByIndex_v2(0, out dev); }
        return dev;
    }
    static ClockOffset Make(int type, int pstate) {
        var o = new ClockOffset(); o.version = (uint)Marshal.SizeOf(typeof(ClockOffset)) | (1u << 24);
        o.type = type; o.pstate = pstate; return o;
    }
    // type: 0 = graphics, 2 = memory. Clamps to the driver-reported range. Returns "ret:applied".
    public static string Set(int type, int pstate, int mhz) {
        var o = Make(type, pstate);
        int r = nvmlDeviceGetClockOffsets(Dev(), ref o);
        if (r != 0) return "get-err " + r;
        o.offset = Math.Max(o.min, Math.Min(o.max, mhz));
        r = nvmlDeviceSetClockOffsets(Dev(), ref o);
        var chk = Make(type, pstate); nvmlDeviceGetClockOffsets(Dev(), ref chk);
        return r + ":" + chk.offset;
    }
    [DllImport("nvml.dll")] public static extern int nvmlDeviceGetNumFans(IntPtr h, out uint n);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceSetFanSpeed_v2(IntPtr h, uint fan, uint pct);
    [DllImport("nvml.dll")] public static extern int nvmlDeviceSetDefaultFanSpeed_v2(IntPtr h, uint fan);
    // Sets every fan to pct (manual control). Returns nvml return codes per fan.
    public static string SetFans(int pct) {
        uint n; nvmlDeviceGetNumFans(Dev(), out n); var s = "";
        for (uint i = 0; i < n; i++) s += nvmlDeviceSetFanSpeed_v2(Dev(), i, (uint)pct) + " ";
        return s.Trim();
    }
    // Hands every fan back to the card's built-in automatic curve.
    public static string FansAuto() {
        uint n; nvmlDeviceGetNumFans(Dev(), out n); var s = "";
        for (uint i = 0; i < n; i++) s += nvmlDeviceSetDefaultFanSpeed_v2(Dev(), i) + " ";
        return s.Trim();
    }
}
'@

function Write-Log($msg) {
    $line = '{0}  {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -Path $Log -Value $line
    if ((Get-Item $Log).Length -gt 1MB) {
        Get-Content $Log -Tail 2000 | Set-Content "$Log.tmp"; Move-Item "$Log.tmp" $Log -Force
    }
}

function Clamp([object]$v, [int]$lo, [int]$hi, [int]$fallback) {
    $n = 0
    if (-not [int]::TryParse([string]$v, [ref]$n)) { return $fallback }
    return [Math]::Min($hi, [Math]::Max($lo, $n))
}

# Strict validation: only known keys, only integers in hardware-safe ranges.
function Read-Config {
    $raw = $null
    try { $raw = Get-Content $CfgPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop }
    catch { Write-Log "config.json unreadable ($($_.Exception.Message)); keeping previous settings"; return $null }
    $c = [ordered]@{}
    $c.mode              = if ($raw.mode -eq 'manual') { 'manual' } else { 'auto' }
    $c.power_limit_w     = Clamp $raw.power_limit_w     150 600  $Defaults.power_limit_w
    $c.boost_power_limit_w = Clamp $raw.boost_power_limit_w 150 600 $Defaults.boost_power_limit_w
    $c.efficient_cap_mhz = Clamp $raw.efficient_cap_mhz 210 3090 $Defaults.efficient_cap_mhz
    $c.boost_cap_mhz     = Clamp $raw.boost_cap_mhz     210 3090 $Defaults.boost_cap_mhz
    $c.boost_enter_w     = Clamp $raw.boost_enter_w     50  600  $Defaults.boost_enter_w
    $c.boost_exit_w      = Clamp $raw.boost_exit_w      50  600  $Defaults.boost_exit_w
    $c.window_sec        = Clamp $raw.window_sec        5   600  $Defaults.window_sec
    $c.manual_cap_mhz    = Clamp $raw.manual_cap_mhz    210 3090 $Defaults.manual_cap_mhz
    $c.core_offset_mhz   = Clamp $raw.core_offset_mhz   -1000 1000 $Defaults.core_offset_mhz
    $c.mem_offset_mhz    = Clamp $raw.mem_offset_mhz    -2000 6000 $Defaults.mem_offset_mhz
    $c.fan_mode          = if ($raw.fan_mode -eq 'curve') { 'curve' } else { 'auto' }
    $c.fan_curve         = $Defaults.fan_curve
    # Curve must be >=2 [temp, pct] points with rising temps; pct clamped to 30..100. Otherwise use default curve.
    try {
        $pts = @($raw.fan_curve | ForEach-Object { ,@((Clamp $_[0] 0 110 -1), (Clamp $_[1] 30 100 -1)) })
        $okCurve = $pts.Count -ge 2
        for ($i = 0; $i -lt $pts.Count; $i++) {
            if ($pts[$i][0] -lt 0 -or $pts[$i][1] -lt 0) { $okCurve = $false }
            if ($i -gt 0 -and $pts[$i][0] -le $pts[$i-1][0]) { $okCurve = $false }
        }
        if ($okCurve) { $c.fan_curve = $pts } elseif ($raw.fan_curve) { Write-Log "fan_curve invalid; using default curve" }
    } catch { Write-Log "fan_curve invalid; using default curve" }
    return $c
}

# Linear interpolation on the curve; below first point -> first pct, above last -> last pct.
function Curve-Pct($curve, [double]$t) {
    if ($t -le $curve[0][0]) { return $curve[0][1] }
    for ($i = 1; $i -lt $curve.Count; $i++) {
        if ($t -le $curve[$i][0]) {
            $a = $curve[$i-1]; $b = $curve[$i]
            return [int][Math]::Round($a[1] + ($b[1] - $a[1]) * ($t - $a[0]) / ($b[0] - $a[0]))
        }
    }
    return $curve[-1][1]
}

$script:fanPct = -1; $script:fanLogged = -100
function Update-Fans([double]$temp) {
    if ($cfg.fan_mode -ne 'curve') { return }
    $want = Curve-Pct $cfg.fan_curve $temp
    if ($script:fanPct -ge 0 -and $want -lt $script:fanPct) { $want = $script:fanPct - 1 }  # ramp down 1%/s; up instantly
    if ($want -eq $script:fanPct) { return }
    $r = [Nvml]::SetFans($want)
    $script:fanPct = $want
    if ([Math]::Abs($want - $script:fanLogged) -ge 10 -or $r -match '[1-9]') {
        Write-Log ("fans -> {0}% at {1}C (nvml {2})" -f $want, $temp, $r); $script:fanLogged = $want
    }
}

function Fans-Auto([string]$why) {
    $r = [Nvml]::FansAuto(); $script:fanPct = -1; $script:fanLogged = -100
    Write-Log ("fans -> card automatic ({0}) (nvml {1})" -f $why, $r)
}

# Applies offsets to P0-P2 (compute workloads may run in P1/P2). Result per pstate is "nvmlReturn:offsetNowSet".
function Apply-Offsets([int]$core, [int]$mem) {
    $res = foreach ($p in 0, 1, 2) {
        "P{0} core {1} mem {2}" -f $p, [Nvml]::Set(0, $p, $core), [Nvml]::Set(2, $p, $mem)
    }
    Write-Log ("offsets requested core {0:+0;-0;0} / mem {1:+0;-0;0} -> {2}" -f $core, $mem, ($res -join ' | '))
}

function Apply-Cap([int]$cap, [string]$why) {
    $out = & $Smi -lgc "210,$cap" 2>&1 | Out-String
    Write-Log ("-> {0} (core cap {1} MHz)  {2}" -f $why, $cap, ($out.Trim() -replace '\s+', ' '))
}

function Apply-Power([int]$w) {
    $out = & $Smi -pl $w 2>&1 | Out-String
    Write-Log ("power limit: " + ($out.Trim() -replace '\s+', ' '))
}

if (-not (Test-Path $CfgPath)) { $Defaults | ConvertTo-Json | Set-Content $CfgPath }

Write-Log "=== switcher starting ==="
$cfg = Read-Config; if (-not $cfg) { $cfg = $Defaults }
$cfgStamp = (Get-Item $CfgPath).LastWriteTimeUtc
Apply-Power $cfg.power_limit_w
Apply-Offsets $cfg.core_offset_mhz $cfg.mem_offset_mhz
$state = 'efficient'
if ($cfg.mode -eq 'manual') { Apply-Cap $cfg.manual_cap_mhz 'MANUAL' } else { Apply-Cap $cfg.efficient_cap_mhz 'EFFICIENT' }

$samples = New-Object System.Collections.Generic.Queue[double]
if ($cfg.fan_mode -ne 'curve') { Fans-Auto 'fan_mode=auto' }

try {
while ($true) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Smi
    $psi.Arguments = '--query-gpu=power.draw,temperature.gpu --format=csv,noheader,nounits -lms 1000'
    $psi.RedirectStandardOutput = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $proc = [System.Diagnostics.Process]::Start($psi)

    while (-not $proc.HasExited) {
        $line = $proc.StandardOutput.ReadLine()
        if ($null -eq $line) { break }

        # Hot-reload config when the file changes.
        $stamp = (Get-Item $CfgPath -ErrorAction SilentlyContinue).LastWriteTimeUtc
        if ($stamp -and $stamp -ne $cfgStamp) {
            $cfgStamp = $stamp
            $new = Read-Config
            if ($new) {
                Write-Log ("config reloaded: " + (($new.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' '))
                if ($state -eq 'boost' -or $new.power_limit_w -ne $cfg.power_limit_w) { Apply-Power $new.power_limit_w }
                if ($new.core_offset_mhz -ne $cfg.core_offset_mhz -or $new.mem_offset_mhz -ne $cfg.mem_offset_mhz) {
                    Apply-Offsets $new.core_offset_mhz $new.mem_offset_mhz
                }
                $fanWas = $cfg.fan_mode
                $cfg = $new; $samples.Clear(); $state = 'efficient'
                if ($cfg.mode -eq 'manual') { Apply-Cap $cfg.manual_cap_mhz 'MANUAL' } else { Apply-Cap $cfg.efficient_cap_mhz 'EFFICIENT' }
                if ($fanWas -eq 'curve' -and $cfg.fan_mode -ne 'curve') { Fans-Auto 'fan_mode=auto' }
                $script:fanPct = -1   # re-apply curve from scratch
            }
        }

        $parts = $line.Split(',')
        $w = 0.0; $t = 0.0
        if ($parts.Count -lt 2 -or -not [double]::TryParse($parts[0].Trim(), [ref]$w) -or
            -not [double]::TryParse($parts[1].Trim(), [ref]$t)) { continue }
        Update-Fans $t                                  # fans run in every mode, including manual
        if ($cfg.mode -eq 'manual') { continue }
        $samples.Enqueue($w)
        while ($samples.Count -gt $cfg.window_sec) { [void]$samples.Dequeue() }
        if ($samples.Count -lt $cfg.window_sec) { continue }

        $avg = ($samples | Measure-Object -Average).Average
        if ($state -eq 'efficient' -and $avg -gt $cfg.boost_enter_w) {
            Write-Log ("{0}s avg {1:N0}W > {2}W" -f $cfg.window_sec, $avg, $cfg.boost_enter_w)
            $state = 'boost'; Apply-Power $cfg.boost_power_limit_w; Apply-Cap $cfg.boost_cap_mhz 'BOOST'; $samples.Clear()
        } elseif ($state -eq 'boost' -and $avg -lt $cfg.boost_exit_w) {
            Write-Log ("{0}s avg {1:N0}W < {2}W" -f $cfg.window_sec, $avg, $cfg.boost_exit_w)
            $state = 'efficient'; Apply-Power $cfg.power_limit_w; Apply-Cap $cfg.efficient_cap_mhz 'EFFICIENT'; $samples.Clear()
        }
    }
    Write-Log "nvidia-smi monitor exited; restarting in 5s"
    if ($cfg.fan_mode -eq 'curve') { Fans-Auto 'no temperature readings' }   # never leave fans fixed blind
    Start-Sleep -Seconds 5
}
} finally {
    Fans-Auto 'switcher exiting'
}
