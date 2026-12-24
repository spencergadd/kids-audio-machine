#!/usr/bin/env bash
# Install or update Spotify Soloist in /opt/soloist. Builds stop working after
# 90 days, so a timer runs this every week. See "Spotify" in the README.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }

DEST=/opt/soloist
DEBIAN=https://deb.debian.org/debian
KEYRING=/usr/share/keyrings/debian-archive-keyring.gpg
case "$(dpkg --print-architecture)" in
  arm64) build=arm64 triplet=aarch64-linux-gnu loader=ld-linux-aarch64.so.1 ;;
  amd64) build=x86_64 triplet=x86_64-linux-gnu loader=ld-linux-x86-64.so.2 ;;
  *) echo "Needs a 64-bit system" >&2; exit 1 ;;
esac
arch="$(dpkg --print-architecture)"

fetch() { curl -fsSL --retry 3 --max-time 300 -o "$1" "$2"; }

new="$(mktemp -d /opt/soloist.XXXXXX)"
trap 'rm -rf "$new"' EXIT
chmod 755 "$new"
cd "$new"

fetch soloist.tar.gz "https://soloist-builds.spotifycdn.com/soloist_release_$build.tar.gz"
tar -xzf soloist.tar.gz --no-same-owner
rm soloist.tar.gz
mv soloist soloist.bin

# Soloist needs glibc 2.38. On older systems, give it a private copy from Debian 13.
if dpkg --compare-versions "$(dpkg-query -W -f '${Version}' libc6)" ge 2.38; then
  printf '#!/bin/sh\nexec %s/soloist.bin "$@"\n' "$DEST" > soloist
else
  index=main/binary-$arch/Packages.xz
  fetch InRelease "$DEBIAN/dists/trixie/InRelease"
  gpgv --keyring "$KEYRING" --output Release InRelease 2>/dev/null \
    || { echo "Debian's signature did not check out" >&2; exit 1; }
  fetch Packages.xz "$DEBIAN/dists/trixie/$index"
  sum="$(awk -v f="$index" '$3 == f && length($1) == 64 {print $1}' Release)"
  echo "$sum  Packages.xz" | sha256sum -c --quiet
  read -r file sum < <(xz -dc Packages.xz | awk '
    /^Package: / {libc = ($2 == "libc6")}
    libc && /^Filename: / {f = $2}
    libc && /^SHA256: / {s = $2}
    END {print f, s}')
  fetch libc6.deb "$DEBIAN/$file"
  echo "$sum  libc6.deb" | sha256sum -c --quiet
  dpkg-deb -x libc6.deb libc
  rm InRelease Release Packages.xz libc6.deb
  libs="usr/lib/$triplet"
  printf '#!/bin/sh\nd=%s\nexec $d/libc/%s/%s --library-path $d/libc/%s:/%s $d/soloist.bin "$@"\n' \
    "$DEST" "$libs" "$loader" "$libs" "$libs" > soloist
fi
chmod 755 soloist soloist.bin

if cmp -s soloist.bin "$DEST/soloist.bin"; then
  echo "Already up to date"
  exit 0
fi

rm -rf "$DEST.old"
[ ! -d "$DEST" ] || mv "$DEST" "$DEST.old"
cp -r "$new" "$DEST"
if ! "$DEST/soloist" --version; then
  echo "The new build does not run here; keeping the old one" >&2
  rm -rf "$DEST"
  [ ! -d "$DEST.old" ] || mv "$DEST.old" "$DEST"
  exit 1
fi
rm -rf "$DEST.old"
if systemctl -q is-active kids-audio-spotify.service; then
  systemctl restart kids-audio-spotify.service
fi
