#!/bin/bash
# Dla Raspberry Pi OS Z PULPITEM (wersja z ekranem graficznym).
# Program pokazuje się wtedy na pulpicie zalogowanego użytkownika, na pełnym ekranie.
# Uruchom jako zwykły użytkownik pulpitu, przez sudo:
#   sudo bash /opt/rejestracja/system/install-pulpit.sh
# Można uruchamiać wiele razy. Zwykły install.sh musi być zrobiony wcześniej.
set -euo pipefail
cd /opt/rejestracja

UZYTKOWNIK="${SUDO_USER:-}"
if [ -z "$UZYTKOWNIK" ] || [ "$UZYTKOWNIK" = root ]; then
    UZYTKOWNIK="$(getent passwd 1000 | cut -d: -f1)"
fi
UID_U="$(id -u "$UZYTKOWNIK")"
DOM="$(getent passwd "$UZYTKOWNIK" | cut -d: -f6)"
echo "Użytkownik pulpitu: $UZYTKOWNIK (uid $UID_U)"

# dostęp do czytników i do pliku konfiguracji
usermod -aG input,video,render,rejestracja "$UZYTKOWNIK"

# świeża wersja usługi (stara wymuszała SDL_VIDEODRIVER=kmsdrm)
install -m 644 system/rejestracja.service /etc/systemd/system/

# usługa działa jako użytkownik pulpitu i rysuje na jego ekranie
install -d /etc/systemd/system/rejestracja.service.d
cat > /etc/systemd/system/rejestracja.service.d/pulpit.conf <<KONIEC
[Unit]
StartLimitIntervalSec=0

[Service]
User=$UZYTKOWNIK
SupplementaryGroups=rejestracja
Environment=REJESTRACJA_PULPIT=1
Environment=SDL_VIDEODRIVER=
Environment=XDG_RUNTIME_DIR=/run/user/$UID_U
Environment=DISPLAY=:0
Environment=XAUTHORITY=$DOM/.Xauthority
Environment=SDL_AUDIODRIVER=dummy
RestartSec=5
KONIEC

# start od razu do pulpitu, bez logowania; ekran nie gaśnie
if command -v raspi-config >/dev/null; then
    raspi-config nonint do_boot_behaviour B4 || true
    raspi-config nonint do_blanking 1 || true
fi
# konsola tty1 nie przeszkadza pulpitowi - przywracamy ją
systemctl enable getty@tty1.service >/dev/null 2>&1 || true

systemctl daemon-reload
systemctl restart rejestracja.service
sleep 8
systemctl --no-pager --lines=5 status rejestracja.service || true
echo
echo "Gotowe. Program powinien być na ekranie. Logi: journalctl -u rejestracja -f"
