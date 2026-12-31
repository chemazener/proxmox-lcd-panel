# proxmox-lcd-panel

**English** | [Español](README.es.md)

A live **Proxmox dashboard on a 3.5" USB LCD** (Turing Smart Screen, Rev A, 320×480).
It renders every *running* VM and LXC container with real-time per-machine metrics, straight
onto the little screen sitting next to your server — no browser, no touch, just glanceable status.

<p align="center"><img src="docs/screenshot.jpg" alt="Proxmox LCD panel running" width="360"></p>

It is a single drop-in script for the excellent
[**turing-smart-screen-python**](https://github.com/mathoudebine/turing-smart-screen-python)
project: it reuses that project's display driver (`library/`) and replaces the built-in themes with
a custom, fully PIL-rendered Proxmox panel.

## What it shows

A 2×4 grid of cards (auto-paginated when you have more than 8 machines), one per running guest:

- **CPU %** — from `pvesh .../status/current` (normalized across cores).
- **MEM %** — real in-guest usage: for VMs it uses `ballooninfo` (`total_mem − free_mem`) when the
  guest agent reports it, avoiding the false 100% you get from the balloon target.
- **NET %** — throughput from the delta of `netin + netout` between refreshes, scaled to a 1 Gbps bridge.
- **GPU (SM) %** — per-machine NVIDIA GPU load, obtained by parsing `nvidia-smi pmon` and mapping
  each process back to its VM/CT through the cgroup (`/lxc/<id>` or `/<vmid>.scope`). Shows 0 when the
  GPU is passed through (VFIO) or the guest doesn't touch it.

Containers (CT) and virtual machines (VM) are colour-coded, and a header/footer show host summary and
page indicators. Refresh every ~2 s.

## GPU graphs variant (`gpu_panel.py`)

A second, drop-in panel that turns the same LCD into **live GPU graphs** instead of the machine grid.
For the NVIDIA GPU it plots **utilization %, VRAM % and temperature** over a rolling ~5-minute window
(plus current power draw), with a footer line reporting the Intel iGPU status (detected via `lspci`;
it shows *"in VM (passthrough)"* when the iGPU is bound to `vfio-pci`). Runs exactly like the main
script — just point the service's `ExecStart` at `gpu_panel.py`. Refresh every ~1 s.

<p align="center"><img src="docs/gpu-graphs.jpg" alt="The LCD showing live RTX 3080 graphs: utilization, VRAM and temperature" width="300"></p>

## Live stats variant (`broker_panel.py`)

The newest panel mirrors the **"Live stats"** cards of a GPU-broker web dashboard on the LCD:
12 animated tiles in a 3×4 grid, each with the same visual metaphor as the web page.

<p align="center"><img src="docs/broker-live.jpg" alt="The LCD showing the live stats cards: VRAM, GPU load, temperature, power, services, processes, CPU, RAM, uptime and queue" width="300">
&nbsp;<img src="docs/broker-live-screen.png" alt="Exact frame sent to the LCD" width="240"></p>

| Tile | Visual |
|---|---|
| VRAM used · VRAM free · VRAM reserved · RAM | liquid tank with a moving wave (turns amber/red as it fills) |
| GPU load · CPU | 5-bar equalizer, taller and faster with load |
| Temperature | flame that grows, changes colour and flickers faster with heat |
| Power | lightning bolt pulsing faster with watts |
| Active services · GPU processes · GPU queue | ring of lit dots |
| Broker uptime | heartbeat ring (green OK / red down) |

Data comes from one HTTP endpoint (`BROKER_STATE_URL`, polled every 2 s in a background thread so the
animation never stalls). If it stops answering for 20 s the panel says *"no connection"*. Expected JSON
(only these fields are used):

```json
{
  "broker_ok": true, "uptime_s": 45858,
  "gpu": {"used": 9865, "free": 31, "total": 10240, "util": 100, "temp": 73, "power": 327, "power_limit": 366},
  "sys": {"cpu_pct": 75.7, "ncpu": 6, "mem_used_mb": 1492, "mem_total_mb": 20480, "load1": 10.74},
  "services": [{"name": "ollama", "loaded": true, "busy": false, "tokens": 0, "reserved_mb": 6000}],
  "procs": [{"pid": 1234, "mem_mb": 6100}],
  "queue": []
}
```

Frames are drawn at 2× with a soft glow layer and downscaled (Lanczos) for smooth edges: ~60 ms per
frame, about 30 % of one CPU core at 1 fps. Preview without a screen:
`python broker_panel.py --preview out.png [state.json]`.

<sub>Pairs nicely with the [esp32-proxmox-panel](https://github.com/chemazener/esp32-proxmox-panel):
move the per-machine occupancy to the touch panel and keep the USB LCD for GPU trends.</sub>

## Interaction

The panel is read-only, but you can **flick the host's mouse wheel** to change pages manually
(via `evdev`, with hot-plug support); auto-pagination pauses for a few seconds after you do.

## Hardware

- A **Turing Smart Screen 3.5"** (a.k.a. XuanFang / generic "USB system monitor" LCD), Rev A, 320×480,
  connected over USB (appears as `/dev/ttyACM0`). **It is not a touch screen.**
- A Proxmox VE host (the script calls `pvesh` locally). NVIDIA GPU optional (for the GPU metric).

## Install

```bash
# 1) Get the base project (provides the USB display driver)
git clone https://github.com/mathoudebine/turing-smart-screen-python.git
cd turing-smart-screen-python
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt Pillow evdev

# 2) Drop this script in and run it
cp /path/to/proxmox_panel.py .
sudo ./venv/bin/python proxmox_panel.py
```

Run it as a service with the provided `lcd-panel-proxmox.service.example` (edit the paths and pick the
script in `ExecStart`).

### Robust reconnection (unplug / replug)

Three gotchas learnt the hard way, all handled in the example unit:

- When the USB port disappears, the display library exits with **code 0**, so `Restart=on-failure` never
  brings the panel back. Use `Restart=always`.
- If you talk to the screen while its firmware is still booting after being plugged in, it loses bytes,
  gets out of sync and shows **garbage forever** (the flash is fine — nothing is ever written to it).
  Wait a few seconds before starting (`ExecStartPre=/bin/sleep 4`, `RestartSec=10`). A tell-tale sign in
  the log is `HW sub-revision: TURING_3_5` instead of `USBMONITOR_3_5`. To recover without unplugging:
  stop the service, `echo 0 > /sys/bus/usb/devices/<port>/authorized`, wait, write `1`, start again.
- Point `LCD_PORT` at `/dev/serial/by-id/...` rather than `/dev/ttyACM0`, so another USB-serial device
  (e.g. an ESP32) can't steal the name.

## Configuration (environment variables)

| Var | Default | Meaning |
|---|---|---|
| `LCD_PORT` | `/dev/ttyACM0` | serial port of the LCD |
| `LCD_BRIGHTNESS` | `80` | 0–100 |
| `LCD_PERIOD_S` | `2.0` | refresh period (seconds) |
| `PVE_NODE` | `pve` | Proxmox node name |
| `MONITOR_STATE_FILE` | `/run/monitor-idle.state` | idle-state file for auto screen-off (see below) |
| `BROKER_STATE_URL` | `http://127.0.0.1:8099/api/state` | `broker_panel.py`: JSON endpoint with the live stats |
| `BROKER_POLL_S` | `2.0` | `broker_panel.py`: how often the endpoint is read |
| `BROKER_STALE_S` | `20` | `broker_panel.py`: seconds without data before showing "no connection" |
| `FONT_DIR` | `/usr/share/fonts/truetype/dejavu` | `broker_panel.py`: DejaVu fonts (`apt install fonts-dejavu-core`) |

## Auto screen-off on host inactivity

Optional. `gpu_panel.py` and `broker_panel.py` can turn the LCD off together with the host's monitor. If the file
`MONITOR_STATE_FILE` contains `1`, the panel calls `ScreenOff()` and stops rendering; when it goes
back to `0` it calls `ScreenOn()` and resumes.

That file is produced by the small **`monitor-idle.py`** helper included here
(`monitor-idle.service.example`): it watches keyboard/mouse activity on the host and writes
`0` (active) / `1` (idle after `MONITOR_IDLE_S` seconds), also blanking the host's own framebuffer.
It even detects activity when the input device is **passed through to a VM**, by watching the device
at the USB URB level via `usbmon` (set `MONITOR_HID_USB` to your receiver's `lsusb` id, and load the
`usbmon` module). The same helper drives the sibling
[esp32-proxmox-panel](https://github.com/chemazener/esp32-proxmox-panel), so both screens sleep in sync.

```bash
sudo cp monitor-idle.py /usr/local/bin/monitor-idle.py
sudo cp monitor-idle.service.example /etc/systemd/system/monitor-idle.service   # edit envs first
sudo apt install python3-evdev && echo usbmon | sudo tee /etc/modules-load.d/usbmon.conf
sudo systemctl enable --now monitor-idle.service
```

## Credits & license

Built on top of [turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python)
by Matthieu Houdebine and contributors (GPL-3.0). This script only depends on that project's `library/`
and is provided under the same spirit — see that repo for the display-driver license.

---
By [@chemazener](https://github.com/chemazener).
