#!/bin/bash
# Codziennie o 3:00: sprawdza GitHub, pobiera nową wersję i uruchamia program od nowa.
# Repozytorium jest publiczne, więc nie trzeba żadnych kluczy.
# Plik /etc/rejestracja/config.toml (hasło, magazyn, czytniki) nie jest w repozytorium i zostaje bez zmian.
cd /opt/rejestracja || exit 1
przed=$(git rev-parse HEAD)
if git pull --ff-only; then
    if [ "$przed" != "$(git rev-parse HEAD)" ]; then
        echo "Nowa wersja: $(git log -1 --format='%h %s')"
        # nowe wersje plików usług (ustawienia pulpitu w rejestracja.service.d zostają)
        install -m 644 system/rejestracja.service system/rejestracja-aktualizacja.service \
                       system/rejestracja-aktualizacja.timer /etc/systemd/system/
        systemctl daemon-reload
    else
        echo "Brak nowej wersji"
    fi
else
    echo "Nie udało się pobrać aktualizacji (brak internetu?) - działam na obecnej wersji"
fi
systemctl restart rejestracja.service
