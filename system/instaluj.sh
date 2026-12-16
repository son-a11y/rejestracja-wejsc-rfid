#!/bin/bash
# Instalacja jednym poleceniem na Raspberry Pi (Lite albo z pulpitem). Wklej w terminalu Raspberry:
#
#   Suchy Las 1:  curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh | sudo bash -s -- "Suchy Las 1"
#   Suchy Las 2:  curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh | sudo bash -s -- "Suchy Las 2"
#   Warszawa:     curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh | sudo bash -s -- "Warszawa" "Warszawa Bema60"
#
# Bez czytników (podłączysz później): dodaj na końcu --bez-czytnikow, a po podłączeniu uruchom polecenie ponownie bez tego.
# Pierwszy argument to nazwa zakładki w arkuszu, drugi (opcjonalny) to nazwa na ekranie.
# Skrypt pyta tylko o hasło arkusza (TOKEN) i prosi o odbicie breloka na obu czytnikach.
# Można go uruchomić ponownie: zachowuje hasło i czytniki, jeśli już są ustawione.
set -euo pipefail

REPO="https://github.com/son-a11y/rejestracja-wejsc-rfid.git"
KATALOG=/opt/rejestracja
CONFIG=/etc/rejestracja/config.toml
URL_ARKUSZA="https://script.google.com/macros/s/AKfycbyYySjoFwScSwuehsOACRrQwXPBpcZ62FzqsbEJlkhevavzHBl-rZiLmp9HzoYXT4ps/exec"

main() {
BEZ_CZYTNIKOW=""
ARGS=()
for a in "$@"; do
    if [ "$a" = "--bez-czytnikow" ]; then BEZ_CZYTNIKOW=1; else ARGS+=("$a"); fi
done
MAGAZYN="${ARGS[0]:-}"
NAZWA_EKRANU="${ARGS[1]:-}"
case "$MAGAZYN" in
    "Suchy Las 1"|"Suchy Las 2"|"Warszawa") ;;
    *) echo "Podaj magazyn: \"Suchy Las 1\", \"Suchy Las 2\" albo \"Warszawa\""; exit 1 ;;
esac
if [ "$(id -u)" != 0 ]; then echo "Uruchom przez sudo (patrz polecenie na górze pliku)"; exit 1; fi

echo "=== Rejestracja wejść: instalacja dla magazynu $MAGAZYN ${NAZWA_EKRANU:+($NAZWA_EKRANU)} ==="

echo "--- 1/5 Pobieranie programu z GitHuba"
export DEBIAN_FRONTEND=noninteractive
command -v git >/dev/null || { apt-get update && apt-get install -y git; }
if [ -d "$KATALOG/.git" ]; then
    git -C "$KATALOG" pull --ff-only
else
    git clone "$REPO" "$KATALOG"
fi
cd "$KATALOG"

echo "--- 2/5 Instalacja pakietów i usług (to może potrwać kilka minut)"
systemctl stop rejestracja.service 2>/dev/null || true
INSTALATOR=1 bash system/install.sh
install -m 644 system/rejestracja.service system/rejestracja-aktualizacja.service \
               system/rejestracja-aktualizacja.timer /etc/systemd/system/
systemctl daemon-reload

# obecne ustawienia (przy ponownej instalacji)
odczytaj() {
    python3 -c "import tomllib,sys
try: print(tomllib.load(open('$CONFIG','rb')).get('$1',''))
except Exception: print('')"
}
STARY_TOKEN="$(odczytaj token)"
WEJ="$(odczytaj czytnik_wejscie)"
WYJ="$(odczytaj czytnik_wyjscie)"
OBROT="$(odczytaj obrot)"; OBROT="${OBROT:-90}"

echo "--- 3/5 Czytniki breloków"
if [ -e "$WEJ" ] && [ -e "$WYJ" ] && [ "$WEJ" != "$WYJ" ]; then
    echo "Czytniki już ustawione:"
    echo "  wejście: $WEJ"
    echo "  wyjście: $WYJ"
    read -r -p "Zostawić tak? [T/n] " odp < /dev/tty || odp=""
    case "$odp" in n|N) WEJ="" ;; esac
else
    WEJ=""
fi
if [ -z "$WEJ" ] && [ -n "$BEZ_CZYTNIKOW" ]; then
    echo "Instalacja bez czytników. Gdy je podłączysz, uruchom to samo polecenie bez --bez-czytnikow."
    WEJ="/dev/input/by-path/brak-czytnika-wejscia"
    WYJ="/dev/input/by-path/brak-czytnika-wyjscia"
elif [ -z "$WEJ" ]; then
    WYNIK="$(python3 -m rejestracja --ustal-czytniki)" || { echo "Nie ustalono czytników. Sprawdź podłączenie i uruchom polecenie jeszcze raz."; exit 1; }
    WEJ="$(echo "$WYNIK" | sed -n 1p)"
    WYJ="$(echo "$WYNIK" | sed -n 2p)"
fi

echo "--- 4/5 Hasło arkusza"
TOKEN="$STARY_TOKEN"
if [ -z "$TOKEN" ] || [ "$TOKEN" = "WKLEJ-TOKEN" ]; then
    TOKEN=""
    while [ -z "$TOKEN" ]; do
        read -r -s -p "Wpisz hasło arkusza (TOKEN, nie będzie widoczne) i Enter: " TOKEN < /dev/tty; echo
    done
else
    echo "Hasło już zapisane na tym Raspberry - zostaje."
fi

MAGAZYN="$MAGAZYN" NAZWA_EKRANU="$NAZWA_EKRANU" WEJ="$WEJ" WYJ="$WYJ" URL="$URL_ARKUSZA" TOKEN="$TOKEN" OBROT="$OBROT" \
python3 - "$CONFIG" <<'PY'
import json, os, sys
e = os.environ
q = lambda v: json.dumps(v, ensure_ascii=False)
tekst = f"""# Konfiguracja tego Raspberry (zapisana przez system/instaluj.sh). Nie wrzucaj do repozytorium.
magazyn = {q(e['MAGAZYN'])}
nazwa_ekranu = {q(e['NAZWA_EKRANU'])}
czytnik_wejscie = {q(e['WEJ'])}
czytnik_wyjscie = {q(e['WYJ'])}
url = {q(e['URL'])}
token = {q(e['TOKEN'])}
obrot = {int(e['OBROT'])}
"""
with open(sys.argv[1], "w") as f:
    f.write(tekst)
PY
chown root:rejestracja "$CONFIG"; chmod 640 "$CONFIG"

echo "--- 5/5 Uruchamianie"
if [ "$(systemctl get-default)" = "graphical.target" ]; then
    bash system/install-pulpit.sh
else
    systemctl enable rejestracja.service
    systemctl restart rejestracja.service
    sleep 5
    systemctl --no-pager --lines=5 status rejestracja.service || true
fi

echo
echo "=== Gotowe: $MAGAZYN ${NAZWA_EKRANU:+($NAZWA_EKRANU)} ==="
echo "Program startuje sam po włączeniu prądu i po błędzie. Codziennie o 3:00 sprawdza aktualizacje na GitHubie."
echo "Najlepiej teraz zrób próbę: sudo reboot"
}

# całość w funkcji: bash wczytuje cały skrypt, zanim zacznie (bezpieczne przy curl | bash)
main "$@"
