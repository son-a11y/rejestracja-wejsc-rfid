#!/bin/bash
# Instalacja na Raspberry Pi OS Lite (64-bit). Uruchom z katalogu /opt/rejestracja:
#   sudo bash /opt/rejestracja/system/install.sh
set -euo pipefail
cd /opt/rejestracja
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y git python3 python3-evdev python3-pygame fonts-dejavu-core sqlite3
apt-get install -y fonts-inter || true   # ładniejsza czcionka, jeśli dostępna

id rejestracja &>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin rejestracja
usermod -aG input,video,render rejestracja

install -d -m 750 -o root -g rejestracja /etc/rejestracja
if [ ! -f /etc/rejestracja/config.toml ]; then
    install -m 640 -o root -g rejestracja config.example.toml /etc/rejestracja/config.toml
fi

# sprzętowy watchdog: gdy cały Raspberry się zawiesi, sam się zrestartuje
install -d /etc/systemd/system.conf.d
printf '[Manager]\nRuntimeWatchdogSec=15\n' > /etc/systemd/system.conf.d/watchdog.conf
systemctl daemon-reexec || true

timedatectl set-timezone Europe/Warsaw
timedatectl set-ntp true

chmod +x system/aktualizuj.sh
install -m 644 system/rejestracja.service /etc/systemd/system/
install -m 644 system/rejestracja-aktualizacja.service /etc/systemd/system/
install -m 644 system/rejestracja-aktualizacja.timer /etc/systemd/system/
# ekran należy do programu, nie do konsoli logowania
systemctl disable --now getty@tty1.service || true
systemctl daemon-reload
systemctl enable rejestracja.service rejestracja-aktualizacja.timer
systemctl start rejestracja-aktualizacja.timer

[ -n "${INSTALATOR:-}" ] && exit 0
echo
echo "Zainstalowano. Dalej:"
echo " 1) sudo python3 -m rejestracja --wykryj      (odbij brelok na obu czytnikach)"
echo " 2) sudo nano /etc/rejestracja/config.toml   (magazyn, czytniki, url, token)"
echo " 3) sudo systemctl restart rejestracja && journalctl -u rejestracja -f"
