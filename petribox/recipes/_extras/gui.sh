# description: Show the dish's graphical apps on your screen (petribox shell NAME --gui)
# needs: ssh
if command -v apt-get >/dev/null || command -v zypper >/dev/null; then pkg_install xauth
elif command -v pacman >/dev/null; then pkg_install xorg-xauth
else pkg_install xorg-x11-xauth
fi
# At the top of the main file: sshd keeps the first value it reads, and not
# every image includes sshd_config.d/.
if ! "$(command -v sshd || echo /usr/sbin/sshd)" -T 2>/dev/null | grep -qix 'x11forwarding yes'; then
  sed -i '1i # petribox: gui extra\nX11Forwarding yes\n' /etc/ssh/sshd_config
  systemctl restart ssh 2>/dev/null || systemctl restart sshd
fi
as_user 'touch ~/.Xauthority'   # or the first connection warns that it is missing
