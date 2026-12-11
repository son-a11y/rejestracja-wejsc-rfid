"""Reguły ewidencji: kto może wejść, co się zapisuje, pytania "czy nadal w środku?"."""
from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field

from .baza import Baza
from .config import Config
from .zegar import Zegar

log = logging.getLogger("rejestracja")

WEJSCIE, WYJSCIE = "WEJŚCIE", "WYJŚCIE"
PRACOWNIK = "Pracownik upoważniony"
GOSC = "Gość"
KONTROLA_WPA = "Kontrola WPA"
KONTROLA_MSWIA = "Kontrola MSWiA"
CELE_FORMULARZA = (GOSC, KONTROLA_WPA, KONTROLA_MSWIA)
WYJSCIE_AUTO = "wyjście automatyczne"


def norm(brelok) -> str:
    """'0001234567', 1234567 i "'0001234567" to ta sama karta."""
    s = str(brelok).strip().lstrip("'").lstrip("0")
    return s or "0"


@dataclass
class Komunikat:
    """To, co ekran pokazuje przez kilka sekund po odbiciu."""
    typ: str            # wejscie / wyjscie / odmowa / uwaga (nic nie zapisano)
    imie: str
    godzina: str
    opis: str = ""


@dataclass
class Pytanie:
    klucz: str
    imie: str
    cel: str
    pokazane_od: float | None = None   # licznik; od tej chwili biegną 2 minuty


