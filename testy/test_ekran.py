"""Test ekranu bez monitora: rysuje wszystkie ekrany do plików PNG i klika jak palcem."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame

from rejestracja.baza import Baza
from rejestracja.ekran import Ekran, W, H
from rejestracja.logika import GOSC, WEJSCIE, WYJSCIE, System
from testy.test_system import PRACOWNICY, FakeZegar, cfg

ZRZUTY = Path(os.environ.get("ZRZUTY", tempfile.gettempdir())) / "zrzuty"


class Status:
    internet, w_kolejce, blad_arkusza = True, 0, ""


class FakeChmura:
    status = Status()

    class obudz:
        @staticmethod
        def set(): pass


class FakeCzytnik:
    def __init__(self, k): self.kierunek, self.podlaczony = k, True


class TestEkran(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.z = FakeZegar()
        self.s = System(cfg(self.tmp.name), Baza(Path(self.tmp.name)), self.z)
        self.s.ustaw_pracownikow(PRACOWNICY)
        self.e = Ekran(self.s, FakeChmura(), [FakeCzytnik(WEJSCIE), FakeCzytnik(WYJSCIE)])
        self.e.start_pygame()
        ZRZUTY.mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def zrzut(self, nazwa):
        self.e.rysuj()
        pygame.image.save(self.e.ekr, str(ZRZUTY / f"{nazwa}.png"))

    def dotknij(self, x, y):
        self.e.rysuj()          # przyciski aktualnego ekranu
        self.e.dotknij(x, y)

    def wpisz(self, tekst):
        """Dotyka klawiszy klawiatury ekranowej po kolei."""
        from rejestracja.ekran import KLAWIATURA
        for z in tekst.upper():
            self.e.rysuj()
            if z == " ":
                r = [r for r, a in self.e.przyciski if r.w == 5 * 100 + 4 * 5][0]
            else:
                wiersz = next(i for i, w in enumerate(KLAWIATURA) if z in w)
                kol = KLAWIATURA[wiersz].index(z)
                klawisze = [r for r, a in self.e.przyciski if r.w == 100 and r.h == 36]
                rzedy = sorted({r.y for r in klawisze})
                r = sorted([k for k in klawisze if k.y == rzedy[wiersz]], key=lambda k: k.x)[kol]
            self.e.dotknij(*r.center)

    def test_caly_scenariusz(self):
        self.s.cfg.pokaz_s = 0      # komunikat widać przez jedną klatkę (w programie 5 s)
        self.zrzut("1-spoczynek")
        self.e.odbicie(WEJSCIE, "0001234567")
        self.zrzut("2-wejscie")
        self.z.uplyw(31)
        self.e.komunikat_do = 0
        self.e.odbicie(WYJSCIE, "0001234567")
        self.zrzut("3-wyjscie")
        self.e.komunikat_do = 0
        self.e.odbicie(WEJSCIE, "0009998887")
        self.zrzut("4-odmowa")
        self.e.komunikat_do = 0
        self.e.rysuj()

        # formularz gościa: dotyk przycisku "+ Gość / Kontrola" (60..560, 340..520)
        self.dotknij(300, 430)
        self.assertIsNotNone(self.e.formularz)
        self.dotknij(W - 170, 171)          # Zapisz bez danych -> błąd
        self.zrzut("5a-formularz-blad")
        self.assertIn("imię", self.e.formularz.blad)
        self.wpisz("piotr zieliński")
        self.dotknij(940, 253)              # pole dokumentu
        self.wpisz("abc123456")
        self.dotknij(140, 331)              # powód "Serwis / konserwacja"
        self.zrzut("5-formularz")
        self.assertEqual(self.e.formularz.pola, {"imie": "Piotr Zieliński", "dokument": "ABC123456",
                                                 "powod": "Serwis / konserwacja"})
        self.dotknij(W - 170, 171)          # Zapisz wejście
        self.assertIsNone(self.e.formularz)
        self.e.komunikat_do = 0
        self.zrzut("6-spoczynek-z-gosciem")
        self.assertEqual(len(self.s.goscie_w_srodku()), 1)

        # pytanie po 30 minutach
        self.z.uplyw(30 * 60 + 1)
        self.zrzut("7-pytanie")
        self.assertIsNotNone(self.e.pytanie)
        self.dotknij(850, 505)              # "Wyszedł"
        self.e.komunikat_do = 0
        self.e.rysuj()
        self.assertEqual(self.s.goscie_w_srodku(), [])
        kier = [r[0] for r in self.s.baza.db.execute("SELECT kierunek FROM zdarzenia ORDER BY licznik")]
        self.assertEqual(kier, ["WEJŚCIE", "WYJŚCIE", "WEJŚCIE", "WYJŚCIE"])

    def test_kontrola_i_odlaczony_czytnik(self):
        self.e.czytniki[1].podlaczony = False
        FakeChmura.status.internet, FakeChmura.status.w_kolejce = False, 12
        self.zrzut("8-brak-internetu-i-czytnika")
        FakeChmura.status.internet, FakeChmura.status.w_kolejce = True, 0
        self.e.otworz_formularz()
        self.e.rysuj()
        self.dotknij(40 + 260 + 120, 171)   # Kontrola WPA
        self.zrzut("9-formularz-kontroli")
        self.assertEqual(self.e.formularz.cel, "Kontrola WPA")

    def test_obrot_dotyku(self):
        for obrot in (0, 90, 180, 270):
            self.s.cfg.obrot = obrot
            disp = (720, 1280) if obrot in (90, 270) else (1280, 720)
            okno = pygame.Surface(disp)
            self.e.ekr.fill((0, 0, 0))
            self.e.ekr.set_at((100, 200), (255, 0, 0))
            # gdzie trafił czerwony piksel na ekranie fizycznym?
            obr, rw, rh, skala, ox, oy = self.e._uklad(disp)
            surf = {90: lambda s: pygame.transform.rotate(s, -90), 270: lambda s: pygame.transform.rotate(s, 90),
                    180: lambda s: pygame.transform.rotate(s, 180)}.get(obrot, lambda s: s)(self.e.ekr)
            okno.blit(surf, (ox, oy))
            px = next((x, y) for x in range(disp[0]) for y in range(disp[1]) if okno.get_at((x, y))[0] == 255)
            self.assertEqual(tuple(round(c) for c in self.e.na_logiczne(px, disp)), (100, 200), obrot)

    def test_lista_w_srodku_z_pracownikami(self):
        self.s.cfg.pokaz_s = 0
        self.e.odbicie(WEJSCIE, "0001234567")
        self.s.wejscie_goscia(GOSC, "Piotr Zieliński", "ABC1", "Dostawa")
        self.e.rysuj(); self.e.komunikat_do = 0
        self.zrzut("13-w-srodku")
        self.assertEqual([o["typ"] for o in self.s.w_srodku()], ["pracownik", "gosc"])
        # przycisk Wyjście tylko przy gościu
        self.assertEqual(len([r for r, _ in self.e.przyciski if r.x == W - 250]), 1)

    def test_watchdog_systemd(self):
        import socket
        from rejestracja.ekran import powiadom_systemd
        sciezka = str(ZRZUTY.parent / f"notify-{os.getpid()}")
        if os.path.exists(sciezka):
            os.unlink(sciezka)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.bind(sciezka)
            os.environ["NOTIFY_SOCKET"] = sciezka
            try:
                powiadom_systemd("WATCHDOG=1")
                self.assertEqual(s.recv(100), b"WATCHDOG=1")
            finally:
                del os.environ["NOTIFY_SOCKET"]
                os.unlink(sciezka)

    def test_nazwa_na_ekranie(self):
        self.s.cfg.magazyn, self.s.cfg.nazwa_ekranu = "Warszawa", "Warszawa Bema60"
        self.zrzut("14-warszawa-bema60")

    def test_zamykanie_przytrzymaniem(self):
        self.e.rysuj()
        r = self.e.rect_zamknij
        self.e.dotknij(*r.center)
        self.e.puszczenie()                 # krótkie dotknięcie: nic
        self.e.rysuj()
        self.assertIsNone(self.e.potwierdzenie_od)
        self.e.dotknij(*r.center)
        self.e.zamykanie_od -= 3.1          # trzymane 3 s
        self.e.rysuj()
        self.zrzut("10-zamknac-program")
        self.assertIsNotNone(self.e.potwierdzenie_od)
        self.dotknij(350, 475)              # Nie
        self.assertIsNone(self.e.potwierdzenie_od)
        self.assertFalse(self.e.koniec)
        self.e.dotknij(*r.center); self.e.zamykanie_od -= 3.1; self.e.rysuj()
        self.dotknij(930, 475)              # Tak, zamknij
        self.assertTrue(self.e.koniec)

    def test_obrot_gdy_pulpit_juz_obrocil(self):
        self.s.cfg.obrot = 90
        self.assertEqual(self.e._uklad((1280, 720))[0], 0)    # okno już poziome: bez obrotu
        self.assertEqual(self.e._uklad((720, 1280))[0], 90)


if __name__ == "__main__":
    unittest.main()
