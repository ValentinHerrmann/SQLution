// ---------------------------------------------------------------------------
// app.js – hier steht, was auf deiner Seite passiert.
//
// So arbeiten die Dateien zusammen:
//   index.html  hat den Knopf und die leere Tabelle (jeweils mit einer id).
//   app.js      (diese Datei) sucht sie über die id, wartet auf einen Klick und
//               füllt dann die Tabelle mit Daten aus deiner Datenbank.
//   /website/~sqlution.js  wird in index.html VOR dieser Datei geladen. Es stellt
//               das Objekt `SQLution` bereit und kümmert sich um Anmeldung und
//               Sicherheit. Du brauchst nur diese Funktion:
//
//                 SQLution.runQuery(name, werte)  →  { columns, rows }
//
//               `name` ist der Name einer gespeicherten Abfrage, `werte` sind
//               optionale Eingaben für Platzhalter wie {stadt} (siehe unten).
// ---------------------------------------------------------------------------

// Name deiner gespeicherten Abfrage. Sie muss unter „Nutzer & Freigaben“ freigegeben sein.
// `const` bedeutet: Der Wert wird später nicht mehr geändert.
const ABFRAGE = 'Abfrage';

// Elemente der Seite suchen. Der Text in den Klammern ist die id aus index.html.
// Schreibst du sie anders (z. B. „Laden“ statt „laden“), findet JavaScript nichts
// und du bekommst einen Fehler in der Konsole (F12).
const knopf = document.getElementById('laden');
const hinweis = document.getElementById('hinweis');
const tabelle = document.getElementById('tabelle');

// Erstellt eine Zeile; textContent statt innerHTML schützt vor eingeschleustem Code (XSS).
// werte:     Liste von Texten für die Zellen, z. B. ['Anna', 'Berlin']
// zellenTyp: 'th' für die Kopfzeile, 'td' für normale Zeilen
function zeileErstellen(werte, zellenTyp) {
  const zeile = document.createElement('tr');          // neues <tr> – noch nicht auf der Seite
  for (const wert of werte) {                          // für jeden Wert der Liste einmal
    const zelle = document.createElement(zellenTyp);   // neues <th> oder <td>
    zelle.textContent = wert;                          // Text einsetzen (sicher!)
    zeile.appendChild(zelle);                          // Zelle in die Zeile hängen
  }
  return zeile;                                        // fertige Zeile zurückgeben
}

// Baut aus den Spaltennamen und den Datenzeilen die ganze Tabelle.
function tabelleZeigen(spalten, zeilen) {
  tabelle.replaceChildren();                           // alten Inhalt der Tabelle entfernen
  const kopf = document.createElement('thead');
  kopf.appendChild(zeileErstellen(spalten, 'th'));     // Kopfzeile mit den Spaltennamen
  const koerper = document.createElement('tbody');
  for (const zeile of zeilen) {
    koerper.appendChild(zeileErstellen(zeile, 'td'));  // pro Datenzeile eine Tabellenzeile
  }
  tabelle.append(kopf, koerper);                       // erst jetzt wird alles sichtbar
}

// Wenn jemand auf den Knopf klickt, läuft diese Funktion.
// `async` erlaubt uns, unten mit `await` auf die Antwort des Servers zu warten.
knopf.addEventListener('click', async () => {
  hinweis.textContent = 'Lade …';
  tabelle.replaceChildren();
  // try/catch: Wenn im try-Teil etwas schiefgeht (z. B. die Abfrage gibt es nicht),
  // springt das Programm in den catch-Teil, statt einfach stehen zu bleiben.
  try {
    // Die Abfrage läuft auf dem Server. `await` wartet, bis die Antwort da ist.
    // So sieht das Ergebnis aus:
    // { columns: ['name', 'stadt'], rows: [['Anna', 'Berlin'], ['Ben', 'Passau']] }
    // columns = Spaltennamen, rows = Liste der Zeilen (jede Zeile ist eine Liste).
    const ergebnis = await SQLution.runQuery(ABFRAGE);
    if (ergebnis.rows.length === 0) {
      hinweis.textContent = 'Keine Einträge gefunden.';
      return;                                          // hier aufhören, nichts anzeigen
    }
    hinweis.textContent = '';
    tabelleZeigen(ergebnis.columns, ergebnis.rows);
  } catch (error) {
    // Template-String: Zwischen Backticks (`) wird ${...} durch den Wert ersetzt.
    hinweis.textContent =
      `Die Abfrage „${ABFRAGE}“ konnte nicht ausgeführt werden (${error.message}). ` +
      `Lege im SQL-Editor eine Abfrage „${ABFRAGE}“ an und gib sie frei ` +
      '– oder ändere ABFRAGE in js/app.js.';
  }
});

// ---------------------------------------------------------------------------
// Ideen zum Weitermachen
//
// 1. Eingabefeld: Füge in index.html <input id="eingabe"> ein, hole es mit
//    document.getElementById('eingabe') und gib den Wert an die Abfrage weiter:
//      const ergebnis = await SQLution.runQuery(ABFRAGE, { stadt: eingabe.value });
//    In deiner gespeicherten Abfrage steht dafür ein Platzhalter:
//      SELECT * FROM kunden WHERE stadt = '{stadt}'
//
// 2. Mehrere Knöpfe oder Abfragen: Lege weitere Knöpfe mit eigener id an und
//    rufe pro Knopf eine andere Abfrage auf (z. B. const ABFRAGE_2 = '...').
//
// 3. Zweite Seite: Erstelle z. B. kunden.html (mit „+“ im Editor), verlinke sie in
//    index.html mit <a href="kunden.html">Kunden</a> und binde dort wieder
//    ~sqlution.js und ein eigenes Skript ein.
//
// 4. Alle erlaubten Abfragen auflisten:
//      const abfragen = await SQLution.listQueries();
//    Das ergibt eine Liste wie [{ name: 'Kunden', category: '', label: 'Kunden' }].
// ---------------------------------------------------------------------------
