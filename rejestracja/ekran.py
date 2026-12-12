"""Ekran dotykowy 7" (Raspberry Pi Touch Display 2), w poziomie 1280x720.

Ekrany: spoczynek (z listą gości w środku), wejście (niebieski), wyjście (zielony),
odmowa (czerwony), formularz gościa/kontroli i pytanie "czy nadal w środku?".
Rysujemy na płaszczyźnie 1280x720 i obracamy ją do pionowego ekranu (obrot w config)."""
from __future__ import annotations

import os
import queue
import time
from datetime import datetime
from pathlib import Path

import pygame

from .logika import CELE_FORMULARZA, GOSC, Komunikat, Pytanie, System

W, H = 1280, 720
BG, BAR, TXT, MUT = (15, 23, 42), (30, 41, 59), (248, 250, 252), (148, 163, 184)
POLE, RAMKA, AKTYWNA = (30, 41, 59), (71, 85, 105), (96, 165, 250)
ZIELONY, CZERWONY, BURSZTYN = (34, 197, 94), (239, 68, 68), (245, 158, 11)
KOLOR = {"wejscie": (29, 78, 216), "wyjscie": (21, 128, 61), "odmowa": (185, 28, 28), "uwaga": (194, 65, 12)}
NAPIS = {"wejscie": "WEJŚCIE", "wyjscie": "WYJŚCIE", "odmowa": "ODMOWA", "uwaga": "NIE ZAPISANO"}
ZAMKNIJ_PRZYTRZYMAJ_S = 3     # ile trzeba trzymać ikonę ✕
ZAMKNIJ_POTWIERDZ_S = 15      # po tylu sekundach pytanie „Zamknąć program?” znika
FIOLET, KLAWISZ, SZARY, NIEBIESKI = (124, 58, 237), (51, 65, 85), (71, 85, 105), (37, 99, 235)
POWODY = ["Serwis / konserwacja", "Dostawa", "Odbiór", "Audyt"]
KLAWIATURA = ["1234567890", "QWERTYUIOP", "ASDFGHJKLŁ", "ZXCVBNMĄĘÓ", "ĆŃŚŹŻ-/.,"]
LIMIT_FORMULARZA_S = 120

