"""Testy bez sprzętu:  cd rejestracja-rfid && python3 -m unittest discover -v testy"""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from rejestracja.baza import Baza
from rejestracja.chmura import Chmura
from rejestracja.config import Config
from rejestracja.czytniki import Dekoder
from rejestracja.logika import GOSC, KONTROLA_WPA, PRACOWNIK, WEJSCIE, WYJSCIE, System

PRACOWNICY = [["Jan Kowalski", "0001234567", "0001234568", "Aktywny"],
              ["Anna Nowak", "0007654321", "", "Aktywny"],
              ["Tomasz Lis", "0005550001", "", "Nieaktywny"]]


class FakeZegar:
    def __init__(self):
        self.t = 1765353492.0      # 2025-12-10 08:58:12 UTC
        self.l = 1000.0
        self.sync = True
        self.boot = "boot-1"

    def zsynchronizowany(self): return self.sync
    def teraz(self): return self.t
    def licznik(self): return self.l
    def uplyw(self, s):
        self.t += s
        self.l += s

    @staticmethod
    def data_godzina(e):
        from rejestracja.zegar import Zegar
        return Zegar.data_godzina(e)


def cfg(katalog, url="http://127.0.0.1:1/exec", token="sekret"):
    return Config(magazyn="Suchy Las 1", czytnik_wejscie="/x", czytnik_wyjscie="/y", url=url, token=token,
                  katalog_danych=Path(katalog), obrot=0)