@dataclass
class System:
    cfg: Config
    baza: Baza
    zegar: Zegar = field(default_factory=Zegar)

    def __post_init__(self):
        self.lock = threading.RLock()
        self.pracownicy: dict[str, dict] = {}
        self._ostatnie: dict[str, tuple[str, float]] = {}
        self._termin_pytania: dict[str, float] = {}   # klucz -> licznik, kiedy zapytać
        self.ustaw_pracownikow(self.baza.ustawienie("pracownicy", []), zapisz=False)
        teraz = self.zegar.licznik()
        for o in self.baza.osoby():   # po restarcie (np. nocna aktualizacja) liczymy od nowa
            self._termin_pytania[o["klucz"]] = teraz + self._interwal(o["typ"])

    # ------------------------------------------------------------------ lista pracowników
    def ustaw_pracownikow(self, wiersze: list[list], zapisz: bool = True) -> None:
        """wiersze z zakładki Pracownicy: [imię i nazwisko, brelok 1, brelok 2, status]"""
        mapa = {}
        for w in wiersze:
            w = list(w) + ["", "", "", ""]
            imie, b1, b2, status = (str(x).strip() for x in w[:4])
            if not imie or not (b1 or b2):
                continue
            aktywny = status.lower() == "aktywny"
            ident = norm(b1 or b2)
            for b in (b1, b2):
                if b:
                    mapa[norm(b)] = {"imie": imie, "aktywny": aktywny, "id": ident}
        with self.lock:
            self.pracownicy = mapa
        if zapisz:
            self.baza.zapisz_ustawienie("pracownicy", wiersze)

    # ------------------------------------------------------------------ zapis zdarzenia
    def _zapisz(self, imie, kierunek, cel, powod="", dokument="", brelok="") -> str:
        pewny = self.zegar.zsynchronizowany()
        teraz = self.zegar.teraz()
        self.baza.dodaj_zdarzenie({
            "id": str(uuid.uuid4()), "imie": imie, "kierunek": kierunek, "cel": cel,
            "powod": powod, "dokument": dokument, "brelok": brelok,
            "czas": teraz if pewny else None, "licznik": self.zegar.licznik(), "boot": self.zegar.boot,
        })
        log.info("%s %s (%s) %s %s", kierunek, imie, cel, powod, "" if pewny else "[czas do poprawienia]")
        return self.zegar.data_godzina(teraz)[1]

    def _interwal(self, typ: str) -> float:
        m = self.cfg.pytanie_pracownik_min if typ == "pracownik" else self.cfg.pytanie_gosc_min
        return m * 60

    def _wejdz(self, osoba: dict) -> None:
        osoba["wejscie"] = self.zegar.teraz()
        self.baza.zapisz_osobe(osoba)
        self._termin_pytania[osoba["klucz"]] = self.zegar.licznik() + self._interwal(osoba["typ"])

    def _wyjdz(self, klucz: str) -> dict | None:
        self._termin_pytania.pop(klucz, None)
        return self.baza.usun_osobe(klucz)

    # ------------------------------------------------------------------ odbicie breloka
    def odbicie(self, kierunek: str, brelok: str) -> Komunikat | None:
        """kierunek: WEJŚCIE (czytnik wejścia) albo WYJŚCIE (czytnik wyjścia)."""
        with self.lock:
            teraz = self.zegar.licznik()
            nr = norm(brelok)
            poprz = self._ostatnie.get(nr)
            if poprz is not None:
                kier_poprz, czas_poprz = poprz
                limit = self.cfg.blokada_powtorzen_s if kier_poprz == kierunek else self.cfg.blokada_zmiany_s
                if teraz - czas_poprz < limit:
                    return None   # 30 s na tym samym czytniku, 10 s między wyjściem a wejściem

            p = self.pracownicy.get(nr)
            if not p or not p["aktywny"]:
                log.info("ODMOWA brelok %s (%s)", brelok, "nieaktywny" if p else "spoza listy")
                return Komunikat("odmowa", "ODMOWA", self.zegar.data_godzina(self.zegar.teraz())[1],
                                 f"brelok {brelok} " + ("nieaktywny" if p else "spoza listy"))

            klucz = "P:" + p["id"]
            w_srodku = self.baza.osoba(klucz) is not None
            godz_teraz = self.zegar.data_godzina(self.zegar.teraz())[1]
            if kierunek == WEJSCIE and w_srodku:
                log.info("Pominięto WEJŚCIE %s: już jest w środku", p["imie"])
                return Komunikat("uwaga", p["imie"], godz_teraz, "już jest w środku")
            if kierunek == WYJSCIE and not w_srodku:
                log.info("Pominięto WYJŚCIE %s: nie ma wejścia", p["imie"])
                return Komunikat("uwaga", p["imie"], godz_teraz, "nie ma wejścia")

            self._ostatnie[nr] = (kierunek, teraz)
            godz = self._zapisz(p["imie"], kierunek, PRACOWNIK, brelok=brelok)
            if kierunek == WEJSCIE:
                self._wejdz({"klucz": klucz, "typ": "pracownik", "imie": p["imie"], "cel": PRACOWNIK, "brelok": brelok})
                return Komunikat("wejscie", p["imie"], godz, f"brelok {brelok}")
            self._wyjdz(klucz)
            return Komunikat("wyjscie", p["imie"], godz, f"brelok {brelok}")

    # ------------------------------------------------------------------ gość i kontrola
    @staticmethod
    def sprawdz_formularz(cel: str, imie: str, dokument: str, powod: str) -> str | None:
        if cel not in CELE_FORMULARZA:
            return "Wybierz: Gość, Kontrola WPA albo Kontrola MSWiA"
        if len(imie.split()) < 2:
            return "Wpisz imię i nazwisko"
        if not dokument.strip():
            return "Wpisz numer dokumentu"
        if cel == GOSC and not powod.strip():
            return "Wybierz albo wpisz powód wejścia"
        return None

    def wejscie_goscia(self, cel: str, imie: str, dokument: str, powod: str) -> Komunikat:
        blad = self.sprawdz_formularz(cel, imie, dokument, powod)
        if blad:
            raise ValueError(blad)
        imie, dokument = imie.strip(), dokument.strip().upper()
        powod = powod.strip() if cel == GOSC else ""
        with self.lock:
            godz = self._zapisz(imie, WEJSCIE, cel, powod, dokument)
            self._wejdz({"klucz": "G:" + uuid.uuid4().hex, "typ": "gosc", "imie": imie, "cel": cel,
                         "powod": powod, "dokument": dokument})
            return Komunikat("wejscie", imie, godz, cel)

    def w_srodku(self) -> list[dict]:
        """Wszyscy w środku (pracownicy, goście, kontrola), od najdawniejszego wejścia."""
        return self.baza.osoby()

    def goscie_w_srodku(self) -> list[dict]:
        return [o for o in self.baza.osoby() if o["typ"] == "gosc"]

    def wyjscie_osoby(self, klucz: str, automatyczne: bool = False) -> Komunikat | None:
        with self.lock:
            o = self._wyjdz(klucz)
            if not o:
                return None
            powod = o["powod"]
            if automatyczne:
                powod = (powod + "; " if powod else "") + WYJSCIE_AUTO
            godz = self._zapisz(o["imie"], WYJSCIE, o["cel"], powod, o["dokument"], o["brelok"])
            return Komunikat("wyjscie", o["imie"], godz, o["cel"] + (" (automatycznie)" if automatyczne else ""))

    # ------------------------------------------------------------------ "czy nadal w środku?"
    def pytanie_do_zadania(self) -> Pytanie | None:
        """Najstarsza osoba, której termin minął."""
        with self.lock:
            teraz = self.zegar.licznik()
            due = sorted((t, k) for k, t in self._termin_pytania.items() if t <= teraz)
            for _, k in due:
                o = self.baza.osoba(k)
                if o:
                    return Pytanie(k, o["imie"], o["cel"])
                self._termin_pytania.pop(k, None)
            return None

    def nadal_w_srodku(self, klucz: str) -> None:
        with self.lock:
            o = self.baza.osoba(klucz)
            if o:
                self._termin_pytania[klucz] = self.zegar.licznik() + self._interwal(o["typ"])
