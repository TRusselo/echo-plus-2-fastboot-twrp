#!/usr/bin/env bash
# wait_brom.sh - wait for the MediaTek BootROM (USB 0e8d:0003) and hand off to mtkclient.
#
# START THIS SCRIPT FIRST, THEN do the button action on the device.
# The BootROM only stays up ~2 s unless a host process is already running and
# hooks it over USB, so the device cannot be held in BROM by hand alone.
#
#   1. Run:  scripts/wait_brom.sh [-t SECONDS] [--] <mtkclient args...>
#   2. When it prints "WAITING", unplug power, hold the Action button,
#      reconnect power, and hold the button for 3 seconds (no more than 5).
#   3. On detection the script immediately execs mtkclient with your args.
#
# Options:
#   -t SECONDS   timeout (default 60); exit code 124 on timeout
#   -n           detect only, do not hand off (exit 0 when seen)
# Env:
#   MTKCLIENT_DIR  mtkclient checkout (default ~/git/echo-plus-2-root/local/tools/mtkclient)
#   MTK_PY         python to use (default $MTKCLIENT_DIR/.venv/bin/python)
# Example:
#   scripts/wait_brom.sh -t 90 -- r boot_a boot_a.img
set -u

TIMEOUT=60
DETECT_ONLY=0
VID=0e8d
PID=0003
MTKCLIENT_DIR=${MTKCLIENT_DIR:-$HOME/git/echo-plus-2-root/local/tools/mtkclient}
MTK_PY=${MTK_PY:-$MTKCLIENT_DIR/.venv/bin/python}

while getopts "t:nh" o; do
  case $o in
    t) TIMEOUT=$OPTARG ;;
    n) DETECT_ONLY=1 ;;
    h|*) sed -n '2,22p' "$0"; exit 2 ;;
  esac
done
shift $((OPTIND - 1))
[ "${1:-}" = "--" ] && shift

if [ "$DETECT_ONLY" = 0 ]; then
  if [ ! -f "$MTKCLIENT_DIR/mtk.py" ] && [ ! -x "$MTKCLIENT_DIR/mtk" ]; then
    echo "ERROR: mtkclient not found at $MTKCLIENT_DIR (set MTKCLIENT_DIR)" >&2
    exit 2
  fi
  [ $# -gt 0 ] || { echo "ERROR: no mtkclient arguments given (use -n to detect only)" >&2; exit 2; }
fi

present() {
  local d
  for d in /sys/bus/usb/devices/*; do
    [ -r "$d/idVendor" ] || continue
    [ "$(cat "$d/idVendor" 2>/dev/null)" = "$VID" ] &&
    [ "$(cat "$d/idProduct" 2>/dev/null)" = "$PID" ] && return 0
  done
  return 1
}

cat >&2 <<MSG
=====================================================================
 WAITING for BootROM ($VID:$PID), timeout ${TIMEOUT}s. Script is running.
 NOW: unplug power, hold the Action button, reconnect power.
 Hold the button for 3 seconds, no more than 5.
 (BootROM only lasts ~2 s; this script must already be running.)
=====================================================================
MSG

end=$(( $(date +%s) + TIMEOUT ))
while ! present; do
  if [ "$(date +%s)" -ge "$end" ]; then
    echo "TIMEOUT: no $VID:$PID after ${TIMEOUT}s. Re-run, then repeat the button action (3 s, max 5)." >&2
    echo "Note: 0e8d:2000 is the preloader, not BootROM." >&2
    exit 124
  fi
  sleep 0.02
done

echo "BootROM detected - handing off to mtkclient" >&2
[ "$DETECT_ONLY" = 1 ] && exit 0
cd "$MTKCLIENT_DIR" || exit 2
if [ -f mtk.py ]; then exec "$MTK_PY" mtk.py "$@"; else exec ./mtk "$@"; fi
