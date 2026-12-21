# Echo Plus 2 fastboot / TWRP

Working notes and tooling for unlocking and recovering an Echo Plus 2 (MT8516). See `STATUS.md` and `AGENTS.md` for state.

## BootROM entry

The BootROM (USB `0e8d:0003`) stays up only about 2 seconds. It cannot be held by hand: a script on the host must **already be running** to hook it over USB. Always start the script first, then do the button action.

```
scripts/wait_brom.sh [-t SECONDS] [-n] -- <mtkclient args>
```

1. Run the script (for example `scripts/wait_brom.sh -- r boot_a boot_a.img`). It prints `WAITING`.
2. Then unplug power, hold the Action button, and reconnect power. Hold the button for 3 seconds, no more than 5.
3. When `0e8d:0003` appears, the script immediately execs mtkclient with your arguments.

Options: `-t` timeout in seconds (default 60, exit code 124 on timeout); `-n` detect only, no hand-off. Environment: `MTKCLIENT_DIR` (default `~/git/echo-plus-2-root/local/tools/mtkclient`) and `MTK_PY` (default its `.venv/bin/python`).

Only `0e8d:0003` counts. `0e8d:2000` is the preloader. A half-finished handshake can poison the BootROM, so re-enter fresh if a run is killed.