class Baza_(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.z = FakeZegar()
        self.s = System(cfg(self.tmp.name), Baza(Path(self.tmp.name)), self.z)
        self.s.ustaw_pracownikow(PRACOWNICY)

    def tearDown(self):
        self.tmp.cleanup()

    def wiersze(self):
        return self.s.baza.db.execute("SELECT imie, kierunek, cel, powod, dokument, brelok FROM zdarzenia ORDER BY licznik").fetchall()


class TestDekoder(unittest.TestCase):
    def test_numer(self):
        kody = {"0": 11, **{str(i): i + 1 for i in range(1, 10)}}
        d = Dekoder()
        wynik = [d.klawisz(kody[c], i * 0.01) for i, c in enumerate("0001234567")] + [d.klawisz(28, 0.2)]
        self.assertEqual(wynik[-1], "0001234567")
        self.assertIsNone(Dekoder().klawisz(28, 0))


class TestPracownicy(Baza_):
    def test_wejscie_wyjscie_dwa_breloki(self):
        k = self.s.odbicie(WEJSCIE, "0001234567")
        self.assertEqual((k.typ, k.imie), ("wejscie", "Jan Kowalski"))
        self.z.uplyw(3600 - 1)
        k = self.s.odbicie(WYJSCIE, "0001234568")          # drugi brelok tej samej osoby
        self.assertEqual((k.typ, k.imie), ("wyjscie", "Jan Kowalski"))
        self.assertEqual(self.wiersze(), [("Jan Kowalski", WEJSCIE, PRACOWNIK, "", "", "0001234567"),
                                          ("Jan Kowalski", WYJSCIE, PRACOWNIK, "", "", "0001234568")])
        self.assertEqual(self.s.baza.osoby(), [])

    def test_odmowa(self):
        self.assertEqual(self.s.odbicie(WEJSCIE, "0009998887").typ, "odmowa")   # spoza listy
        self.assertEqual(self.s.odbicie(WEJSCIE, "0005550001").typ, "odmowa")   # Nieaktywny
        self.assertEqual(self.wiersze(), [])

    def test_blokady_30_i_10_s(self):
        self.assertEqual(self.s.odbicie(WEJSCIE, "0007654321").typ, "wejscie")
        self.z.uplyw(5)
        self.assertIsNone(self.s.odbicie(WYJSCIE, "0007654321"))   # drugi czytnik przed 10 s
        self.z.uplyw(4)
        self.assertIsNone(self.s.odbicie(WYJSCIE, "0007654321"))   # 9 s
        self.z.uplyw(2)
        self.assertEqual(self.s.odbicie(WYJSCIE, "0007654321").typ, "wyjscie")   # 11 s
        self.z.uplyw(20)
        self.assertIsNone(self.s.odbicie(WYJSCIE, "0007654321"))   # ten sam czytnik przed 30 s
        self.z.uplyw(11)
        self.assertEqual(self.s.odbicie(WEJSCIE, "0007654321").typ, "wejscie")
        self.assertEqual(len(self.wiersze()), 3)

    def test_wyjscie_bez_wejscia(self):
        k = self.s.odbicie(WYJSCIE, "0007654321")
        self.assertEqual((k.typ, k.imie), ("uwaga", "Anna Nowak"))
        self.assertIn("nie ma wejścia", k.opis)
        self.assertEqual(len(self.wiersze()), 0)
        # odrzucone wyjście nie blokuje wejścia
        self.assertEqual(self.s.odbicie(WEJSCIE, "0007654321").typ, "wejscie")

    def test_drugie_wejscie(self):
        self.s.odbicie(WEJSCIE, "0007654321")
        self.z.uplyw(31)
        k = self.s.odbicie(WEJSCIE, "0007654321")
        self.assertEqual(k.typ, "uwaga")
        self.assertIn("już jest w środku", k.opis)
        self.assertEqual(len(self.wiersze()), 1)

    def test_status_zmieniony_na_nieaktywny(self):
        self.s.ustaw_pracownikow([["Anna Nowak", "0007654321", "", "Nieaktywny"]])
        self.assertEqual(self.s.odbicie(WEJSCIE, "0007654321").typ, "odmowa")

    def test_lista_przetrwa_restart(self):
        s2 = System(self.s.cfg, self.s.baza, self.z)
        self.assertEqual(s2.odbicie(WEJSCIE, "0007654321").imie, "Anna Nowak")


class TestGoscie(Baza_):
    def test_walidacja(self):
        with self.assertRaisesRegex(ValueError, "powód"):
            self.s.wejscie_goscia(GOSC, "Piotr Zieliński", "ABC123", "")
        with self.assertRaisesRegex(ValueError, "imię i nazwisko"):
            self.s.wejscie_goscia(GOSC, "Piotr", "ABC123", "Dostawa")
        with self.assertRaisesRegex(ValueError, "dokumentu"):
            self.s.wejscie_goscia(KONTROLA_WPA, "Marek Wiśniewski", "", "")

    def test_gosc_i_kontrola(self):
        self.s.wejscie_goscia(GOSC, "Piotr Zieliński", "abc123456", "Serwis alarmu")
        self.s.wejscie_goscia(KONTROLA_WPA, "Marek Wiśniewski", "123/45", "cokolwiek")
        w = self.s.goscie_w_srodku()
        self.assertEqual([o["imie"] for o in w], ["Piotr Zieliński", "Marek Wiśniewski"])
        self.s.wyjscie_osoby(w[0]["klucz"])
        self.assertEqual(self.wiersze(), [
            ("Piotr Zieliński", WEJSCIE, GOSC, "Serwis alarmu", "ABC123456", ""),
            ("Marek Wiśniewski", WEJSCIE, KONTROLA_WPA, "", "123/45", ""),   # przy kontroli powód pusty
            ("Piotr Zieliński", WYJSCIE, GOSC, "Serwis alarmu", "ABC123456", "")])

    def test_pytania_30_i_60_minut(self):
        self.s.wejscie_goscia(GOSC, "Piotr Zieliński", "ABC1", "Dostawa")
        self.s.odbicie(WEJSCIE, "0007654321")
        self.z.uplyw(29 * 60)
        self.assertIsNone(self.s.pytanie_do_zadania())
        self.z.uplyw(61)
        p = self.s.pytanie_do_zadania()
        self.assertEqual(p.imie, "Piotr Zieliński")
        self.s.nadal_w_srodku(p.klucz)                      # "Tak" -> znowu za 30 min
        self.z.uplyw(30 * 60)                                # 61 min od wejścia pracownika
        p = self.s.pytanie_do_zadania()       # pracownik: 60 min (termin wcześniejszy niż gościa)
        self.assertEqual(p.imie, "Anna Nowak")
        self.s.wyjscie_osoby(p.klucz, automatyczne=True)
        self.assertEqual(self.wiersze()[-1],
                         ("Anna Nowak", WYJSCIE, PRACOWNIK, "wyjście automatyczne", "", "0007654321"))


class TestZegar(Baza_):
    def test_poprawa_godzin_po_synchronizacji(self):
        self.z.sync = False
        self.z.t = 1700000000.0          # zły czas po starcie bez internetu
        self.s.odbicie(WEJSCIE, "0007654321")
        self.assertEqual(self.s.baza.do_wyslania(), [])   # nie wysyłamy z niepewną godziną
        self.z.uplyw(120)
        self.z.sync = True
        self.z.t = 1765353492.0          # prawdziwy czas, 120 s po odbiciu
        Chmura(self.s).popraw_zegar()
        z = self.s.baza.do_wyslania()[0]
        self.assertAlmostEqual(z["czas"], 1765353492.0 - 120)

    def test_poprzedni_rozruch(self):
        self.z.sync = False
        self.s.odbicie(WEJSCIE, "0007654321")
        self.z.boot = "boot-2"
        self.z.sync = True
        Chmura(self.s).popraw_zegar()
        self.assertIn("czas niepewny", self.s.baza.do_wyslania()[0]["powod"])


# ------------------------------------------------------------------ udawany skrypt arkusza
class FakeArkusz(BaseHTTPRequestHandler):
    wiersze, widziane, awaria, wynik = [], set(), False, None

    def log_message(self, *a): pass

    def do_POST(self):
        if FakeArkusz.awaria:
            self.send_response(503); self.end_headers(); return
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if d["token"] != "sekret":
            FakeArkusz.wynik = {"ok": False, "blad": "zły token"}
        elif d["akcja"] == "pracownicy":
            FakeArkusz.wynik = {"ok": True, "pracownicy": PRACOWNICY}
        else:
            nowe = [w for w in d["wiersze"] if w["id"] not in FakeArkusz.widziane]
            FakeArkusz.widziane |= {w["id"] for w in nowe}
            FakeArkusz.wiersze += [(d["magazyn"], w) for w in nowe]
            FakeArkusz.wynik = {"ok": True, "dodano": len(nowe)}
        self.send_response(302); self.send_header("Location", "/wynik"); self.end_headers()

    def do_GET(self):
        b = json.dumps(FakeArkusz.wynik).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b)


