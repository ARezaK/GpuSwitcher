# GpuSwitcher

Tunes the RTX PRO 6000 Blackwell for local AI work. It runs in the background as the
**GpuSwitcher** scheduled task (as SYSTEM, starting **2 minutes after boot** so the display driver
and desktop finish initializing first), and logs every change to `switcher.log`.

> **Note:** the clock offsets, power limits and fan curve in `config.json` were tuned and stability-tested on
> one specific card. Every card overclocks differently. If you use this on your own GPU, start with offsets at
> `0`, raise them gradually, and run `tests/soak_known.py` before trusting them. Overclocking is at your own risk.

## What it changes vs. stock

| Setting | Stock (NVIDIA default) | GpuSwitcher |
|---|---|---|
| Power limit | 600 W | 500 W (efficient) / 600 W (boost) |
| Core clock cap | none (boosts to ~2,830 MHz) | 2,400 MHz (efficient) / 2,900 MHz (boost) |
| Core clock offset | 0 | +250 (reduced from +1000 after a GPU hang, see Incidents below) |
| Memory clock offset | 0 (13,365 MHz) | +6000 (16,365 MHz) |
| Fans | card's automatic curve (max ~50% in testing) | custom curve, see below |

**Modes:** *Efficient* is the default (idle and short work). After **30 s** of sustained load
(30-s average power > `boost_enter_w`) it switches to *Boost*; when the 30-s average drops
below `boost_exit_w` it goes back to efficient.

## Changing settings

Edit `config.json` and save. Changes apply within about 1 second, with no restart or admin
prompt needed. Invalid values are clamped to safe hardware ranges.

| Key | Meaning | Stock / "off" value |
|---|---|---|
| `mode` | `auto` = efficient/boost switching; `manual` = pin `manual_cap_mhz` (for benchmarking) | `auto` |
| `power_limit_w` | power limit in efficient mode (150–600) | `600` |
| `boost_power_limit_w` | power limit in boost mode (150–600) | `600` |
| `efficient_cap_mhz` | core clock cap in efficient mode | `3090` (= no cap) |
| `boost_cap_mhz` | core clock cap in boost mode | `3090` (= no cap) |
| `boost_enter_w` / `boost_exit_w` | 30-s average watts to enter / leave boost | — |
| `window_sec` | averaging window for switching | `30` |
| `core_offset_mhz` | core clock offset (−1000…1000) | `0` |
| `mem_offset_mhz` | memory clock offset (−2000…6000) | `0` |
| `fan_mode` | `curve` = use `fan_curve`; `auto` = card's built-in curve | `auto` |
| `fan_curve` | list of `[tempC, fan%]` points, temps rising, fan% 30–100 | — |

## Undoing things

* **Fan curve:** set `"fan_mode": "auto"` in `config.json`. Fans return to the card's
  automatic curve within about 1 second. Your `fan_curve` is kept for later.
* **Overclock:** set `"core_offset_mhz": 0` and `"mem_offset_mhz": 0`.
  If you only see occasional glitches, try `"core_offset_mhz": 500` first.
* **Power/clock tuning:** set the stock values from the table above.
* **Everything (remove the switcher entirely):** run `uninstall.ps1` as administrator
  (right-click > Run with PowerShell as admin, or from an admin PowerShell). It removes the task and
  restores 600 W, no clock cap, and automatic fans. Reboot afterwards to clear the clock offsets.
* **Fans only, if they ever seem stuck:** run `restore-fans.ps1` as administrator.

If the switcher stops or loses temperature readings, it hands the fans back to the card's
automatic curve. The card's own thermal protection (throttling and shutdown) is always active.

## Fan curve (default in config)

| GPU temp | Card's automatic curve (measured) | Custom curve |
|---|---|---|
| ≤40 °C | 30% | 30% |
| 50 °C | ~36% | 40% |
| 60 °C | ~44% | 55% |
| 70 °C | ~50% | 70% |
| 75 °C | ~50% | 80% |
| 80 °C | ~50% | 90% |
| 85 °C+ | ~50% | 100% |

The custom curve ramps up immediately and ramps down by 1% per second, so the fans don't surge up and down.

## Other files

* `install.ps1`: registers and starts the task (admin).
* `set-startup-delay.ps1`: changes the after-boot delay, e.g. `-Minutes 5` (admin).
* `restart.ps1`: restarts the task after editing `gpu-switcher.ps1` itself (admin).
  This is **not** needed for `config.json` changes.
* `switcher.log`: history of mode switches, power/clock/offset/fan changes.
* `tests/`: benchmark and stability-test scripts (see `tests/README.md`). Re-run the soak test
  when you start using a new model.

The card's minimum fan speed is 30% (~1,200 RPM). This is enforced by the card's firmware, so
`fan_curve` values below 30 are raised to 30.

## Test history (2026-12-02)

Full benchmark tables (offsets, clock caps, power limits, stability) are in **[PERFORMANCE.md](PERFORMANCE.md)**.

A comparison of LM Studio with the Pennyroyal SGLang runtime on this card (about 2× faster code generation), plus notes
on running it under WSL2, is in **[pennyroyal/README.md](pennyroyal/README.md)**.

* 500 W / clock-cap sweeps: dense 27B generation is memory-bound (same speed from 2,900 down to 1,800 MHz);
  MoE 35B-A3B generation scales with core clock.
* Offsets (+1000 core / +6000 mem): MoE 20-min soak 115/115 identical outputs, 0 ECC errors, ~220 tok/s gen
  (stock ~190); dense Qwen3.8-27B 10-min soak 31/31 known-answer checks, 0 ECC errors.
* GPU peaked at 83–84 °C on dense prompt processing with the card's automatic fan curve (fans ~50%), which is why
  the custom fan curve was added.

## Incidents

**2026-12-02 ~18:00: blue screen right after boot.** About 20 s after boot, the switcher applied
+1000 core / +6000 mem. Shortly afterwards, while the PC sat idle at the desktop, the GPU hung
(LiveKernelEvent 141, VIDEO_ENGINE_TIMEOUT_DETECTED). Recovery failed and Windows bugchecked with
0x119 VIDEO_SCHEDULER_INTERNAL_ERROR. The next two boots with the same settings were fine.

* Likely cause: the large +1000 core offset at **low/idle clocks**, where the clock-to-voltage curve sits at minimum
  voltage. The soak tests only covered heavy load at high clocks. A possible second factor is that settings
  were applied while the driver was still initializing at boot.
* Changes: core offset lowered to +250, and the task start delayed by 2 minutes after boot.
* Note: the GPU also had two timeouts (117/141) on 2026-11-29 at 02:34, before any of this tuning existed.
* Checking for new GPU timeouts (PowerShell):
  `Get-WinEvent -FilterHashtable @{LogName='Application'; ProviderName='Windows Error Reporting'} | ? Message -match 'P1: (141|117|119)' | select -First 10 TimeCreated, Message`
