#!/bin/sh
# Prepare native Wayland/DRM headers and libraries in the existing buildroot.
set -eu
TOP=$(cd "$(dirname "$0")/.." && pwd)
docker build -t unisoc-hostapd-build -f "$TOP/openwrt/hostapd.Dockerfile" "$TOP/openwrt"
set --
[ -z "${UNISOC_BUILD_MEMORY:-}" ] || set -- "$@" --memory "$UNISOC_BUILD_MEMORY"
[ -z "${UNISOC_BUILD_CPUS:-}" ] || set -- "$@" --cpus "$UNISOC_BUILD_CPUS"
docker run --rm "$@" -v "${UNISOC_WRT_CACHE:-e5-openwrt-src}:/build" \
    -e FORCE_UNSAFE_CONFIGURE=1 -e "JOBS=${UNISOC_JOBS:-4}" \
    --entrypoint /bin/sh unisoc-hostapd-build -ec '
    cd /build/openwrt
    ./scripts/feeds install -p video wayland
    ./scripts/feeds install -p packages libdrm
    make -j"$JOBS" package/feeds/video/wayland/compile V=s \
        CONFIG_PACKAGE_libwayland=m CONFIG_PACKAGE_wayland-scanner=
    test -x staging_dir/hostpkg/bin/wayland-scanner
    test -f staging_dir/target-aarch64_generic_musl/usr/include/wayland-client.h
    make -j"$JOBS" package/feeds/packages/libdrm/compile V=s CONFIG_PACKAGE_libdrm=m
    test -f staging_dir/target-aarch64_generic_musl/usr/include/xf86drm.h
    '
