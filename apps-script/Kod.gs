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

const KOLUMNY = ['Data', 'Godzina', 'Imię i nazwisko', 'Wejście/Wyjście', 'Cel wejścia',
                 'Powód wejścia', 'Nr dokumentu', 'Numer breloka'];
const ZAKLADKA_PRACOWNICY = 'Pracownicy';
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
      const wartosci = nowe.map(w => [w.data, w.godzina, w.imie, w.kierunek, w.cel,
                                      w.powod || '', w.dokument || '', w.brelok || '']);
      const start = ark.getLastRow() + 1;
      const zakres = ark.getRange(start, 1, wartosci.length, KOLUMNY.length);
      zakres.setNumberFormat('@');   // tekst: zera na początku numerów zostają
      zakres.setValues(wartosci);
      const doCache = {};
      nowe.forEach(w => doCache[String(w.id)] = '1');
      cache.putAll(doCache, PAMIEC_ID_S);
    }
    return { ok: true, dodano: nowe.length, pominieto: wiersze.length - nowe.length };
  } finally {
    lock.releaseLock();
  }
}

function odpowiedz(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
