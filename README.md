# Rejestracja wejść i wyjść do magazynów (RFID)

Elektroniczna ewidencja osób wchodzących do magazynów (art. 33 ust. 2 pkt 6 ustawy z 13.06.2019, § 12 rozporządzenia z 5.08.2021).
Trzy magazyny, w każdym jest Raspberry Pi 4 z dwoma czytnikami breloków (wejście i wyjście) i ekranem dotykowym 7".
Każde wejście i wyjście zapisuje się od razu na karcie pamięci Raspberry, a potem trafia do wspólnego Arkusza Google.

## Jak działa

| Kto | Co robi | Co się dzieje |
|---|---|---|
| Pracownik | przykłada brelok do czytnika wejścia | ekran pokazuje niebieskie imię i nazwisko przez 3 s, w arkuszu powstaje wiersz WEJŚCIE |
| Pracownik | przykłada brelok do czytnika wyjścia | zielone imię i nazwisko, wiersz WYJŚCIE |
| Brelok spoza listy albo Nieaktywny | dowolny czytnik | czerwone ODMOWA, nic się nie zapisuje |
| Gość / kontrola | pracownik dotyka „+ Gość / Kontrola” i wypełnia formularz | wiersz WEJŚCIE, osoba widoczna na liście „W środku” (lista pokazuje też pracowników w środku) |
| Gość / kontrola wychodzi | pracownik dotyka „Wyjście” przy nazwisku | wiersz WYJŚCIE |

Ekran pyta „Czy ta osoba jest nadal w środku?” po 30 minutach od wejścia gościa lub kontroli i po 60 minutach od wejścia pracownika.
„Tak” odkłada pytanie o kolejne 30 lub 60 minut, a „Wyszedł” zapisuje wyjście. Bez reakcji przez 2 minuty program sam zapisuje wyjście z dopiskiem „wyjście automatyczne”.

Wyjście zapisuje się tylko, gdy osoba jest w środku, a wejście tylko, gdy jest na zewnątrz. W innym wypadku ekran pokazuje pomarańczowe „NIE ZAPISANO” i nic nie trafia do arkusza.
Po zapisanym odbiciu ten sam brelok jest ignorowany przez 30 sekund na tym samym czytniku i przez 10 sekund na drugim (wyjście zaraz po wejściu i odwrotnie).
Program zamyka się przez przytrzymanie ikony ✕ przez 3 sekundy i potwierdzenie. Uruchomi się znowu po restarcie Raspberry albo po `sudo systemctl start rejestracja`.
Bez internetu wpisy czekają na karcie i wysyłają się same, kiedy łącze wróci. Godzina jest oryginalna i nie ma duplikatów.
Raspberry Pi nie ma zegara z baterią. Odbicia zrobione po restarcie, zanim Pi pobierze czas z internetu, dostają poprawną godzinę po synchronizacji.
Lista pracowników jest pobierana z zakładki Pracownicy co 5 minut, a jej kopia zostaje na karcie.

## Zawartość

| Ścieżka | Co to jest |
|---|---|
| `rejestracja/` | program dla Raspberry Pi (Python): czytniki, ekran, baza na karcie, wysyłka do arkusza |
| `apps-script/Kod.gs` | skrypt wklejany w Arkusz Google: przyjmuje wpisy i oddaje listę pracowników |
| `system/` | instalator, usługa systemd i nocna aktualizacja o 3:00 |
| `config.example.toml` | wzór konfiguracji jednego Raspberry |
| `testy/` | testy bez sprzętu |

W repozytorium nie ma żadnych haseł. Token arkusza i ustawienia magazynu są tylko w `/etc/rejestracja/config.toml` na każdym Raspberry.

## Krok 1. Arkusz Google (raz)

1. Otwórz arkusz „Rejestracja wejść i wyjść”. Zakładki Suchy Las 1, Suchy Las 2, Warszawa i Pracownicy już są.
2. *Rozszerzenia → Apps Script*. Usuń przykładowy kod, wklej `apps-script/Kod.gs` i zapisz.
3. *Ustawienia projektu (koło zębate) → Właściwości skryptu → Dodaj*: nazwa `TOKEN`, wartość to długi losowy ciąg, np. 40 losowych liter i cyfr. Ten ciąg wpiszesz potem na każdym Raspberry.
4. *Wdróż → Nowe wdrożenie → Aplikacja internetowa*. Wykonaj jako: **Ja**. Kto ma dostęp: **Każdy**. Zatwierdź uprawnienia.
5. Skopiuj adres kończący się na `/exec` i otwórz go w przeglądarce. Powinno się pokazać `"Rejestracja wejść: skrypt działa"`.
6. Dostęp: w *Udostępnij* daj innym osobom tylko **Wyświetlający**. Edytować możesz tylko Ty, a wiersze dopisuje skrypt.
7. RODO: numery dowodów gości widzi każdy, kto ma dostęp do arkusza. Dlatego udostępniaj go tylko kierownictwu. Wpisy przechowujemy 5 lat, a starsze trzeba usunąć ręcznie.

„Każdy” w kroku 4 oznacza tylko tyle, że skrypt przyjmie dane od każdego, kto zna adres **i** token. Bez tokenu nic nie zapisze ani nie odczyta.

## Krok 2. Instalacja jednym poleceniem (każde Raspberry)

