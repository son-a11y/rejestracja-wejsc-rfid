// Uruchamia Kod.gs z udawanym Google Sheets
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const sheets = {};
function Sheet(name, rows) { this.name = name; this.rows = rows; }
Sheet.prototype.getLastRow = function () { return this.rows.length; };
Sheet.prototype.getRange = function (r, c, nr, nc) {
  const sh = this;
  return {
    setNumberFormat() { return this; },
    setValues(v) { v.forEach((row, i) => { sh.rows[r - 1 + i] = row.slice(); }); return this; },
    getDisplayValues() { return sh.rows.slice(r - 1, r - 1 + nr).map(x => x.slice(c - 1, c - 1 + nc).map(String)); },
  };
};
const cache = {};
global.SpreadsheetApp = { getActiveSpreadsheet: () => ({ getSheetByName: n => sheets[n] || null }) };
global.CacheService = { getScriptCache: () => ({
  getAll: ks => Object.fromEntries(ks.filter(k => k in cache).map(k => [k, cache[k]])),
  putAll: o => Object.assign(cache, o) }) };
global.LockService = { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) };
global.PropertiesService = { getScriptProperties: () => ({ getProperty: k => k === 'TOKEN' ? 'sekret' : null }) };
global.ContentService = { MimeType: { JSON: 'json' },
  createTextOutput: t => ({ t, setMimeType() { return JSON.parse(t); } }) };
eval(src);
const H = ['Lp.', 'Data','Godzina','Imię i nazwisko','Wejście/Wyjście','Cel wejścia','Powód wejścia','Nr dokumentu','Numer breloka'];
sheets['Suchy Las 1'] = new Sheet('Suchy Las 1', [H]);
sheets['Pracownicy'] = new Sheet('Pracownicy', [['Imię i nazwisko','Numer breloka 1','Numer breloka 2','Status'],
  ['Jan Kowalski','0001234567','0001234568','Aktywny'], ['','','',''], ['Anna Nowak','0007654321','','Nieaktywny']]);
const post = d => doPost({ postData: { contents: JSON.stringify(d) } });
const assert = require('assert');
assert.deepStrictEqual(post({ token: 'zly', akcja: 'pracownicy' }), { ok: false, blad: 'zły token' });
const p = post({ token: 'sekret', akcja: 'pracownicy' });
assert.strictEqual(p.pracownicy.length, 2);
const w = [{ id: 'a', data: '2026-12-10', godzina: '07:58:12', imie: 'Jan Kowalski', kierunek: 'WEJŚCIE', cel: 'Pracownik upoważniony', powod: '', dokument: '', brelok: '0001234567' },
           { id: 'b', data: '2026-12-10', godzina: '09:12:05', imie: 'Piotr Zieliński', kierunek: 'WEJŚCIE', cel: 'Gość', powod: 'Serwis alarmu', dokument: 'ABC123456', brelok: '' }];
assert.deepStrictEqual(post({ token: 'sekret', akcja: 'zapisz', magazyn: 'Suchy Las 1', wiersze: w }), { ok: true, dodano: 2, pominieto: 0 });
assert.deepStrictEqual(post({ token: 'sekret', akcja: 'zapisz', magazyn: 'Suchy Las 1', wiersze: w }), { ok: true, dodano: 0, pominieto: 2 });
assert.strictEqual(post({ token: 'sekret', akcja: 'zapisz', magazyn: 'Brak', wiersze: w }).ok, false);
assert.deepStrictEqual(sheets['Suchy Las 1'].rows[2], ['02.12.26', '2026-12-10','09:12:05','Piotr Zieliński','WEJŚCIE','Gość','Serwis alarmu','ABC123456','']);
assert.strictEqual(sheets['Suchy Las 1'].rows[1][0], '01.12.26');
// nowy miesiąc: Lp. od 1
const st = { id: 'c', data: '2027-01-02', godzina: '07:00:00', imie: 'Jan Kowalski', kierunek: 'WEJŚCIE', cel: 'Pracownik upoważniony', brelok: '0001234567' };
post({ token: 'sekret', akcja: 'zapisz', magazyn: 'Suchy Las 1', wiersze: [st, { ...st, id: 'd' }] });
assert.deepStrictEqual(sheets['Suchy Las 1'].rows.slice(3).map(r => r[0]), ['01.01.27', '02.01.27']);
assert.strictEqual(sheets['Suchy Las 1'].rows.length, 5);
console.log('Apps Script: OK');
