"""Konfiguracja jednego Raspberry Pi (plik /etc/rejestracja/config.toml).

Hasło (token) do arkusza jest tylko w tym lokalnym pliku. Repozytorium go nie zawiera.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    magazyn: str                      # nazwa zakładki w arkuszu: "Suchy Las 1" / "Suchy Las 2" / "Warszawa"
    czytnik_wejscie: str              # /dev/input/by-path/...-event-kbd
    czytnik_wyjscie: str
    url: str                          # adres aplikacji Apps Script (…/exec)
    token: str                        # hasło do skryptu arkusza
    katalog_danych: Path = Path("/var/lib/rejestracja")
    nazwa_ekranu: str = ""            # nazwa magazynu na ekranie, gdy inna niż zakładka (np. "Warszawa Bema60")
    naglowek: str = "Magazyn Bazowy Son Of Gun Sp. z o.o."   # u góry ekranu, z nazwą magazynu w nawiasie
    obrot: int = 90                   # Touch Display 2 jest pionowy: 90 lub 270 = poziomo
    pelny_ekran: bool = True
    blokada_powtorzen_s: float = 30   # ten sam brelok na tym samym czytniku po zapisanym odbiciu
    blokada_zmiany_s: float = 10      # ten sam brelok na drugim czytniku (wyjście po wejściu i odwrotnie)
    pokaz_s: float = 5                # jak długo widać imię i nazwisko
    pytanie_gosc_min: float = 30      # pytanie "czy nadal w środku?" dla gościa i kontroli
    pytanie_pracownik_min: float = 60
    czas_na_reakcje_s: float = 120    # brak reakcji = wyjście automatyczne
    lista_pracownikow_co_s: float = 300

    @staticmethod
    def wczytaj(sciezka: str | Path) -> "Config":
        with open(sciezka, "rb") as f:
            d = tomllib.load(f)
        brak = [k for k in ("magazyn", "czytnik_wejscie", "czytnik_wyjscie", "url", "token") if not d.get(k)]
        if brak:
            raise ValueError(f"W {sciezka} brakuje: {', '.join(brak)}")
        pola = {k: v for k, v in d.items() if k in Config.__dataclass_fields__}
        if "katalog_danych" in pola:
            pola["katalog_danych"] = Path(pola["katalog_danych"])
        if pola.get("obrot", 90) not in (0, 90, 180, 270):
            raise ValueError("obrot musi być 0, 90, 180 lub 270")
        return Config(**pola)
