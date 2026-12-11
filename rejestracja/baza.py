"""Lokalna baza SQLite na karcie Raspberry: zdarzenia (kolejka do arkusza),
osoby w środku i kopia listy pracowników. Zapis jest natychmiastowy i odporny
na zanik prądu (synchronous=FULL)."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMAT = """
CREATE TABLE IF NOT EXISTS zdarzenia (
    id        TEXT PRIMARY KEY,
    imie      TEXT NOT NULL,
    kierunek  TEXT NOT NULL,          -- WEJŚCIE / WYJŚCIE
    cel       TEXT NOT NULL,
    powod     TEXT NOT NULL DEFAULT '',
    dokument  TEXT NOT NULL DEFAULT '',
    brelok    TEXT NOT NULL DEFAULT '',
    czas      REAL,                   -- epoch; NULL dopóki zegar nie jest pewny
    licznik   REAL NOT NULL,          -- sekundy od startu systemu
    boot      TEXT NOT NULL,
    wyslane   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS zdarzenia_kolejka ON zdarzenia(wyslane) WHERE wyslane = 0;

CREATE TABLE IF NOT EXISTS w_srodku (
    klucz     TEXT PRIMARY KEY,       -- P:<brelok> dla pracownika, G:<uuid> dla gościa/kontroli
    typ       TEXT NOT NULL,          -- pracownik / gosc
    imie      TEXT NOT NULL,
    cel       TEXT NOT NULL,
    powod     TEXT NOT NULL DEFAULT '',
    dokument  TEXT NOT NULL DEFAULT '',
    brelok    TEXT NOT NULL DEFAULT '',
    wejscie   REAL                    -- epoch wejścia (do wyświetlenia)
);

CREATE TABLE IF NOT EXISTS ustawienia (klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL);
"""

POLA_ZD = ["id", "imie", "kierunek", "cel", "powod", "dokument", "brelok", "czas", "licznik", "boot"]
POLA_WS = ["klucz", "typ", "imie", "cel", "powod", "dokument", "brelok", "wejscie"]


class Baza:
    def __init__(self, katalog: Path):
        katalog.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(katalog / "rejestracja.db", isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMAT)

    # ---- zdarzenia
    def dodaj_zdarzenie(self, z: dict) -> None:
        with self.lock:
            self.db.execute(f"INSERT INTO zdarzenia ({','.join(POLA_ZD)}) VALUES ({','.join('?' * len(POLA_ZD))})",
                            [z[k] for k in POLA_ZD])

    def do_wyslania(self, limit: int = 200) -> list[dict]:
        """Tylko zdarzenia z pewną godziną (czas IS NOT NULL)."""
        with self.lock:
            cur = self.db.execute(f"SELECT {','.join(POLA_ZD)} FROM zdarzenia WHERE wyslane = 0 AND czas IS NOT NULL "
                                  "ORDER BY czas LIMIT ?", (limit,))
            return [dict(zip(POLA_ZD, r)) for r in cur.fetchall()]

    def oznacz_wyslane(self, ids: list[str]) -> None:
        with self.lock:
            self.db.executemany("UPDATE zdarzenia SET wyslane = 1 WHERE id = ?", [(i,) for i in ids])

    def ile_w_kolejce(self) -> int:
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM zdarzenia WHERE wyslane = 0").fetchone()[0]

    def popraw_czasy(self, boot: str, teraz: float, licznik_teraz: float) -> int:
        """Nadaje prawdziwą godzinę zdarzeniom z bieżącego rozruchu zapisanym przed synchronizacją."""
        with self.lock:
            cur = self.db.execute("UPDATE zdarzenia SET czas = ? - (? - licznik) WHERE czas IS NULL AND boot = ?",
                                  (teraz, licznik_teraz, boot))
            return cur.rowcount

    def czasy_z_poprzednich_rozruchow(self, boot: str, teraz: float, licznik_teraz: float) -> int:
        """Zdarzenia sprzed synchronizacji z wcześniejszego rozruchu (prąd zaniknął dwa razy, zanim
        był internet). Dokładnej godziny nie da się odtworzyć: przyjmujemy ostatni znany czas
        i oznaczamy wpis dopiskiem "czas niepewny"."""
        with self.lock:
            cur = self.db.execute(
                "UPDATE zdarzenia SET czas = ?, powod = TRIM(powod || ' (czas niepewny)') "
                "WHERE czas IS NULL AND boot != ?", (teraz, boot))
            return cur.rowcount

    # ---- osoby w środku
    def zapisz_osobe(self, o: dict) -> None:
        with self.lock:
            self.db.execute(f"INSERT OR REPLACE INTO w_srodku ({','.join(POLA_WS)}) VALUES ({','.join('?' * len(POLA_WS))})",
                            [o.get(k, "") if k != "wejscie" else o.get(k) for k in POLA_WS])

    def usun_osobe(self, klucz: str) -> dict | None:
        with self.lock:
            o = self.osoba(klucz)
            self.db.execute("DELETE FROM w_srodku WHERE klucz = ?", (klucz,))
            return o

    def osoba(self, klucz: str) -> dict | None:
        with self.lock:
            r = self.db.execute(f"SELECT {','.join(POLA_WS)} FROM w_srodku WHERE klucz = ?", (klucz,)).fetchone()
            return dict(zip(POLA_WS, r)) if r else None

    def osoby(self) -> list[dict]:
        with self.lock:
            cur = self.db.execute(f"SELECT {','.join(POLA_WS)} FROM w_srodku ORDER BY wejscie")
            return [dict(zip(POLA_WS, r)) for r in cur.fetchall()]

    # ---- ustawienia (kopia listy pracowników)
    def zapisz_ustawienie(self, klucz: str, wartosc) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO ustawienia VALUES (?, ?)", (klucz, json.dumps(wartosc)))

    def ustawienie(self, klucz: str, domyslnie=None):
        with self.lock:
            r = self.db.execute("SELECT wartosc FROM ustawienia WHERE klucz = ?", (klucz,)).fetchone()
            return json.loads(r[0]) if r else domyslnie