_CZCIONKI = {
    "Bold": ["/usr/share/fonts/opentype/inter/Inter-Bold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "SemiBold": ["/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "Medium": ["/usr/share/fonts/opentype/inter/Inter-Medium.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}


class Czcionki:
    def __init__(self):
        self._c = {}

    def __call__(self, waga: str, rozmiar: int) -> pygame.font.Font:
        k = (waga, rozmiar)
        if k not in self._c:
            sciezka = next((p for p in _CZCIONKI[waga] if Path(p).exists()), None)
            self._c[k] = pygame.font.Font(sciezka, rozmiar)
        return self._c[k]


def wielkie_litery(pole: str, tekst: str) -> str:
    """Imię i nazwisko: każde słowo z wielkiej litery. Dokument: wielkie. Powód: zdanie."""
    if pole == "dokument":
        return tekst.upper()
    if pole == "imie":
        return "-".join(" ".join(s[:1].upper() + s[1:].lower() for s in cz.split(" ")) for cz in tekst.split("-"))
    return tekst[:1].upper() + tekst[1:].lower()


def powiadom_systemd(wiadomosc: str) -> None:
    """Sygnał „żyję” dla systemd (WatchdogSec w usłudze). Bez systemd nic nie robi."""
    adres = os.environ.get("NOTIFY_SOCKET")
    if not adres:
        return
    import socket
    if adres.startswith("@"):
        adres = "\0" + adres[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(adres)
            s.sendall(wiadomosc.encode())
    except OSError:
        pass


class Formularz:
    def __init__(self):
        self.cel = GOSC
        self.pola = {"imie": "", "dokument": "", "powod": ""}
        self.aktywne = "imie"
        self.blad = ""
        self.dotkniety = time.monotonic()

    def kolejnosc(self) -> list[str]:
        return ["imie", "dokument", "powod"] if self.cel == GOSC else ["imie", "dokument"]

    def znak(self, z: str) -> None:
        self.blad = ""
        p = self.aktywne
        if len(self.pola[p]) < 40:
            self.pola[p] = wielkie_litery(p, self.pola[p] + z)

    def usun(self) -> None:
        self.pola[self.aktywne] = self.pola[self.aktywne][:-1]

    def dalej(self) -> None:
        k = self.kolejnosc()
        self.aktywne = k[(k.index(self.aktywne) + 1) % len(k)] if self.aktywne in k else k[0]


class Ekran:
    def __init__(self, system: System, chmura, czytniki: list, demo: bool = False):
        self.s, self.chmura, self.czytniki, self.demo = system, chmura, czytniki, demo
        self.cfg = system.cfg
        self.zdarzenia: queue.Queue[Komunikat] = queue.Queue()
        self.komunikat: Komunikat | None = None
        self.komunikat_do = 0.0
        self.formularz: Formularz | None = None
        self.pytanie: Pytanie | None = None
        self.strona_listy = 0
        self.rect_zamknij = pygame.Rect(60, 556, 72, 72)
        self.zamykanie_od = None      # kiedy zaczęto trzymać ✕
        self.potwierdzenie_od = None  # kiedy pokazano pytanie o zamknięcie
        self.koniec = False
        self.przyciski: list[tuple[pygame.Rect, callable]] = []

    # ---------------------------------------------------------------- z wątku czytnika
    def odbicie(self, kierunek: str, brelok: str) -> None:
        k = self.s.odbicie(kierunek, brelok)
        if k:
            self.zdarzenia.put(k)
            if self.chmura:
                self.chmura.obudz.set()

    def _pokaz(self, k: Komunikat | None) -> None:
        if k:
            self.zdarzenia.put(k)
            if self.chmura:
                self.chmura.obudz.set()

    # ---------------------------------------------------------------- rysowanie: narzędzia
    def tekst(self, t, waga, rozmiar, kolor, x=None, y=0, srodek=True, max_szer=None):
        f = self.f(waga, rozmiar)
        while max_szer and f.size(t)[0] > max_szer and rozmiar > 18:
            rozmiar -= 4
            f = self.f(waga, rozmiar)
        img = f.render(t, True, kolor)
        if srodek:
            x = (W - img.get_width()) // 2 if x is None else x - img.get_width() // 2
        self.ekr.blit(img, (x, y))
        return img.get_width()

    def przycisk(self, rect, napis, kolor, akcja, waga="SemiBold", rozmiar=30, kolor_tekstu=TXT):
        r = pygame.Rect(rect)
        pygame.draw.rect(self.ekr, kolor, r, border_radius=14)
        f = self.f(waga, rozmiar)
        while f.size(napis)[0] > r.w - 16 and rozmiar > 14:
            rozmiar -= 2
            f = self.f(waga, rozmiar)
        img = f.render(napis, True, kolor_tekstu)
        self.ekr.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2))
        if akcja:
            self.przyciski.append((r, akcja))

    def ramka(self) -> None:
        self.ekr.fill(BG)
        pygame.draw.rect(self.ekr, BAR, (0, 0, W, 84))
        teraz = datetime.now()
        zegar = teraz.strftime("%d.%m.%Y   %H:%M")
        f = self.f("SemiBold", 38)
        szer_zegara = f.size(zegar)[0]
        self.tekst(zegar, "SemiBold", 38, TXT, x=W - 32 - szer_zegara, y=20, srodek=False)
        nazwa = self.cfg.nazwa_ekranu or self.cfg.magazyn
        naglowek = f"{self.cfg.naglowek} ({nazwa})" if self.cfg.naglowek else nazwa
        rozm, max_szer = 38, W - 64 - szer_zegara - 40
        fn = self.f("Bold", rozm)
        while fn.size(naglowek)[0] > max_szer and rozm > 20:
            rozm -= 2
            fn = self.f("Bold", rozm)
        img = fn.render(naglowek, True, TXT)
        self.ekr.blit(img, (32, (84 - img.get_height()) // 2))
        if not self.s.zegar.zsynchronizowany():
            self.tekst("czas niepotwierdzony", "Medium", 24, BURSZTYN, y=H - 52)
        # pasek stanu
        pygame.draw.rect(self.ekr, BAR, (0, H - 72, W, 72))
        st = self.chmura.status if self.chmura else None
        online = bool(st and st.internet)
        pygame.draw.circle(self.ekr, ZIELONY if online else CZERWONY, (44, H - 38), 12)
        self.tekst("Internet: " + ("połączony" if online else "brak połączenia"), "Medium", 28, TXT, x=70, y=H - 54, srodek=False)
        if st and st.blad_arkusza:
            zt, zk = f"arkusz: {st.blad_arkusza}", CZERWONY
        elif st and st.w_kolejce:
            zt, zk = f"na dysku, {st.w_kolejce} czeka na wysłanie", BURSZTYN
        else:
            zt, zk = "wszystko wysłane", ZIELONY
        zt = "Zapis: " + zt
        fz = self.f("Medium", 28)
        szer = fz.size(zt)[0]
        pygame.draw.circle(self.ekr, zk, (W - 32 - szer - 26, H - 38), 12)
        self.tekst(zt, "Medium", 28, TXT, x=W - 32 - szer, y=H - 54, srodek=False)

    # ---------------------------------------------------------------- ekrany
    def ekran_spoczynku(self) -> None:
        self.ramka()
        self.tekst(datetime.now().strftime("%H:%M:%S"), "Bold", 110, TXT, x=60, y=104, srodek=False)
        odlaczone = [c.kierunek for c in self.czytniki if not c.podlaczony]
        if odlaczone:
            nazwy = {"WEJŚCIE": "wejścia", "WYJŚCIE": "wyjścia"}
            self.tekst("Odłączony czytnik " + " i ".join(nazwy.get(o, o) for o in odlaczone) + "!", "SemiBold", 30, CZERWONY,
                       x=60, y=250, srodek=False)
        else:
            self.tekst("Pracownik: przyłóż brelok", "Medium", 34, MUT, x=60, y=250, srodek=False)
        self.przycisk((60, 340, 500, 180), "+ Gość / Kontrola", FIOLET, self.otworz_formularz, "Bold", 40)
        self.ikona_zamknij()

        osoby = self.s.w_srodku()
        self.tekst(f"W środku ({len(osoby)}):" if osoby else "Nikogo w środku", "SemiBold", 28, MUT,
                   x=640, y=110, srodek=False)
        na_stronie = 4
        stron = max(1, (len(osoby) + na_stronie - 1) // na_stronie)
        self.strona_listy %= stron
        for i, o in enumerate(osoby[self.strona_listy * na_stronie:(self.strona_listy + 1) * na_stronie]):
            y = 160 + i * 110
            gosc = o["typ"] != "pracownik"
            szer = 330 if gosc else W - 720
            pygame.draw.rect(self.ekr, BAR, (640, y, W - 680, 95), border_radius=14)
            pygame.draw.rect(self.ekr, FIOLET if gosc else NIEBIESKI, (640, y, 8, 95),
                             border_top_left_radius=14, border_bottom_left_radius=14)
            self.tekst(o["imie"], "Bold", 32, TXT, x=665, y=y + 8, srodek=False, max_szer=szer)
            od = datetime.fromtimestamp(o["wejscie"]).strftime("%H:%M") if o["wejscie"] else ""
            opis = f"{o['cel']} · od {od}" if gosc else f"Pracownik · od {od}"
            self.tekst(opis, "Medium", 24, MUT, x=665, y=y + 54, srodek=False, max_szer=szer)
            if gosc:   # pracownik wychodzi brelokiem
                self.przycisk((W - 250, y + 18, 190, 60), "Wyjście", KOLOR["wyjscie"],
                              lambda k=o["klucz"]: self._pokaz(self.s.wyjscie_osoby(k)), "Bold", 28)
        if stron > 1:
            self.przycisk((640, 600, W - 680, 40), f"Więcej ({self.strona_listy + 1}/{stron})", SZARY,
                          self._nastepna_strona, "SemiBold", 24)

    def ikona_zamknij(self) -> None:
        r = self.rect_zamknij
        pygame.draw.rect(self.ekr, BAR, r, border_radius=14)
        d = 20
        for a, b in (((r.centerx - d, r.centery - d), (r.centerx + d, r.centery + d)),
                     ((r.centerx - d, r.centery + d), (r.centerx + d, r.centery - d))):
            pygame.draw.line(self.ekr, MUT, a, b, 5)
        if self.zamykanie_od is not None:
            ile = min(1.0, (time.monotonic() - self.zamykanie_od) / ZAMKNIJ_PRZYTRZYMAJ_S)
            pygame.draw.arc(self.ekr, CZERWONY, r.inflate(10, 10), 1.5708, 1.5708 + ile * 6.2832, 6)
            self.tekst("Trzymaj, aby zamknąć program", "Medium", 24, MUT, x=r.right + 20, y=r.y + 22, srodek=False)

    def ekran_zamkniecia(self) -> None:
        self.ramka()
        pygame.draw.rect(self.ekr, (30, 41, 59), (40, 112, W - 80, H - 212), border_radius=28)
        self.tekst("Zamknąć program?", "Bold", 72, TXT, y=170)
        self.tekst("Do restartu Raspberry odbicia nie będą zapisywane.", "Medium", 32, MUT, y=280)
        self.przycisk((100, 400, 500, 150), "Nie", SZARY, self._nie_zamykaj, "Bold", 44)
        self.przycisk((680, 400, 500, 150), "Tak, zamknij", CZERWONY, self._zamknij, "Bold", 44)

    def _nie_zamykaj(self):
        self.potwierdzenie_od = None

    def _zamknij(self):
        self.koniec = True

    def _nastepna_strona(self):
        self.strona_listy += 1

    def ekran_komunikatu(self, k: Komunikat) -> None:
        self.ramka()
        pygame.draw.rect(self.ekr, KOLOR[k.typ], (40, 112, W - 80, H - 212), border_radius=28)
        self.tekst(NAPIS[k.typ], "Bold", 64, (255, 255, 255), y=150)
        self.tekst(k.imie if k.typ != "odmowa" else "Brelok nieznany lub nieaktywny", "Bold", 100, (255, 255, 255),
                   y=265, max_szer=W - 140)
        self.tekst(f"godz. {k.godzina}   {k.opis}", "Medium", 40, (226, 232, 240), y=420, max_szer=W - 140)

    def ekran_pytania(self, p: Pytanie) -> None:
        self.ramka()
        pygame.draw.rect(self.ekr, (180, 83, 9), (40, 112, W - 80, H - 212), border_radius=28)
        self.tekst("Czy ta osoba jest nadal w środku?", "SemiBold", 40, (255, 237, 213), y=135)
        self.tekst(p.imie, "Bold", 84, (255, 255, 255), y=195, max_szer=W - 140)
        self.tekst(p.cel, "Medium", 34, (255, 237, 213), y=300)
        zostalo = max(0, self.cfg.czas_na_reakcje_s - (time.monotonic() - p.pokazane_od))
        self.tekst(f"Bez odpowiedzi za {int(zostalo) // 60}:{int(zostalo) % 60:02d} zapiszę wyjście automatycznie",
                   "Medium", 28, (255, 237, 213), y=355)
        self.przycisk((100, 430, 500, 150), "Tak, jest w środku", NIEBIESKI, self._odp_tak, "Bold", 40)
        self.przycisk((680, 430, 500, 150), "Wyszedł", KOLOR["wyjscie"], self._odp_wyszedl, "Bold", 40)

    def _odp_tak(self):
        self.s.nadal_w_srodku(self.pytanie.klucz)
        self.pytanie = None

    def _odp_wyszedl(self):
        self._pokaz(self.s.wyjscie_osoby(self.pytanie.klucz))
        self.pytanie = None

    # ---------------------------------------------------------------- formularz
    def otworz_formularz(self):
        self.formularz = Formularz()

    def ekran_formularza(self, fm: Formularz) -> None:
        self.ramka()
        pygame.draw.rect(self.ekr, FIOLET, (0, 84, W, 56))
        self.tekst("Gość / Kontrola", "Bold", 36, TXT, x=40, y=92, srodek=False)
        self.przycisk((W - 200, 92, 170, 40), "Anuluj", (0, 0, 0), self._anuluj, "SemiBold", 26)
        for i, cel in enumerate(CELE_FORMULARZA):
            wyb = fm.cel == cel
            self.przycisk((40 + i * 260, 150, 240, 42), cel, FIOLET if wyb else KLAWISZ,
                          lambda c=cel: self._wybierz_cel(c), "Bold" if wyb else "SemiBold", 24)
        self.przycisk((W - 300, 150, 260, 42), "Zapisz wejście", NIEBIESKI, self._zapisz, "Bold", 26)
        self.pole((40, 228, 590, 50), "Imię i nazwisko", "imie", fm)
        self.pole((650, 228, 590, 50), "Nr dowodu" if fm.cel == GOSC else "Nr legitymacji służbowej", "dokument", fm)
        if fm.cel == GOSC:
            self.tekst("Powód wejścia (dotknij albo wpisz):", "Medium", 20, MUT, x=40, y=286, srodek=False)
            for i, pw in enumerate(POWODY):
                wyb = fm.pola["powod"] == pw
                self.przycisk((40 + i * 215, 312, 205, 38), pw, (76, 29, 149) if wyb else KLAWISZ,
                              lambda p=pw: self._wybierz_powod(p), "SemiBold", 20)
            self.pole((905, 312, 335, 38), "", "powod", fm, rozmiar=24)
        if fm.blad:
            self.tekst(fm.blad, "SemiBold", 24, CZERWONY, y=286 if fm.cel != GOSC else 356)
        self.klawiatura(fm, 386 if fm.cel == GOSC else 330)

    def pole(self, rect, etykieta, nazwa, fm, rozmiar=28):
        r = pygame.Rect(rect)
        if etykieta:
            self.tekst(etykieta, "Medium", 20, MUT, x=r.x, y=r.y - 26, srodek=False)
        akt = fm.aktywne == nazwa
        pygame.draw.rect(self.ekr, POLE, r, border_radius=8)
        pygame.draw.rect(self.ekr, AKTYWNA if akt else RAMKA, r, width=3, border_radius=8)
        t = fm.pola[nazwa] + ("|" if akt and int(time.monotonic() * 2) % 2 else "")
        f = self.f("SemiBold", rozmiar)
        while f.size(t)[0] > r.w - 24 and len(t) > 1:
            t = t[1:]
        self.ekr.blit(f.render(t, True, TXT), (r.x + 12, r.centery - f.get_height() // 2))
        self.przyciski.append((r, lambda: setattr(fm, "aktywne", nazwa)))

    def klawiatura(self, fm, y0):
        kw, kh, g = 100, 36, 5
        for r, wiersz in enumerate(KLAWIATURA):
            x = (W - (10 * (kw + g) - g)) // 2
            for z in wiersz:
                self.przycisk((x, y0 + r * (kh + g), kw, kh), z, KLAWISZ, lambda z=z: fm.znak(z), "SemiBold", 22)
                x += kw + g
        y = y0 + len(KLAWIATURA) * (kh + g)
        x0 = (W - (10 * (kw + g) - g)) // 2
        self.przycisk((x0, y, 2 * kw + g, kh), "Usuń", SZARY, fm.usun, "SemiBold", 22)
        self.przycisk((x0 + 2 * (kw + g), y, 5 * kw + 4 * g, kh), "Spacja", KLAWISZ, lambda: fm.znak(" "), "SemiBold", 22)
        self.przycisk((x0 + 7 * (kw + g), y, 3 * kw + 2 * g, kh), "Dalej", NIEBIESKI, fm.dalej, "SemiBold", 22)

    def _wybierz_cel(self, c):
        self.formularz.cel = c
        if self.formularz.aktywne not in self.formularz.kolejnosc():
            self.formularz.aktywne = "imie"

    def _wybierz_powod(self, p):
        self.formularz.pola["powod"] = p

    def _anuluj(self):
        self.formularz = None

    def _zapisz(self):
        fm = self.formularz
        try:
            k = self.s.wejscie_goscia(fm.cel, fm.pola["imie"], fm.pola["dokument"], fm.pola["powod"])
        except ValueError as e:
            fm.blad = str(e)
            return
        self.formularz = None
        self._pokaz(k)

    # ---------------------------------------------------------------- obrót i dotyk
    def _uklad(self, disp_size):
        obr = self.cfg.obrot
        # Pulpit Raspberry Pi OS może już obracać ekran: jeśli okno jest poziome,
        # obrót o 90/270 dałby obraz bokiem, więc go pomijamy.
        if obr in (90, 270) and disp_size[0] >= disp_size[1]:
            obr = 0
        elif obr == 0 and disp_size[0] < disp_size[1]:
            obr = 90
        rw, rh = (H, W) if obr in (90, 270) else (W, H)
        skala = min(disp_size[0] / rw, disp_size[1] / rh)
        ox, oy = (disp_size[0] - rw * skala) / 2, (disp_size[1] - rh * skala) / 2
        return obr, rw, rh, skala, ox, oy

    def na_logiczne(self, pos, disp_size):
        obr, rw, rh, skala, ox, oy = self._uklad(disp_size)
        u, v = (pos[0] - ox) / skala, (pos[1] - oy) / skala
        if obr == 90:
            return v, H - 1 - u
        if obr == 270:
            return W - 1 - v, u
        if obr == 180:
            return W - 1 - u, H - 1 - v
        return u, v

    def pokaz_na_ekranie(self, okno) -> None:
        obr, rw, rh, skala, ox, oy = self._uklad(okno.get_size())
        surf = {90: lambda s: pygame.transform.rotate(s, -90), 270: lambda s: pygame.transform.rotate(s, 90),
                180: lambda s: pygame.transform.rotate(s, 180)}.get(obr, lambda s: s)(self.ekr)
        if skala != 1:
            surf = pygame.transform.smoothscale(surf, (int(rw * skala), int(rh * skala)))
        okno.fill((0, 0, 0))
        okno.blit(surf, (ox, oy))
        pygame.display.flip()

    # ---------------------------------------------------------------- jedna klatka (bez okna, do testów)
    def rysuj(self) -> None:
        self.przyciski = []
        teraz = time.monotonic()
        while not self.zdarzenia.empty():
            self.komunikat = self.zdarzenia.get()
            self.komunikat_do = teraz + self.cfg.pokaz_s
        if self.komunikat and teraz > self.komunikat_do:
            self.komunikat = None
        if self.formularz and teraz - self.formularz.dotkniety > LIMIT_FORMULARZA_S:
            self.formularz = None

        if self.komunikat:
            self.ekran_komunikatu(self.komunikat)
            self.przyciski = []   # w czasie komunikatu dotyk nic nie robi
            return
        if self.formularz:
            self.ekran_formularza(self.formularz)
            return
        if self.zamykanie_od is not None and teraz - self.zamykanie_od >= ZAMKNIJ_PRZYTRZYMAJ_S:
            self.zamykanie_od = None
            self.potwierdzenie_od = teraz
        if self.potwierdzenie_od is not None:
            if teraz - self.potwierdzenie_od < ZAMKNIJ_POTWIERDZ_S:
                self.ekran_zamkniecia()
                return
            self.potwierdzenie_od = None
        if self.pytanie is None:
            p = self.s.pytanie_do_zadania()
            if p:
                p.pokazane_od = teraz
                self.pytanie = p
        if self.pytanie:
            if self.s.baza.osoba(self.pytanie.klucz) is None:
                self.pytanie = None
            elif teraz - self.pytanie.pokazane_od > self.cfg.czas_na_reakcje_s:
                self._pokaz(self.s.wyjscie_osoby(self.pytanie.klucz, automatyczne=True))
                self.pytanie = None
            else:
                self.ekran_pytania(self.pytanie)
                return
        self.ekran_spoczynku()

    def dotknij(self, x, y) -> None:
        if (not self.formularz and self.komunikat is None and self.pytanie is None
                and self.potwierdzenie_od is None and self.rect_zamknij.collidepoint(x, y)):
            self.zamykanie_od = time.monotonic()
            return
        if self.formularz:
            self.formularz.dotkniety = time.monotonic()
        for r, akcja in reversed(self.przyciski):
            if r.collidepoint(x, y):
                akcja()
                return

    def puszczenie(self) -> None:
        self.zamykanie_od = None

    def start_pygame(self) -> None:
        # Bez dźwięku: Raspberry nie ma karty dźwiękowej, a pygame.init() budzi ALSA/Pulse.
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.display.init()
        pygame.font.init()
        self.f = Czcionki()
        self.ekr = pygame.Surface((W, H))

    @staticmethod
    def sterowniki_obrazu() -> list:
        """Kolejność prób: pulpit Wayland, pulpit X11, sam ekran bez pulpitu (kmsdrm)."""
        wymuszony = os.environ.get("SDL_VIDEODRIVER")
        if wymuszony and not (os.environ.get("REJESTRACJA_PULPIT") and wymuszony == "kmsdrm"):
            return [wymuszony]
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if runtime and not os.environ.get("WAYLAND_DISPLAY"):
            gniazda = sorted(p.name for p in Path(runtime).glob("wayland-[0-9]*") if not p.name.endswith(".lock"))
            if gniazda:
                os.environ["WAYLAND_DISPLAY"] = gniazda[0]
        kolejnosc = []
        if os.environ.get("WAYLAND_DISPLAY"):
            kolejnosc.append("wayland")
        if os.environ.get("DISPLAY"):
            kolejnosc.append("x11")
        if not os.environ.get("REJESTRACJA_PULPIT"):
            # Na Pi z pulpitem kmsdrm nie zadziała (ekran należy do pulpitu), a przy starcie
            # mógłby zająć ekran przed pulpitem. Wtedy czekamy na pulpit (restart usługi).
            kolejnosc.append("kmsdrm")
        return kolejnosc

    def otworz_okno(self):
        bledy = []
        for drv in self.sterowniki_obrazu():
            os.environ["SDL_VIDEODRIVER"] = drv
            try:
                self.start_pygame()
                okno = pygame.display.set_mode((0, 0), pygame.FULLSCREEN if self.cfg.pelny_ekran else 0)
                print(f"Ekran: {drv} {okno.get_size()}", flush=True)
                return okno
            except pygame.error as e:
                bledy.append(f"{drv}: {e}")
                pygame.display.quit()
        raise RuntimeError("Nie da się otworzyć ekranu (" + "; ".join(bledy) + "). "
                           "Jeśli Raspberry ma pulpit, sprawdź czy jest zalogowany (autologowanie).")

    def run(self) -> None:
        if self.demo:
            self.start_pygame()
            okno = pygame.display.set_mode((W, H))
        else:
            okno = self.otworz_okno()
            pygame.mouse.set_visible(False)
        pygame.display.set_caption(f"Rejestracja: {self.cfg.magazyn}")
        ostatni_watchdog = 0.0
        zegar = pygame.time.Clock()
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    self.dotknij(*self.na_logiczne(ev.pos, okno.get_size()))
                if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                    self.puszczenie()
                if ev.type == pygame.KEYDOWN and self.demo:
                    self._klawisz_demo(ev.key)
            self.rysuj()
            if time.monotonic() - ostatni_watchdog > 5:
                ostatni_watchdog = time.monotonic()
                powiadom_systemd("WATCHDOG=1")   # zawieszony program systemd sam uruchomi od nowa
            if self.koniec:
                print("Program zamknięty z ekranu", flush=True)
                pygame.quit()
                return
            okno = pygame.display.get_surface() or okno
            self.pokaz_na_ekranie(okno)
            zegar.tick(15)

    def _klawisz_demo(self, key) -> None:
        """Tryb pokazowy na komputerze: F1 wejście, F2 wyjście, F3 obcy brelok."""
        breloki = list(self.s.pracownicy)
        if key == pygame.K_F1 and breloki:
            self.odbicie("WEJŚCIE", breloki[0].zfill(10))
        elif key == pygame.K_F2 and breloki:
            self.odbicie("WYJŚCIE", breloki[0].zfill(10))
        elif key == pygame.K_F3:
            self.odbicie("WEJŚCIE", "0009998887")
