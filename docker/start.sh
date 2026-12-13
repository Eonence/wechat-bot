#!/usr/bin/env bash
# Container entrypoint: X display -> session bus -> AT-SPI -> WM -> VNC/noVNC -> WeChat.
set -uo pipefail

RES="${SCREEN_RESOLUTION:-1440x900x24}"
DISP_NUM="${DISPLAY#:}"
LOG_DIR="$HOME/logs"
mkdir -p "$LOG_DIR"

log() { echo "[start] $(date '+%F %T') $*"; }

# Machine id: /etc/machine-id points into the home volume, so it survives rebuilds.
if [ ! -s "$HOME/.machine-id" ]; then
    dbus-uuidgen > "$HOME/.machine-id"
    log "created machine id $(cat "$HOME/.machine-id")"
fi

# A restarted container keeps /tmp; stale locks would stop Xvfb from starting.
rm -f "/tmp/.X${DISP_NUM}-lock" "/tmp/.X11-unix/X${DISP_NUM}" "$XDG_RUNTIME_DIR/bus"

log "Xvfb $DISPLAY $RES"
Xvfb "$DISPLAY" -screen 0 "$RES" -dpi 96 -nolisten tcp -ac >"$LOG_DIR/xvfb.log" 2>&1 &
for _ in $(seq 1 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.2; done
xdpyinfo >/dev/null 2>&1 || { log "Xvfb failed"; cat "$LOG_DIR/xvfb.log"; exit 1; }

log "dbus session bus at $DBUS_SESSION_BUS_ADDRESS"
dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --nofork --nopidfile \
    >"$LOG_DIR/dbus.log" 2>&1 &
for _ in $(seq 1 50); do [ -S "$XDG_RUNTIME_DIR/bus" ] && break; sleep 0.1; done

log "AT-SPI bus"
/usr/libexec/at-spi-bus-launcher --launch-immediately >"$LOG_DIR/atspi.log" 2>&1 &
sleep 1
# Tell toolkits accessibility is on (Qt also honours QT_LINUX_ACCESSIBILITY_ALWAYS_ON).
dbus-send --session --print-reply --dest=org.a11y.Bus /org/a11y/bus \
    org.freedesktop.DBus.Properties.Set string:org.a11y.Status string:IsEnabled variant:boolean:true \
    >/dev/null 2>&1 || log "warning: could not set org.a11y.Status.IsEnabled"

log "PulseAudio virtual sound card (bot_tts -> bot_mic)"
mkdir -p "$XDG_RUNTIME_DIR/pulse"
rm -f "$XDG_RUNTIME_DIR/pulse/native" "$XDG_RUNTIME_DIR/pulse/pid"
pulseaudio -n -F /etc/pulse/bot.pa --daemonize=no --exit-idle-time=-1 --disallow-exit \
    --use-pid-file=false --realtime=no --high-priority=no --log-target=stderr \
    >"$LOG_DIR/pulseaudio.log" 2>&1 &
for _ in $(seq 1 50); do pactl info >/dev/null 2>&1 && break; sleep 0.1; done
if pactl info >/dev/null 2>&1; then
    log "audio: default sink $(pactl get-default-sink), default source $(pactl get-default-source)"
else
    log "warning: PulseAudio did not start; voice sending will not work"; tail -5 "$LOG_DIR/pulseaudio.log"
fi

log "openbox + dunst"
openbox >"$LOG_DIR/openbox.log" 2>&1 &
dunst >"$LOG_DIR/dunst.log" 2>&1 &

log "x11vnc (container-local) + noVNC :6080"
VNC_AUTH=(-nopw)
if [ -n "${VNC_PASSWORD:-}" ]; then
    x11vnc -storepasswd "$VNC_PASSWORD" "$HOME/.vncpass" >/dev/null 2>&1
    VNC_AUTH=(-rfbauth "$HOME/.vncpass")
fi
x11vnc -display "$DISPLAY" -forever -shared -localhost -rfbport 5900 -noxdamage \
    "${VNC_AUTH[@]}" >"$LOG_DIR/x11vnc.log" 2>&1 &
websockify --web /usr/share/novnc 6080 localhost:5900 >"$LOG_DIR/novnc.log" 2>&1 &

WECHAT_BIN="$(command -v wechat || true)"
[ -z "$WECHAT_BIN" ] && [ -x /opt/wechat/wechat ] && WECHAT_BIN=/opt/wechat/wechat
if [ -z "$WECHAT_BIN" ]; then log "WeChat binary not found"; exit 1; fi

if [ "${WECHAT_AUTOSTART:-1}" = "0" ]; then
    log "WECHAT_AUTOSTART=0: display and VNC are up, WeChat not started"
    exec sleep infinity
fi

# Bridge between WeChat and the brain (bot/bridge.py, mounted from Windows).
# Restart it after editing bot/*.py:  docker exec wechat-bot pkill -f "[b]ridge.py"
if [ "${BRIDGE_AUTOSTART:-1}" != "0" ] && [ -f /opt/bot/bridge.py ]; then
    (
        sleep 10  # let WeChat come up first
        while true; do
            python3 /opt/bot/bridge.py >>"$LOG_DIR/bridge.log" 2>&1
            echo "$(date '+%F %T') bridge exited with $?; restarting in 5s" >>"$LOG_DIR/bridge.log"
            sleep 5
        done
    ) &
    log "bridge supervisor started (log: $LOG_DIR/bridge.log)"
fi

log "WeChat $(cat /etc/wechat-version 2>/dev/null) from $WECHAT_BIN; open http://localhost:6080/vnc.html to scan the QR code"
# Keep WeChat running; a crash restarts it (the login usually survives via the volume).
while true; do
    "$WECHAT_BIN" >>"$LOG_DIR/wechat.log" 2>&1
    log "WeChat exited with $?; restarting in 5s"
    sleep 5
done
