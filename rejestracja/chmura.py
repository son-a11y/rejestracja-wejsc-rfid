"""Wysyłka do Arkusza Google (przez skrypt Apps Script) i pobieranie listy pracowników.

Działa w osobnym wątku. Brak internetu niczego nie blokuje: zdarzenia czekają
w bazie i wysyłają się, gdy łącze wróci. Skrypt arkusza pomija zdarzenia, które
już dostał, więc ponowna wysyłka nie robi duplikatów."""
from __future__ import annotations

import json
import logging
import socket
import ssl
import threading
import time
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from .logika import System

log = logging.getLogger("rejestracja")


@dataclass
class Status:
    internet: bool = False
    w_kolejce: int = 0
    blad_arkusza: str = ""      # np. zły token albo brak zakładki


class Chmura(threading.Thread):
    def __init__(self, system: System):
        super().__init__(daemon=True, name="chmura")
        self.s = system
        self.cfg = system.cfg
        self.status = Status(w_kolejce=system.baza.ile_w_kolejce())
        self.obudz = threading.Event()
        self.ctx = ssl.create_default_context()
        self._ostatnia_lista = float("-inf")   # lista od razu po starcie
        self._ostatni_test = float("-inf")
        self._przerwa = 10.0

    # ---------------------------------------------------------------- HTTP
    def _post(self, dane: dict) -> dict:
        body = json.dumps({"token": self.cfg.token, **dane}).encode()
        req = urllib.request.Request(self.cfg.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        # Google odpowiada przekierowaniem 302, urllib idzie za nim i odbiera wynik
        with urllib.request.urlopen(req, timeout=30, context=self.ctx) as r:
            tekst = r.read().decode("utf-8", errors="replace")
        try:
            odp = json.loads(tekst)
        except ValueError:
            raise RuntimeError("arkusz zwrócił nieoczekiwaną odpowiedź") from None
        if not odp.get("ok"):
            raise PermissionError(odp.get("blad", "arkusz odrzucił dane"))
        return odp

    def _test_internetu(self) -> bool:
        host = urlparse(self.cfg.url).hostname or "script.google.com"
        try:
            with socket.create_connection((host, 443), timeout=5):
                return True
        except OSError:
            return False

    # ---------------------------------------------------------------- zadania
    def popraw_zegar(self) -> None:
        z = self.s.zegar
        if z.zsynchronizowany():
            n = self.s.baza.popraw_czasy(z.boot, z.teraz(), z.licznik())
            m = self.s.baza.czasy_z_poprzednich_rozruchow(z.boot, z.teraz(), z.licznik())
            if n or m:
                log.info("Poprawiono godziny %d zdarzeń (niepewne: %d)", n, m)

    def wyslij(self) -> int:
        razem = 0
        while True:
            paczka = self.s.baza.do_wyslania(200)
            if not paczka:
                return razem
            wiersze = []
            for z in paczka:
                data, godz = self.s.zegar.data_godzina(z["czas"])
                wiersze.append({"id": z["id"], "data": data, "godzina": godz, "imie": z["imie"],
                                "kierunek": z["kierunek"], "cel": z["cel"], "powod": z["powod"],
                                "dokument": z["dokument"], "brelok": z["brelok"]})
            self._post({"akcja": "zapisz", "magazyn": self.cfg.magazyn, "wiersze": wiersze})
            self.s.baza.oznacz_wyslane([z["id"] for z in paczka])
            razem += len(paczka)

    def pobierz_pracownikow(self) -> None:
        odp = self._post({"akcja": "pracownicy"})
        self.s.ustaw_pracownikow(odp.get("pracownicy", []))
        log.info("Lista pracowników: %d osób", len(odp.get("pracownicy", [])))

    def krok(self) -> None:
        """Jeden obrót pętli (wydzielony dla testów)."""
        teraz = time.monotonic()
        self.popraw_zegar()
        if teraz - self._ostatni_test > 30 or not self.status.internet:
            self.status.internet = self._test_internetu()
            self._ostatni_test = teraz
        try:
            if teraz - self._ostatnia_lista > self.cfg.lista_pracownikow_co_s:
                self.pobierz_pracownikow()
                self._ostatnia_lista = teraz
            n = self.wyslij()
            if n:
                log.info("Wysłano do arkusza: %d", n)
            self.status.blad_arkusza = ""
            self.status.internet = True
            self._przerwa = 10.0
        except PermissionError as e:
            self.status.blad_arkusza = str(e)
            log.error("Arkusz odrzucił dane: %s", e)
            self._przerwa = 60.0
        except Exception as e:
            self.status.internet = self._test_internetu()
            self._przerwa = min(self._przerwa * 2, 300)
            log.warning("Brak połączenia z arkuszem (%s), ponowię za %.0f s", e, self._przerwa)
        self.status.w_kolejce = self.s.baza.ile_w_kolejce()

    def run(self) -> None:
        while True:
            self.krok()
            self.obudz.wait(self._przerwa)
            self.obudz.clear()
            time.sleep(0.5)   # zbierz kilka odbić w jedną wysyłkę
