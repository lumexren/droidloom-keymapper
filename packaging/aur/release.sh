#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${AUR_SSH_KEY:-}" ]]; then
    echo "AUR_SSH_KEY is not set; skipping AUR update for ${AUR_REPO:-unknown}."
    exit 0
fi

pacman -Sy --noconfirm sudo git openssh pacman-contrib curl

mkdir -p /root/.ssh
chmod 700 /root/.ssh
echo "$AUR_SSH_KEY" > /root/.ssh/id_ed25519
chmod 600 /root/.ssh/id_ed25519
ssh-keyscan aur.archlinux.org >> /root/.ssh/known_hosts

git config --global user.name "lumexren"
git config --global user.email "${EMAIL:-lumexren@users.noreply.github.com}"
git config --global --add safe.directory '*'

PKGVER="${VERSION#v}"
PKGVER="${PKGVER//-/_}"

rm -rf aur-repo
git clone "ssh://aur@aur.archlinux.org/${AUR_REPO}.git" aur-repo || mkdir -p aur-repo

old_ver="$(grep "^pkgver=" aur-repo/PKGBUILD 2>/dev/null | cut -d= -f2 | tr -d ' "' || printf "")"
old_rel="$(grep "^pkgrel=" aur-repo/PKGBUILD 2>/dev/null | cut -d= -f2 | tr -d ' "' || printf "0")"

if [[ -n "$old_ver" && "$old_ver" == "$PKGVER" ]]; then
    new_rel=$(( ${old_rel:-0} + 1 ))
else
    new_rel="1"
fi

cp "packaging/aur/${AUR_REPO}/PKGBUILD" aur-repo/PKGBUILD
cp "packaging/aur/${AUR_REPO}/droidloom-keymapper.install" aur-repo/droidloom-keymapper.install

cd aur-repo

sed -i "s|^pkgver=.*|pkgver=${PKGVER}|" PKGBUILD
sed -i "s|^pkgrel=.*|pkgrel=${new_rel}|" PKGBUILD

if ! id -u builder >/dev/null 2>&1; then
    useradd -m builder
    echo "builder ALL=(ALL) NOPASSWD: ALL" >> /etc/sudoers
fi

chown -R builder .

sudo -u builder bash -c "updpkgsums && makepkg --printsrcinfo > .SRCINFO"

rm -f ./*.tar.gz

git add PKGBUILD droidloom-keymapper.install .SRCINFO

if git diff --cached --quiet; then
    echo "No changes detected, skipping push."
    exit 0
fi

git commit -m "release: update to ${PKGVER}-${new_rel}"
git push origin master