class TestChmura(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        FakeArkusz.wiersze, FakeArkusz.widziane, FakeArkusz.awaria = [], set(), False
        srv = HTTPServer(("127.0.0.1", 0), FakeArkusz)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}/exec"
        self.z = FakeZegar()
        self.s = System(cfg(self.tmp.name, self.url), Baza(Path(self.tmp.name)), self.z)
        self.ch = Chmura(self.s)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lista_i_wysylka_offline(self):
        self.ch.pobierz_pracownikow()
        self.assertEqual(self.s.odbicie(WEJSCIE, "0001234567").imie, "Jan Kowalski")
        self.s.wejscie_goscia(GOSC, "Piotr Zieliński", "ABC1", "Dostawa")
        FakeArkusz.awaria = True                       # brak LTE
        with self.assertRaises(Exception):
            self.ch.wyslij()
        self.assertEqual(self.s.baza.ile_w_kolejce(), 2)
        FakeArkusz.awaria = False
        self.assertEqual(self.ch.wyslij(), 2)
        mag, w = FakeArkusz.wiersze[0]
        self.assertEqual(mag, "Suchy Las 1")
        self.assertEqual((w["data"], w["godzina"], w["imie"], w["kierunek"], w["cel"], w["brelok"]),
                         (*self.z.data_godzina(self.z.t), "Jan Kowalski", "WEJŚCIE", PRACOWNIK, "0001234567"))
        self.s.baza.db.execute("UPDATE zdarzenia SET wyslane = 0")   # ponowna wysyłka
        self.ch.wyslij()
        self.assertEqual(len(FakeArkusz.wiersze), 2)                  # bez duplikatów

    def test_zly_token(self):
        self.s.cfg.token = "zly"
        self.ch.krok()
        self.assertEqual(self.ch.status.blad_arkusza, "zły token")


if __name__ == "__main__":
    unittest.main()
