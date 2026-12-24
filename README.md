> [!NOTE]
> **AI Disclosure:** This open-source project was designed and built with significant assistance from AI coding tools, guided and reviewed by the project maintainer. If you spot a bug, hardware quirk, or improvement, issues and pull requests are warmly welcome!

<p align="center">
  <img src="assets/LumenCitizen-logo.jpg" alt="LumenCitizen Logo" width="260" />
</p>

<h1 align="center">LumenCitizen</h1>

<p align="center">
  Control your <strong>VKB joystick LEDs</strong> and <strong>Home Assistant smart lights</strong> from <strong>Star Citizen's live telemetry</strong>
</p>

<p align="center">
  <a href="../../releases"><img alt="Download Latest Release" src="https://img.shields.io/badge/Download-LumenCitizen.exe-0284C7?style=for-the-badge" /></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-00B36B?style=for-the-badge" /></a>
</p>

---

## Quick Start

1. Download **`LumenCitizen.exe`** from the **[Releases](../../releases)** page.
2. Put it anywhere you like (e.g. `C:\Games\LumenCitizen\`). Settings (`config.local.json`), logs (`lumencitizen.log`), and profiles (`profiles\`) stay right beside the `.exe` — nothing is installed to your system.
3. **Double-click `LumenCitizen.exe`**.
   - *First run note:* Windows SmartScreen may show an "Unknown publisher" warning for an unsigned open-source app. Click **More info → Run anyway**.
4. Closing the window minimizes LumenCitizen to your **Windows system tray** (near the clock) so it keeps running quietly in the background. Right-click the tray icon to open the window, **Test Home Assistant Lights**, **Refresh HA Entities**, or **Quit**.
   - A single-instance lock prevents accidentally launching duplicate copies.
5. Open the **Telemetry & Simulator** tab first and click **Toggle Landing Gear** to preview your bindings right away.

> **Everything bundled inside `LumenCitizen.exe`:** Python runtime, PySide6/Qt UI, `hidapi` + built-in VKB Feature Report `0x59` LED driver, `requests` + `certifi` for Home Assistant (HTTP/HTTPS), `grpcio` + `protobuf` + **built-in official Star Citizen `sc.game.telemetry.v1` stubs**, logo/icon assets, and the built-in simulator.
>
> *(The only external file ever needed for **live** Star Citizen telemetry is the patch-specific `sc_proto\` folder described below, because CIG updates the telemetry schema between game patches.)*

---

## Screenshots

<table>
  <tr>
    <td align="center">
      <img src="Screenshots/LumenCitizen_mlANozK4Z7.png" alt="LED Bindings Menu" width="420" /><br />
      <sub><strong>LED Bindings Menu</strong> — Live telemetry, dual VKB EVOs & active bindings</sub>
    </td>
    <td align="center">
      <img src="Screenshots/LumenCitizen_U2jEKP80YS.png" alt="Edit LED Binding Dialog" width="420" /><br />
      <sub><strong>Visual Binding Editor</strong> — State rules, blink modes & hardware-aware colors</sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="Screenshots/LumenCitizen_cMPsdvkDiu.png" alt="Telemetry and Simulator Tab" width="420" /><br />
      <sub><strong>Telemetry & Simulator</strong> — Live Star Citizen signals & preview controls</sub>
    </td>
    <td align="center">
      <img src="Screenshots/LumenCitizen_7OfE6MEQIx.png" alt="Home Assistant Integration Tab" width="420" /><br />
      <sub><strong>Home Assistant Sync</strong> — Label-scoped lights, scenes & event mappings</sub>
    </td>
  </tr>
</table>

---

## Features

- **Visual LED Binding Menu**: Bind any telemetry signal (Landing Gear, VTOL, Exterior Lights, Coupled/Decoupled, Cruise Control, Speed Limiter, G-Safe, ESP, Power Systems, Master Mode, Hull Health, etc.) to any LED on any VKB device.
- **Multi-State Rules**: Landing Gear example:
  - `DEPLOYED` → **Solid Green**
  - `DEPLOYING` → **Blink Amber (Slow)**
  - `RETRACTING` → **Blink Amber (Fast)**
  - `RETRACTED` → **Off**
- **All VKB Devices Supported** (pre-configured for **dual Gladiator NXT EVO** sticks):
  - **Gladiator NXT EVO** (Left/Omni `0x0201` & Right `0x0200`) automatically distinguished by serial / USB path
  - **Gladiator NXT** (legacy Left/Right)
  - **Gunfighter Mk.III / Mk.IV** (BlackBox + SCG / MCG / MCGU)
  - **STECS Throttle System** (Mini, Mini Plus, Standard, Max)
  - **GNX Modules** (SEM, THQ, FSM-GA) + **+ Custom LED** editor for daisy-chained modules
  - **Generic VKB fallback** for any `VID_231D` controller
- **Hardware-Aware Color Mapping**: Automatically adapts colors for RGB, Bi-color Red/Blue (EVO Base LED `#0`), Bi-color Red/Green (GNX indicators), and Monochrome Red (EVO Hat LED `#11`).
- **Identify / Flash LED**: Flash any LED from the sidebar or binding editor to verify which physical light it is.
- **Home Assistant Smart Lights**: Sync room/desk lights and scenes strictly scoped to a single Home Assistant **label** (default: `"Star Citizen"`), with strict debouncing so calls only fire when states actually change.
- **Diff-Based USB Writes & Auto-Restore**: Never spams USB HID at 20 Hz, and restores original stick LEDs when you quit.
- **Portable Profiles**: Create, duplicate, export, and share JSON binding profiles.

---

## Connecting to Live Star Citizen Telemetry (Zero Manual Setup)

**No `.proto` downloads, no compiling, no copy-pasting passphrases, and no toggling simulator mode:**

1. Launch **`LumenCitizen.exe`** — it **automatically**:
   - Uses the built-in compiled `sc.game.telemetry.v1` telemetry stubs.
   - Detects your VKB sticks directly (no need to uncheck simulation).
   - Finds your Star Citizen install (`LIVE`, `PTU`, `EPTU`, `HOTFIX`, `TECH-PREVIEW`) and reads your `GameTelemetryPassphrase` automatically from `attributes.xml` (re-reading it if it ever changes).
   - Waits quietly in **Auto-Connect Live** mode and switches to **`● Telemetry: LIVE`** the moment Star Citizen starts.
2. **One-time game toggle (if Star Citizen hasn't turned telemetry on yet):** Open **⚙ Settings** in LumenCitizen and click **`Enable Telemetry in LIVE user.cfg`** (adds `server.game.telemetry.enabled = 1` safely without overwriting your existing `user.cfg`). Restart Star Citizen once if it was already open.

> *Testing without the game open?* Use any control in the **Telemetry & Simulator** tab to preview LEDs right away, then click **Switch to Live Auto-Connect** anytime.
>
> *Future patch override (optional):* If a brand-new Star Citizen patch changes the telemetry schema before a new LumenCitizen release, you can drop updated `*_pb2.py` / `*_pb2_grpc.py` files into a `sc_proto\` folder right next to `LumenCitizen.exe` and they automatically take priority over the built-in stubs.

---

## Home Assistant Smart Light Integration

Control desk lights or room scenes strictly limited to entities tagged with one Home Assistant **label** (default: `"Star Citizen"`).

1. In Home Assistant, assign the label **`Star Citizen`** only to the `light.*` and `scene.*` entities you want LumenCitizen to control.
2. Create a **Long-Lived Access Token** under your Home Assistant profile.
3. Open the **Home Assistant** tab (or copy `config.example.json` to `config.local.json`), enter your **URL**, **Token**, and **Label**.
4. Click **Save & Refresh HA Entities**, then click **Test Home Assistant Lights** (both actions are also in the system tray menu).

Safety & reliability:
- Calls `POST /api/template` with `{{ label_entities("<label>") | to_json }}` and ignores anything that isn't a `light.*` or `scene.*` entity with that label.
- Refuses to activate any scene not carrying the configured label.
- **Strictly debounced**: only sends requests when a mapped state/action actually changes — never on every 20 Hz telemetry tick.
- Runs on a dedicated background thread so an offline or slow Home Assistant instance never freezes or crashes your VKB LEDs.
- `config.local.json` is gitignored so tokens and passphrases are never committed.

---

## Repository Structure

```text
assets/                 Official LumenCitizen icon and logo assets
scripts/                Helper script to compile Star Citizen .proto stubs
src/
  bindings.py           Rule evaluation engine and starter binding templates
  controller.py         Coordinates telemetry, VKB LEDs, and Home Assistant
  ha_client.py          Label-scoped, debounced background Home Assistant client
  models.py             Core dataclasses (devices, LEDs, rules, profiles, config)
  sc_telemetry.py       Star Citizen gRPC client and built-in simulator
  storage.py            Portable JSON settings & profile persistence
  telemetry_signals.py  Catalog of Star Citizen telemetry signals
  vkb_backend.py        Built-in VKB HID Feature Report 0x59 driver (hidapi) & simulator
  vkb_catalog.py        Presets for EVO, NXT, Gunfighter, STECS, and GNX modules
  ui/                   PySide6 dark-mode interface, dialogs, and theme
tests/                  Pytest unit tests
LumenCitizen.spec       PyInstaller spec for the single-file Windows EXE
build_exe.ps1           Local single-file EXE builder
setup.ps1               Developer virtual-environment setup script
config.example.json     Safe template configuration (no secrets)
```

---

## Building from Source & Running Tests (Developers Only)

Requirements: Python 3.12+.

```powershell
.\setup.ps1
.\.venv\Scripts\python.exe -m pytest -v
.\run.bat
```

Build a standalone single-file `.exe`:
```powershell
.\build_exe.ps1
```
Output: `dist\LumenCitizen.exe`


---

## Contributing & License

Contributions (especially VKB device presets and new telemetry signals) are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

Released under the [MIT License](LICENSE).

> **Third-Party Notice & Disclaimer:** LumenCitizen is an independent, free, non-commercial, unofficial community project and is neither endorsed nor supported by Roberts Space Industries (RSI) or Cloud Imperium Games (CIG). The bundled `sc.game.telemetry.v1` schemas (`proto/` and compiled `src/sc_proto/`) originate from [`cig-oss/starcitizen-sdk`](https://github.com/cig-oss/starcitizen-sdk) and remain governed by the [Star Citizen Developer Terms and Licence](THIRD_PARTY_NOTICES/STAR_CITIZEN_SDK_LICENSE.txt).
