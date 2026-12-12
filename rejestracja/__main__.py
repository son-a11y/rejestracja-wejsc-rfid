"""Uruchomienie:
  python3 -m rejestracja --config /etc/rejestracja/config.toml   praca normalna
  python3 -m rejestracja --wykryj                                 który czytnik jest w którym gnieździe
  python3 -m rejestracja --config config.toml --demo              podgląd na komputerze (F1/F2/F3 = odbicia)
"""
import argparse
import logging
import os
import sys

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from .baza import Baza
from .chmura import Chmura
from .config import Config
from .czytniki import Czytnik, ustal_czytniki, wykryj
from .ekran import Ekran
from .logika import WEJSCIE, WYJSCIE, System


def main() -> None:
    ap = argparse.ArgumentParser(description="Rejestracja wejść i wyjść RFID")
    ap.add_argument("--config", default="/etc/rejestracja/config.toml")
    ap.add_argument("--wykryj", action="store_true")
    ap.add_argument("--ustal-czytniki", action="store_true", help="dla instalatora: wypisuje ścieżki wejścia i wyjścia")
    ap.add_argument("--demo", action="store_true", help="okno na komputerze, bez czytników")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.ustal_czytniki:
        wynik = ustal_czytniki()
        if not wynik:
            sys.exit(1)
        print(wynik[0])
        print(wynik[1])
        return
    if a.wykryj:
        try:
            wykryj()
        except KeyboardInterrupt:
            pass
        return
    try:
        cfg = Config.wczytaj(a.config)
    except (OSError, ValueError) as e:
        sys.exit(f"Błąd konfiguracji: {e}")
    if a.demo:
        cfg.obrot = 0
    system = System(cfg, Baza(cfg.katalog_danych))
    chmura = Chmura(system)
    chmura.start()
    czytniki = []
    ekran = Ekran(system, chmura, czytniki, demo=a.demo)
    if not a.demo:
        czytniki += [Czytnik(WEJSCIE, cfg.czytnik_wejscie, ekran.odbicie),
                     Czytnik(WYJSCIE, cfg.czytnik_wyjscie, ekran.odbicie)]
        for c in czytniki:
            c.start()
    ekran.run()


if __name__ == "__main__":
    main()
