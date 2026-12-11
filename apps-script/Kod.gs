/**
 * Skrypt arkusza "Rejestracja wejść i wyjść".
 * Odbiera wpisy z trzech Raspberry Pi i oddaje im listę pracowników.
 *
 * Instalacja (raz): w arkuszu Rozszerzenia -> Apps Script, wklej ten plik,
 * w Ustawieniach projektu -> Właściwości skryptu dodaj TOKEN = długi losowy ciąg
 * (ten sam co "token" w config.toml na każdym Pi). Potem Wdróż -> Nowe wdrożenie ->
 * Aplikacja internetowa, Wykonaj jako: Ja, Kto ma dostęp: Każdy. Adres /exec wpisz w config.toml.
 * Hasło nie jest zapisane w kodzie, więc ten plik może leżeć w publicznym repozytorium.
 */

const KOLUMNY = ['Lp.', 'Data', 'Godzina', 'Imię i nazwisko', 'Wejście/Wyjście', 'Cel wejścia',
                 'Powód wejścia', 'Nr dokumentu', 'Numer breloka'];
const ZAKLADKA_PRACOWNICY = 'Pracownicy';
const MAGAZYNY = ['Suchy Las 1', 'Suchy Las 2', 'Warszawa'];
const PAMIEC_ID_S = 21600;   // 6 godzin pamiętamy id wpisów, żeby ponowna wysyłka nie dublowała

function doPost(e) {
  let dane;
  try {
    dane = JSON.parse(e.postData.contents);
  } catch (err) {
    return odpowiedz({ ok: false, blad: 'niepoprawne dane' });
  }
  const token = PropertiesService.getScriptProperties().getProperty('TOKEN');
  if (!token || dane.token !== token) {
    return odpowiedz({ ok: false, blad: 'zły token' });
  }
  if (dane.akcja === 'pracownicy') return odpowiedz({ ok: true, pracownicy: pracownicy() });
  if (dane.akcja === 'zapisz') return odpowiedz(zapisz(dane.magazyn, dane.wiersze || []));
  return odpowiedz({ ok: false, blad: 'nieznana akcja' });
}

/** Otwarcie adresu /exec w przeglądarce pokazuje, że skrypt działa (bez danych). */
function doGet() {
  return odpowiedz({ ok: true, info: 'Rejestracja wejść: skrypt działa' });
}

function pracownicy() {
  const ark = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(ZAKLADKA_PRACOWNICY);
  if (!ark || ark.getLastRow() < 2) return [];
  return ark.getRange(2, 1, ark.getLastRow() - 1, 4).getDisplayValues()
    .filter(r => r[0] && (r[1] || r[2]));
}

function zapisz(magazyn, wiersze) {
  const ark = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(magazyn);
  if (!ark) return { ok: false, blad: 'brak zakładki "' + magazyn + '"' };

  const lock = LockService.getScriptLock();
  lock.waitLock(30000);   // trzy Raspberry mogą wysyłać jednocześnie
  try {
    const cache = CacheService.getScriptCache();
    const ids = wiersze.map(w => String(w.id));
    const znane = ids.length ? cache.getAll(ids) : {};
    const nowe = wiersze.filter(w => w.id && !znane[String(w.id)]);
    if (nowe.length) {
      const start = ark.getLastRow() + 1;
      // Lp. liczone od 01 w każdym miesiącu: patrzymy na ostatni wiersz (Lp. i miesiąc z Daty)
      let lp = 0, miesiac = '';
      if (start > 2) {
        const ost = ark.getRange(start - 1, 1, 1, 2).getDisplayValues()[0];
        lp = parseInt(ost[0], 10) || 0;
        miesiac = miesiacZDaty(ost[1]);
      }
      const wartosci = nowe.map(w => {
        const m = miesiacZDaty(w.data);
        lp = (m === miesiac) ? lp + 1 : 1;
        miesiac = m;
        return [lp, w.data, w.godzina, w.imie, w.kierunek, w.cel, w.powod || '', w.dokument || '', w.brelok || ''];
      });
      ark.getRange(start, 1, wartosci.length, 1).setNumberFormat('00');   // 01, 02, ...
      // tekst: zera na początku numerów breloków zostają
      ark.getRange(start, 2, wartosci.length, KOLUMNY.length - 1).setNumberFormat('@');
      ark.getRange(start, 1, wartosci.length, KOLUMNY.length).setValues(wartosci);
      const doCache = {};
      nowe.forEach(w => doCache[String(w.id)] = '1');
      cache.putAll(doCache, PAMIEC_ID_S);
    }
    return { ok: true, dodano: nowe.length, pominieto: wiersze.length - nowe.length };
  } finally {
    lock.releaseLock();
  }
}

/** '2026-12-10' albo '10.12.2026' -> '2026-12' */
function miesiacZDaty(d) {
  d = String(d || '');
  let m = d.match(/^(\d{4})-(\d{2})/);
  if (m) return m[1] + '-' + m[2];
  m = d.match(/^\d{1,2}[.\/](\d{1,2})[.\/](\d{4})/);
  return m ? m[2] + '-' + ('0' + m[1]).slice(-2) : d;
}

/**
 * Jednorazowo: dodaje kolumnę „Lp.” jako A w zakładkach magazynów i numeruje istniejące wpisy (od 01 co miesiąc).
 * Uruchom ręcznie w edytorze (wybierz dodajLp i Uruchom). Drugie uruchomienie nic nie zmienia.
 */
function dodajLp() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  MAGAZYNY.forEach(nazwa => {
    const ark = ss.getSheetByName(nazwa);
    if (!ark || ark.getRange(1, 1).getDisplayValue() === 'Lp.') return;
    ark.insertColumnBefore(1);
    ark.getRange(1, 2).copyTo(ark.getRange(1, 1), SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
    ark.getRange(1, 1).setValue('Lp.');
    ark.setColumnWidth(1, 50);
    const n = ark.getLastRow() - 1;
    if (n > 0) {
      const daty = ark.getRange(2, 2, n, 1).getDisplayValues();
      let lp = 0, miesiac = '';
      const numery = daty.map(r => {
        const m = miesiacZDaty(r[0]);
        lp = (m === miesiac) ? lp + 1 : 1;
        miesiac = m;
        return [lp];
      });
      ark.getRange(2, 1, n, 1).setNumberFormat('00').setValues(numery);
    }
  });
}

function odpowiedz(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
