#!/bin/sh
# Starts an invisible sway desktop so tools/shot.mjs can use the real GPU without opening windows.
# Prints the display name to put in SHOT_DISPLAY. Stop it with: pkill -f stockton-sway.conf
set -eu
conf="${XDG_RUNTIME_DIR:?}/stockton-sway.conf"
printf 'output HEADLESS-1 resolution 1920x1080\ndefault_border none\nexec echo $WAYLAND_DISPLAY > %s.display\n' "$conf" > "$conf"
rm -f "$conf.display"
env -u WAYLAND_DISPLAY -u DISPLAY WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 setsid sway --unsupported-gpu -c "$conf" >/dev/null 2>&1 &
for _ in 1 2 3 4 5 6 7 8 9 10; do
  [ -s "$conf.display" ] && exec cat "$conf.display"
  sleep 0.5
done
echo "sway did not start" >&2
exit 1
