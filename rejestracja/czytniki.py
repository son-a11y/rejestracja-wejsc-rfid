"""Czytniki USB RFID 125 kHz działają jak klawiatura: wysyłają 10 cyfr i Enter.
Program przejmuje je na wyłączność (grab), więc cyfry nie trafiają nigdzie indziej.
Czytnik rozpoznajemy po gnieździe USB (/dev/input/by-path/...)."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("rejestracja")

_KLAWISZE = {2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
             79: "1", 80: "2", 81: "3", 75: "4", 76: "5", 77: "6", 71: "7", 72: "8", 73: "9", 82: "0"}
_ENTER = {28, 96}


class Dekoder:
    """Składa naciśnięcia klawiszy w numer breloka."""

    def __init__(self, min_cyfr: int = 8, max_przerwa_s: float = 0.5):
        self.bufor: list[str] = []
        self.min_cyfr = min_cyfr
        self.max_przerwa_s = max_przerwa_s
        self._ostatni = 0.0

    def klawisz(self, kod: int, teraz: float | None = None) -> str | None:
        teraz = time.monotonic() if teraz is None else teraz
        if self.bufor and teraz - self._ostatni > self.max_przerwa_s:
            self.bufor.clear()   # resztki po zakłóceniu
        self._ostatni = teraz
        if kod in _ENTER:
            numer = "".join(self.bufor)
            self.bufor.clear()
            return numer if len(numer) >= self.min_cyfr else None
        if kod in _KLAWISZE and len(self.bufor) < 20:
            self.bufor.append(_KLAWISZE[kod])
        return None


class Czytnik(threading.Thread):
    def __init__(self, kierunek: str, sciezka: str, odbicie: Callable[[str, str], None]):
        super().__init__(daemon=True, name=f"czytnik-{kierunek}")
        self.kierunek, self.sciezka, self.odbicie = kierunek, sciezka, odbicie
        self.podlaczony = False

    def run(self) -> None:
        import evdev  # apt install python3-evdev
        from evdev import ecodes
        while True:
            try:
                dev = evdev.InputDevice(self.sciezka)
                dev.grab()
            except OSError:
                self.podlaczony = False
                log.error("Czytnik %s niepodłączony (%s), sprawdzam co 5 s", self.kierunek, self.sciezka)
                time.sleep(5)
                continue
            self.podlaczony = True
            log.info("Czytnik %s: %s", self.kierunek, dev.name)
            dek = Dekoder()
            try:
                for ev in dev.read_loop():
                    if ev.type == ecodes.EV_KEY and ev.value == 1:
                        numer = dek.klawisz(ev.code)
                        if numer:
                            self.odbicie(self.kierunek, numer)
            except OSError:
                log.error("Czytnik %s odłączony", self.kierunek)
            finally:
                self.podlaczony = False
                try:
                    dev.close()
                except Exception:
                    pass
            time.sleep(2)


def wykryj() -> None:
    """sudo python3 -m rejestracja --wykryj : pokazuje, który czytnik jest w którym gnieździe."""
    import select

    import evdev
    from evdev import ecodes
    sciezki = sorted(str(p) for p in Path("/dev/input/by-path").glob("*-event-kbd"))
    if not sciezki:
        print("Brak czytników w /dev/input/by-path. Czy są podłączone?")
        return
    urz = {}
    for s in sciezki:
        try:
            urz[s] = evdev.InputDevice(s)
            print(f"  {s}  ->  {urz[s].name}")
        except OSError:
            pass
    print("\nOdbij brelok na czytniku WEJŚCIA, potem WYJŚCIA. Ctrl+C kończy.\n")
    dek = {s: Dekoder(min_cyfr=1) for s in urz}
    fd = {d.fd: s for s, d in urz.items()}
    while True:
        r, _, _ = select.select(list(fd), [], [])
        for f in r:
            s = fd[f]
            for ev in urz[s].read():
                if ev.type == ecodes.EV_KEY and ev.value == 1:
                    n = dek[s].klawisz(ev.code)
                    if n:
                        print(f"Brelok {n} odczytany przez:\n  {s}\n")


def ustal_czytniki(limit_s: float = 300) -> tuple[str, str] | None:
    """Dla instalatora: brelok na czytniku wejścia, potem na drugim czytniku (wyjścia).
    Zwraca ścieżki (wejście, wyjście) albo None po upływie czasu."""
    import select
    import sys

    import evdev
    from evdev import ecodes
    urz = {}
    for s in sorted(str(p) for p in Path("/dev/input/by-path").glob("*-event-kbd")):
        try:
            urz[s] = evdev.InputDevice(s)
        except OSError:
            pass
    if len(urz) < 2:
        print(f"Widzę {len(urz)} czytnik(i), potrzebne są 2. Podłącz oba i spróbuj ponownie.", file=sys.stderr)
        return None
    dek = {s: Dekoder() for s in urz}
    fd = {d.fd: s for s, d in urz.items()}
    wynik: list[str] = []
    print("\n>>> Przyłóż brelok do czytnika WEJŚCIA", file=sys.stderr, flush=True)
    koniec = time.monotonic() + limit_s
    while len(wynik) < 2 and time.monotonic() < koniec:
        r, _, _ = select.select(list(fd), [], [], 1)
        for f in r:
            s = fd[f]
            try:
                zdarzenia = list(urz[s].read())
            except OSError:
                continue
            for ev in zdarzenia:
                if ev.type == ecodes.EV_KEY and ev.value == 1 and dek[s].klawisz(ev.code):
                    if not wynik:
                        wynik.append(s)
                        print(f"    OK, wejście: {s}", file=sys.stderr)
                        print(">>> Teraz przyłóż brelok do czytnika WYJŚCIA", file=sys.stderr, flush=True)
                    elif s != wynik[0]:
                        wynik.append(s)
                        print(f"    OK, wyjście: {s}", file=sys.stderr)
                    else:
                        print("    To ten sam czytnik co wejście - użyj drugiego.", file=sys.stderr, flush=True)
    return (wynik[0], wynik[1]) if len(wynik) == 2 else None
