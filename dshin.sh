#!/system/bin/sh
# Enter the dsh-go proot rootfs as root and run a command inside it.
# Usage: sh dshin.sh '<shell command>'
LIB=$(ls -d /data/app/*/io.github.ccch1mneyyy.dsh_app*/lib/arm64 2>/dev/null | head -1)
R=/data/user/0/io.github.ccch1mneyyy.dsh_app/files/runtime/rootfs

export LD_LIBRARY_PATH="$LIB"
export PROOT_LOADER="$LIB/libproot-loader.so"
export PROOT_TMP_DIR="$R/tmp"

exec "$LIB/libproot.so" \
  --kill-on-exit --link2symlink --sysvipc -L -0 \
  --rootfs="$R" --cwd=/root \
  -b /dev -b /dev/urandom:/dev/random \
  -b /proc -b /proc/self/fd:/dev/fd \
  -b /proc/self/fd/0:/dev/stdin -b /proc/self/fd/1:/dev/stdout -b /proc/self/fd/2:/dev/stderr \
  -b /sys -b /system -b /apex \
  -b /storage/emulated/0:/sdcard -b /storage \
  -b "$R/var/lib/dsh-app/shm:/dev/shm" \
  -b /data/adb/dshsh:/host \
  /usr/bin/env -i \
    HOME=/root USER=root LOGNAME=root SHELL=/bin/bash \
    PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=C.UTF-8 TERM=xterm-256color TMPDIR=/tmp TZ=Asia/Shanghai \
  /bin/bash -c "$1"