Podłącz ekran, oba czytniki i internet. Otwórz terminal na Raspberry i wklej polecenie dla tego magazynu:

| Magazyn | Polecenie |
|---|---|
| Suchy Las 1 | `curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh \| sudo bash -s -- "Suchy Las 1"` |
| Suchy Las 2 | `curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh \| sudo bash -s -- "Suchy Las 2"` |
| Warszawa Bema60 | `curl -fsSL https://raw.githubusercontent.com/son-a11y/rejestracja-wejsc-rfid/main/system/instaluj.sh \| sudo bash -s -- "Warszawa" "Warszawa Bema60"` |

Instalator pobiera program z GitHuba, instaluje pakiety, prosi o przyłożenie breloka do czytnika wejścia i potem wyjścia, pyta o hasło arkusza (TOKEN) i uruchamia program.
Działa na Raspberry Pi OS Lite i z pulpitem. Można go uruchomić ponownie: hasło i czytniki zostają.
Czytników jeszcze nie ma? Dodaj na końcu polecenia `--bez-czytnikow`, a po ich podłączeniu uruchom polecenie jeszcze raz bez tego dopisku.

Po instalacji:
- program startuje sam po włączeniu prądu, po błędzie i po zawieszeniu (systemd sprawdza go co minutę, a zawieszony cały Raspberry restartuje sprzętowy watchdog),
- codziennie o 3:00 Raspberry sprawdza GitHub i instaluje nową wersję,
- zamknięcie ikoną ✕ wyłącza program do następnego restartu albo `sudo systemctl start rejestracja`.

## Instalacja ręczna (krok po kroku)

Potrzebne: Raspberry Pi 4, karta microSD (zalecana *High Endurance*), oficjalny zasilacz 5,1 V / 3 A, Touch Display 2 na taśmie DSI, dwa czytniki USB oraz modem ZTE MF833N (Suchy Las) albo kabel do routera Mercusys (Warszawa).

1. Raspberry Pi Imager → **Raspberry Pi OS Lite (64-bit)**. W ustawieniach: nazwa hosta (`rpi-suchylas1`, `rpi-suchylas2`, `rpi-warszawa`), użytkownik i hasło, SSH włączone, strefa czasowa Europe/Warsaw.
2. Podłącz ekran, czytniki i internet. Zaloguj się przez SSH i wpisz:
   ```bash
   sudo apt-get install -y git
   sudo git clone https://github.com/son-a11y/rejestracja-wejsc-rfid.git /opt/rejestracja
   sudo bash /opt/rejestracja/system/install.sh
   ```
3. Sprawdź, który czytnik jest w którym gnieździe:
   ```bash
   cd /opt/rejestracja && sudo python3 -m rejestracja --wykryj
   ```
   Odbij brelok najpierw na czytniku wejścia, potem wyjścia, i zanotuj obie ścieżki. Oznacz gniazda USB naklejkami, bo czytnik rozpoznawany jest po gnieździe.
4. Uzupełnij `sudo nano /etc/rejestracja/config.toml`: `magazyn` (dokładnie jak nazwa zakładki), obie ścieżki czytników, `url` i `token` z Kroku 1. Jeśli obraz na ekranie jest do góry nogami, zmień `obrot = 90` na `270`.
5. Uruchom i obserwuj:
   ```bash
   sudo systemctl restart rejestracja
   journalctl -u rejestracja -f
   ```

### Raspberry Pi OS z pulpitem

Jeśli na Raspberry jest wersja z pulpitem (nie Lite), ekran należy do pulpitu i program musi się na nim wyświetlać.
Po krokach 2–4 wpisz z konta, którym logujesz się na pulpit:
```bash
sudo bash /opt/rejestracja/system/install-pulpit.sh
```
Skrypt uruchamia program jako ten użytkownik na jego pulpicie (pełny ekran), włącza automatyczne logowanie do pulpitu i wyłącza wygaszanie ekranu.
Jeśli pulpit sam obraca ekran do poziomu, program to wykrywa i nie obraca obrazu drugi raz.

## Aktualizacje

Co noc o 3:00 każde Raspberry samo pobiera nową wersję z GitHuba (`git pull`) i uruchamia program od nowa.
Repozytorium jest publiczne, więc Raspberry nie potrzebuje żadnych kluczy. Plik `/etc/rejestracja/config.toml` nie jest w repozytorium, więc aktualizacja go nie zmienia.
Nieodesłane wpisy i lista osób w środku zostają na karcie i przetrwają restart.

## Przydatne polecenia

```bash
journalctl -u rejestracja -n 100                         # ostatnie zdarzenia i błędy
sqlite3 /var/lib/rejestracja/rejestracja.db "select count(*) from zdarzenia where wyslane=0"   # ile czeka
systemctl list-timers rejestracja-aktualizacja.timer      # kiedy następna aktualizacja
sudo systemctl start rejestracja-aktualizacja.service     # aktualizacja teraz
```

Podgląd na zwykłym komputerze (bez czytników): `python3 -m rejestracja --config config.toml --demo`. Klawisz F1 symuluje wejście pierwszego pracownika z listy, F2 jego wyjście, a F3 obcy brelok.

Testy: `python3 -m unittest discover -t . -s testy` oraz `node testy/test_apps_script.js apps-script/Kod.gs`.
