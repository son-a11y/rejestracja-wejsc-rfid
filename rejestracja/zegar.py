"""Czas z internetu i poprawianie godzin odbić sprzed synchronizacji.

Raspberry Pi 4 nie ma zegara z baterią. Po starcie bez internetu godzina jest
błędna, dopóki system nie pobierze czasu z sieci (NTP). Każde zdarzenie zapisuje
więc też licznik sekund od startu (CLOCK_BOOTTIME) i identyfikator rozruchu.
Gdy czas się zsynchronizuje, prawdziwa godzina zdarzenia to:
    czas_teraz - (licznik_teraz - licznik_zdarzenia)
"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path


def licznik() -> float:
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return "brak"


class Zegar:
    def __init__(self):
        self.boot = boot_id()
        self._zsynchronizowany = False

    def zsynchronizowany(self) -> bool:
        if self._zsynchronizowany:
            return True
        try:
            out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                                 capture_output=True, text=True, timeout=3).stdout.strip()
            self._zsynchronizowany = out == "yes"
        except Exception:
            self._zsynchronizowany = False
        return self._zsynchronizowany

    def teraz(self) -> float:
        return time.time()

    def licznik(self) -> float:
        return licznik()

    @staticmethod
    def data_godzina(epoch: float) -> tuple[str, str]:
        dt = datetime.fromtimestamp(epoch)  # strefa czasowa systemu (Europe/Warsaw)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")
