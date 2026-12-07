#!/system/bin/sh
# KernelSU boot hook: keep dsh-go sshd alive
sleep 25
sh /data/adb/dshsh/sshd.sh >/data/adb/dshsh/sshd.log 2>&1 </dev/null &
