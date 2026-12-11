#!/bin/bash
# Co noc o 3:00: pobierz nową wersję z GitHuba i uruchom program od nowa.
# Repozytorium jest publiczne, więc nie trzeba żadnych kluczy.
# Plik /etc/rejestracja/config.toml (hasło, magazyn) nie jest w repozytorium i zostaje bez zmian.
cd /opt/rejestracja || exit 1
if ! git pull --ff-only; then
    echo "Nie udało się pobrać aktualizacji (brak internetu?) - działam na obecnej wersji"
fi
systemctl restart rejestracja.service
