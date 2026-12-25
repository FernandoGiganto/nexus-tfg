#!/usr/bin/env bash
# Ejecutar únicamente en un runner efímero dedicado. No pasar secretos a la VM.
set -euo pipefail
umask 077
work=$(mktemp -d)
git archive HEAD install.sh scripts/bootstrap.sh nexus web tests > "$work/source.tar"
cd "$work"
image=noble-server-cloudimg-amd64.img
base=https://cloud-images.ubuntu.com/noble/current
for file in SHA256SUMS SHA256SUMS.gpg "$image"; do
    curl -fsSL --retry 3 "$base/$file" -o "$file"
done
gpgv --keyring /usr/share/keyrings/ubuntu-cloudimage-keyring.gpg SHA256SUMS.gpg SHA256SUMS
awk -v img="*$image" '$2==img {print}' SHA256SUMS | tee verified | sha256sum -c -
cat verified
qemu-img resize "$image" 12G
ssh-keygen -q -t ed25519 -N '' -f guest
cat >user-data <<CLOUD
#cloud-config
ssh_authorized_keys:
  - $(cat guest.pub)
ssh_pwauth: false
CLOUD
cloud-localds seed.img user-data
accel=tcg
if [[ -c /dev/kvm ]]; then
    sudo setfacl -m "u:$(id -un):rw" /dev/kvm
    accel=kvm
fi
echo "QEMU · $accel"
qemu-system-x86_64 -accel "$accel" -m 2560 -smp 2 -display none -serial file:console.log \
  -drive "file=$image,format=qcow2,if=virtio" -drive file=seed.img,format=raw,if=virtio \
  -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:2222-:22 -no-reboot &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
guest() {
    ssh -i guest -p 2222 -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new \
        -o UserKnownHostsFile="$work/known" ubuntu@127.0.0.1 "$@"
}
for _ in {1..100}; do
    if guest true 2>/dev/null; then break; fi
    kill -0 "$pid"
    sleep 3
done
guest 'cloud-init status --wait && mkdir nexus && tar -xf - -C nexus' < source.tar
guest 'cd nexus && bash -se' <<'GUEST'
set -eu
. /etc/os-release
echo "$PRETTY_NAME"
test "$VERSION_ID" = 24.04
if command -v docker; then exit 1; fi
if ./install.sh --check; then exit 1; fi
if printf 'n\n' | ./install.sh; then exit 1; fi
test ! -e .state
if command -v docker; then exit 1; fi
# La salida del instalador contiene el enlace privado. Nunca se envía al registro.
umask 077
mkfifo answers
exec 3<>answers
./install.sh < answers >startup.log 2>&1 &
launcher=$!
printf 's\ny\n' >&3
for _ in {1..120}; do
    if grep -q 'grupo docker mediante sudo' startup.log; then
        printf 's\n' >&3
        break
    fi
    if ! kill -0 "$launcher" 2>/dev/null || grep -q 'Acceso privado' startup.log; then break; fi
    sleep 2
done
for _ in {1..120}; do
    if grep -q 'Acceso privado' startup.log; then break; fi
    if ! kill -0 "$launcher" 2>/dev/null; then break; fi
    sleep 3
done
if ! grep -q 'Acceso privado' startup.log; then
    grep -vE 'Acceso privado|http://127.0.0.1' startup.log | tail -25
    exit 1
fi
python3 -c 'from urllib.request import urlopen; assert b"NEXUS" in urlopen("http://127.0.0.1:8787/").read()'
docker compose version
test "$(stat -c %u .state/state.json)" = "$(id -u)"
sudo /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs env HOME="$HOME" NEXUS_LIVE=1 python3 -m unittest discover -s tests -p test_lab.py
echo 'Panel accesible y recuperación comprobada en una VM nueva.'
GUEST
