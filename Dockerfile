# WeChat (official Linux client) on a virtual X display, reachable via noVNC,
# with AT-SPI accessibility enabled so a bot can read the UI tree and drive it
# with xdotool + xclip (copy/paste).
FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
# Official Tencent download; it always serves the newest build. Pin by passing
# WECHAT_DEB_SHA256 so a silently updated package fails the build.
ARG WECHAT_DEB_URL=https://dldir1.qq.com/weixin/Universal/Linux/WeChatLinux_x86_64.deb
ARG WECHAT_DEB_SHA256=

ENV TZ=Asia/Shanghai \
    LANG=zh_CN.UTF-8 \
    LANGUAGE=zh_CN:zh \
    LC_ALL=zh_CN.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl tzdata locales \
        # virtual display, window manager, remote view
        xvfb x11vnc novnc python3-websockify openbox x11-utils xauth \
        # session bus + accessibility (AT-SPI) stack
        dbus dbus-x11 at-spi2-core gir1.2-atspi-2.0 python3-gi python3-pyatspi \
        # input / clipboard / screenshots for the bot (PIL: cropping stickers)
        xdotool xclip scrot python3-pil \
        # notification daemon: WeChat is reported to crash on new messages without one
        dunst libnotify-bin \
        # virtual sound card: TTS audio is played into a null sink whose output is
        # WeChat's microphone (replaces VB-CABLE on Windows); ALSA apps routed to it too
        pulseaudio pulseaudio-utils libasound2-plugins \
        # fonts so Chinese and emoji render
        fonts-noto-cjk fonts-noto-color-emoji \
        # Qt/xcb libraries the client is known to need beyond its declared deps
        libatomic1 libxkbcommon-x11-0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
        libxcb-render-util0 libxcb-xkb1 libxcb-randr0 libxcb-shape0 libxcb-xinerama0 \
        libxcb-cursor0 libnss3 libgbm1 \
        # loaded at runtime via dlopen, so the .deb does not declare them:
        # without libpulse0 WeChat 4.1.13.29 segfaults at startup (null function pointer);
        # libasound2t64 is needed by the embedded browser/mini-program runtime (WeChatAppEx)
        libpulse0 libasound2t64 libegl1 libgl1 libwayland-egl1 \
    && sed -i 's/^# *zh_CN.UTF-8/zh_CN.UTF-8/' /etc/locale.gen && locale-gen \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fL --retry 3 -o /tmp/wechat.deb "$WECHAT_DEB_URL" \
    && if [ -n "$WECHAT_DEB_SHA256" ]; then echo "$WECHAT_DEB_SHA256  /tmp/wechat.deb" | sha256sum -c -; fi \
    && sha256sum /tmp/wechat.deb \
    && apt-get update && apt-get install -y --no-install-recommends /tmp/wechat.deb \
    && dpkg-query -W -f='WeChat package: ${Package} ${Version}\n' wechat \
    && dpkg-query -W -f='${Version}\n' wechat > /etc/wechat-version \
    && rm -f /tmp/wechat.deb && rm -rf /var/lib/apt/lists/*

# Non-root user: WeChat's embedded browser and the bot both behave better without root.
# Ubuntu 24.04 ships an "ubuntu" user with uid 1000; replace it.
RUN userdel -r ubuntu 2>/dev/null || true \
    && useradd -m -u 1000 -s /bin/bash wechat \
    && mkdir -p /run/user/1000 && chown wechat:wechat /run/user/1000 && chmod 700 /run/user/1000 \
    && mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix

# Stable device identity: the machine id lives in the wechat-home volume (start.sh
# creates it once), so rebuilding the image does not look like a new computer.
# Hostname and MAC address are pinned in docker-compose.yml for the same reason.
RUN rm -f /etc/machine-id /var/lib/dbus/machine-id \
    && mkdir -p /var/lib/dbus \
    && ln -s /home/wechat/.machine-id /etc/machine-id \
    && ln -s /home/wechat/.machine-id /var/lib/dbus/machine-id

COPY --chmod=755 docker/start.sh /usr/local/bin/start.sh
COPY --chmod=755 docker/wx-env /usr/local/bin/wx-env
COPY docker/openbox-rc.xml /etc/xdg/openbox/rc.xml
COPY docker/pulse-bot.pa /etc/pulse/bot.pa
COPY docker/asound.conf /etc/asound.conf
RUN sed -i 's/\r$//' /usr/local/bin/start.sh /usr/local/bin/wx-env /etc/xdg/openbox/rc.xml \
        /etc/pulse/bot.pa /etc/asound.conf

# Fixed addresses so `docker exec` shells reach the same X display and session bus.
ENV DISPLAY=:1 \
    XDG_RUNTIME_DIR=/run/user/1000 \
    DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
    PULSE_SERVER=unix:/run/user/1000/pulse/native \
    QT_ACCESSIBILITY=1 \
    QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 \
    NO_AT_BRIDGE=0

USER wechat
WORKDIR /home/wechat
EXPOSE 6080
ENTRYPOINT ["/usr/local/bin/start.sh"]
