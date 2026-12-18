// Name deiner gespeicherten Abfrage. Sie muss unter „Nutzer & Freigaben“ für die Nutzer freigegeben sein.
const ABFRAGE = 'Abfrage';

const knopf = document.getElementById('laden');
const hinweis = document.getElementById('hinweis');
const tabelle = document.getElementById('tabelle');

// Erstellt eine Zeile; textContent statt innerHTML schützt vor eingeschleustem Code (XSS).
function zeileErstellen(werte, zellenTyp) {
  const zeile = document.createElement('tr');
  for (const wert of werte) {
    const zelle = document.createElement(zellenTyp);
    zelle.textContent = wert;
    zeile.appendChild(zelle);
  }
  return zeile;
}

function tabelleZeigen(spalten, zeilen) {
  tabelle.replaceChildren();
  const kopf = document.createElement('thead');
  kopf.appendChild(zeileErstellen(spalten, 'th'));
  const koerper = document.createElement('tbody');
  for (const zeile of zeilen) {
    koerper.appendChild(zeileErstellen(zeile, 'td'));
  }
  tabelle.append(kopf, koerper);
}

knopf.addEventListener('click', async () => {
  hinweis.textContent = 'Lade …';
  tabelle.replaceChildren();
  try {
    const ergebnis = await SQLution.runQuery(ABFRAGE);
    if (ergebnis.rows.length === 0) {
      hinweis.textContent = 'Keine Einträge gefunden.';
      return;
    }
    hinweis.textContent = '';
    tabelleZeigen(ergebnis.columns, ergebnis.rows);
  } catch (error) {
    hinweis.textContent = `Die Abfrage „${ABFRAGE}“ konnte nicht ausgeführt werden (${error.message}). ` +
      `Lege im SQL-Editor eine Abfrage „${ABFRAGE}“ an und gib sie frei – oder ändere ABFRAGE in js/app.js.`;
  }
});
