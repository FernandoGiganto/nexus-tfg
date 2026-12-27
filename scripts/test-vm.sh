#!/usr/bin/env bash
# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
# Ejecutar únicamente en un runner efímero dedicado. No pasar secretos a la VM.
set -euo pipefail
umask 077
work=$(mktemp -d)
git archive HEAD install.sh scripts/bootstrap.sh scripts/apt-progress.sh scripts/vm_panel.py scripts/pilot.py scripts/pilot_events.py scripts/pilot_results.py scripts/maintenance.py nexus web tests > "$work/source.tar"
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
  -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:2222-:22 &
pid=$!
cleanup() {
    echo 'Apagando la VM de prueba.'
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
}
trap cleanup EXIT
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
echo 'Control negativo · diagnóstico sin Docker. Se espera un rechazo.'
if ./install.sh --check; then exit 1; fi
echo 'Control negativo · cancelar APT antes de modificar el entorno.'
if printf 'n\n' | ./install.sh; then exit 1; fi
test ! -e .state
if command -v docker; then exit 1; fi
# La salida del instalador contiene el enlace privado. Nunca se envía al registro.
umask 077
echo 'Prueba de instalación · autorizar paquetes y arranque temporal.'
mkfifo answers
exec 3<>answers
./install.sh < answers >startup.log 2>&1 &
launcher=$!
# Aceptar las dependencias y conservar la versión base del sistema para el ensayo.
printf 's\nn\ny\n' >&3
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
for step in 'Actualizando los índices' 'APT · Instalando' 'Preparación con APT completada' 'Iniciando el panel' 'No compartas el enlace'; do
    grep -Fq "$step" startup.log
    echo "Fase verificada · $step"
done
if grep -Eq '^(Get:[0-9]+ |Setting up |Unpacking |[[:xdigit:]]+: Pull complete)' startup.log; then
    echo 'La salida compacta contiene mensajes repetitivos de APT o Docker.' >&2
    exit 1
fi
# Resolver la actualización completa sin alterar el sistema base del ensayo.
sudo apt-get --simulate --no-remove --with-new-pkgs upgrade >upgrade.log
python3 -c 'from urllib.request import urlopen; assert b"NEXUS" in urlopen("http://127.0.0.1:8787/").read()'
python3 scripts/vm_panel.py register
kill -TERM "$launcher"
wait "$launcher" || true
exec 3>&-
flock -w 15 .state/lock true
test "$(stat -c %u .state/accounts.json)" = "$(id -u)"
docker compose version
test "$(stat -c %u .state/state.json)" = "$(id -u)"
python3 -m unittest discover -s tests -p test_recovery.py
for suite in test_lab.py test_ownership.py test_kuma.py test_gitea.py test_patches.py test_profiles.py test_updates.py test_decisions.py test_tailnet.py test_pilot_events.py test_maintenance.py test_backup.py test_backup_agent.py; do
  sudo /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs env HOME="$HOME" NEXUS_LIVE=1 python3 -m unittest discover -s tests -p "$suite"
done
echo 'Piloto local con reglas · un arranque autorizado y tres controles.'
sudo /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs env HOME="$HOME" python3 -m scripts.pilot
echo 'Mantenimiento con reglas · dos abstenciones, un parche y un candidato defectuoso.'
sudo /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs env HOME="$HOME" python3 -m scripts.maintenance
sudo ss -Htanp 'sport = :8787'
if printf 'n\n' | ./install.sh --enable-service >cancel.log 2>&1; then exit 1; fi
cat cancel.log
grep -q 'Operación cancelada' cancel.log
test ! -e /etc/systemd/system/nexus-tfg.service
printf 's\n' | ./install.sh --enable-service
systemctl is-enabled nexus-tfg.service
systemctl is-active nexus-tfg.service
sudo systemd-analyze verify /etc/systemd/system/nexus-tfg.service
test "$(systemctl show nexus-tfg.service -p User --value)" = "$(id -u)"
if id -nG | grep -qw docker; then exit 1; fi
python3 scripts/vm_panel.py install
cat /proc/sys/kernel/random/boot_id > before-boot
sudo systemd-run --quiet --on-active=2s /usr/bin/systemctl reboot
GUEST

echo 'Esperando un nuevo arranque de la misma máquina virtual.'
for _ in {1..100}; do
    if guest 'test "$(cat /proc/sys/kernel/random/boot_id)" != "$(cat nexus/before-boot)" && systemctl is-active --quiet nexus-tfg.service' 2>/dev/null; then
        break
    fi
    kill -0 "$pid"
    sleep 3
done
guest 'cd nexus && bash -se' <<'GUEST'
set -eu
test "$(cat /proc/sys/kernel/random/boot_id)" != "$(cat before-boot)"
systemctl is-active nexus-tfg.service
python3 scripts/vm_panel.py reboot
sudo systemctl restart nexus-tfg.service
python3 scripts/vm_panel.py restart
sudo journalctl -u nexus-tfg.service --no-pager > service.log
if grep -qE 'Acceso privado|8787/#' service.log; then exit 1; fi
printf 's\n' | ./install.sh --disable-service
test ! -e /etc/systemd/system/nexus-tfg.service
test -s .state/accounts.json
test -s .state/state.json
test -s .state/state-web-2.json
if systemctl is-active --quiet nexus-tfg.service; then exit 1; fi
echo 'Instalación, reinicio, permisos y retirada de la unidad verificados.'
# Segundo estado, esta vez con alta y arranque persistente en una invocación.
umask 077
exec 3<>answers
NEXUS_STATE="$PWD/.first" ./install.sh --setup-service <answers >setup.log 2>&1 &
launcher=$!
printf 'n\n' >&3
for _ in {1..60}; do
    if grep -q 'grupo docker mediante sudo' setup.log; then
        printf 's\n' >&3
        break
    fi
    if grep -q 'Acceso privado' setup.log; then break; fi
    kill -0 "$launcher"
    sleep 1
done
for _ in {1..60}; do
    if grep -q 'Acceso privado' setup.log; then break; fi
    kill -0 "$launcher"
    sleep 1
done
grep -q 'Acceso privado' setup.log
python3 scripts/vm_panel.py enroll
printf 's\n' >&3
wait "$launcher" || { grep -vE 'https?://|/#' setup.log | tail -10; exit 1; }
exec 3>&-
systemctl is-enabled nexus-tfg.service
systemctl is-active nexus-tfg.service
python3 scripts/vm_panel.py enrolled
printf 's\n' | ./install.sh --disable-service
echo 'Alta y arranque persistente desde el instalador verificados.'
GUEST
