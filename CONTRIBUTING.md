# Contributing

Thank you for helping improve **LumenCitizen**!

## Ways to Contribute
- **Add or refine VKB device LED presets** in `src/vkb_catalog.py` (especially verified PIDs and LED IDs for Gunfighter grips, STECS variants, and GNX modules).
- **Add Star Citizen telemetry signals** in `src/telemetry_signals.py` and `src/sc_telemetry.py` as Cloud Imperium Games expands `sc.game.telemetry.v1`.
- **Share binding profiles** or improve UI ergonomics.

## Local Development Setup
Requirements: Python 3.12+.

```powershell
git clone https://github.com/<your-username>/LumenCitizen.git
cd LumenCitizen
.\setup.ps1
.\.venv\Scripts\python.exe -m pytest -v
.\run.bat
```

To verify standalone packaging locally:
```powershell
.\build_exe.ps1
```

## Guidelines
- Never commit `config.local.json`, `lumencitizen.log`, tokens, passphrases, or generated `src/sc_proto/` files.
- Keep unit tests passing (`pytest -v`) and add tests for new rules, device presets, or telemetry fields.
- Keep hardware and Home Assistant calls non-blocking and resilient to disconnects.
