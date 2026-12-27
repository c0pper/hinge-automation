FROM ubuntu:24.04

ARG ANDROID_CMDLINE_TOOLS=commandlinetools-linux-17093898_latest.zip

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    HOME=/root \
    ANDROID_SDK_ROOT=/opt/android-sdk \
    ANDROID_HOME=/opt/android-sdk \
    ANDROID_AVD_HOME=/avd

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl unzip zip openjdk-17-jdk-headless \
        libc6 libstdc++6 libpulse0 libgl1 libglu1-mesa libegl1 \
        libx11-6 libxext6 libxdamage1 libxrender1 libxtst6 libxi6 \
        libxcomposite1 libxcursor1 libxrandr2 libxss1 libnss3 libxkbfile1 \
        libxkbcommon0 libxkbcommon-x11-0 libvulkan1 libx11-xcb1 libxcb1 libxcb-dri3-0 \
        libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
        libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 \
        libwayland-client0 libgbm1 libglib2.0-0t64 libasound2t64 \
        libfontconfig1 libfreetype6 libexpat1 libzstd1 libdbus-1-3 \
        libpciaccess0 libdrm2 libxml2 libxslt1.1 \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p "$ANDROID_SDK_ROOT/cmdline-tools" /root/.android \
    && curl -fsSL "https://dl.google.com/android/repository/${ANDROID_CMDLINE_TOOLS}" -o /tmp/tools.zip \
    && unzip -q /tmp/tools.zip -d /tmp \
    && mv /tmp/cmdline-tools "$ANDROID_SDK_ROOT/cmdline-tools/latest" \
    && rm -f /tmp/tools.zip \
    && yes | "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" --licenses >/dev/null \
    && "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" --install \
        "platform-tools" \
        "emulator" \
        "system-images;android-36;google_apis_playstore;x86_64" \
        "build-tools;36.0.0" \
        "platforms;android-36" \
    && rm -rf "$ANDROID_SDK_ROOT/.temp" /root/.android/cache

ENV PATH="/opt/android-sdk/platform-tools:/opt/android-sdk/emulator:${PATH}"

COPY minimal-launcher /tmp/minimal-launcher
RUN chmod +x /tmp/minimal-launcher/build.sh \
    && /tmp/minimal-launcher/build.sh /usr/local/share/hinge-minimal-launcher.apk \
    && rm -rf "$ANDROID_SDK_ROOT/build-tools" "$ANDROID_SDK_ROOT/platforms" \
        /tmp/minimal-launcher

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
