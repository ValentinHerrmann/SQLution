# Eigene Website mit SQLution bauen (Frontend)

Mit SQLution kannst du nicht nur Datenbanken modellieren und abfragen, sondern auch eine **eigene kleine Website** bauen, die deine Datenbank benutzt. Du schreibst HTML, CSS und JavaScript, SQLution liefert die Daten.

## 1. Wer darf was?

- Die Website baut der **Projekt-Admin-Account** (`<projekt>_admin`).
- Öffnen können sie nur Accounts **desselben Projekts**: `<projekt>_admin` und die Datenbank-Nutzer `<projekt>_<name>`.
- Lehrkräfte bzw. Gruppenadmins sehen die Website nicht direkt. Sie können aber die Projekt-ZIP herunterladen und die Website so ansehen.

## 2. Wo lege ich Dateien an?

Im SQL-Editor (SQL IDE) gibt es den Bereich **"Frontend (Website)"**. Dort legst du Dateien an:

- Erlaubt: `.html`, `.css`, `.js`, `.json`, `.txt`
- Unterordner sind möglich, z. B. `css/style.css` oder `js/app.js`.
- **Bilder** (`.svg .png .jpg .jpeg .gif .webp .ico`) kannst du nicht im Editor anlegen. Lade sie stattdessen über die Projekt-ZIP hoch: Lege sie im Ordner `frontend/` ab und importiere die ZIP.
- Die ganze Website gehört zum **ZIP-Export/-Import** deines Projekts (Ordner `frontend/`). So kannst du sie sichern oder weitergeben.

## 3. Wie rufe ich die Website auf?

- `https://sqlution.de/frontend/` zeigt deine `index.html`.
- Andere Dateien findest du unter `/frontend/<pfad>`, z. B. `/frontend/css/style.css`.
- Im SQL-Editor öffnet der Button mit der Weltkugel (🌐, "Website öffnen") deine Website in einem neuen Tab.
- Relative Links funktionieren: `<link rel="stylesheet" href="css/style.css">`.

## 4. Woher kommen die Daten?

Deine Website darf **kein freies SQL** ausführen. Sie darf nur **gespeicherte Abfragen** ausführen, die du in der SQL-IDE angelegt hast.

- Als Projekt-Admin darfst du alle Abfragen deines Projekts ausführen.
- **Datenbank-Nutzer** dürfen nur Abfragen ausführen, die der Projekt-Admin für sie **freigegeben** hat. Die Freigabe funktioniert wie bei den Nutzerfunktionen (Seite "Nutzer & Freigaben").
- Platzhalter in Abfragen werden über `values` befüllt:
  - `{eingabe}` ist ein Textfeld.
  - `{name}[SELECT ...]` ist ein Dropdown, dessen Optionen aus dem SQL kommen.
  - Der Wert wird genau so in das SQL eingesetzt. Bei Text musst du darum selbst Anführungszeichen setzen: `'{stadt}'`. Bei Zahlen nicht: `{id}`. Ein `'` im eingegebenen Text wird automatisch verdoppelt.
- Abfrage-Namen sind so geschrieben, wie sie im SQL-Editor heißen: `Liste`, oder in einem Ordner `Ordner/Name` (z. B. `Kunden/Liste`). Welche Namen es gibt, liefert `/api/query/list`.

Beispiel einer gespeicherten Abfrage mit Platzhalter (Name: `Kunden/Nach Stadt`):

```sql
SELECT id, name FROM kunde WHERE stadt = '{stadt}';
```

## 5. Die API

Alle Antworten sind JSON. Die Website läuft auf derselben Domain wie SQLution. Die Anmeldung ist die normale SQLution-Anmeldung, das Cookie wird automatisch mitgeschickt.

### `GET /api/query/list`

Liste aller Abfragen, die du ausführen darfst.

```json
{"queries": [{"name": "Kunden/Liste", "category": "Kunden", "label": "Liste"}]}
```

### `GET /api/query/info?name=<name>`

Infos zu einer Abfrage. Den Namen musst du **URL-encoden** (`encodeURIComponent`).

```json
{"inputs": ["stadt"], "dropdowns": [{"name": "kategorie", "options": [{"value": "1", "label": "1, Obst"}]}]}
```

`inputs` sind die Textfelder. `dropdowns` enthält pro Dropdown den `name` und die `options`, die das Dropdown-SQL liefert. Jede Option hat einen `value` (erste Spalte, wird eingesetzt) und ein `label` (alle Spalten, zum Anzeigen).

### `POST /api/query/run`

Führt die Abfrage aus. Body:

```json
{"name": "Kunden/Liste", "values": {"stadt": "Berlin"}}
```

Antwort:

```json
{"columns": ["id", "name"], "rows": [[1, "Anna"]], "error": ""}
```

### Statuscodes

| Code | Bedeutung |
|------|-----------|
| 200 | Alles ok |
| 400 | SQL-Fehler (`error` ist gefüllt) |
| 403 | Nicht freigegeben bzw. keine Berechtigung (als Datenbank-Nutzer auch, wenn es die Abfrage gar nicht gibt) |
| 404 | Die Abfrage gibt es nicht |

### CSRF-Schutz bei POST

`POST` braucht den CSRF-Schutz: Lies das Cookie `csrftoken` und sende es als Header `X-CSRFToken` mit.

```js
function getCookie(name) {
  const part = document.cookie
    .split('; ')
    .find((c) => c.startsWith(name + '='))
  return part ? decodeURIComponent(part.split('=')[1]) : ''
}
```

### Sitzung abgelaufen

Nach **30 Minuten ohne Aktivität** läuft die Sitzung ab. Dann leitet der Server auf die Login-Seite um. Prüfe im JS `response.redirected` und leite selbst um:

```js
if (response.redirected) {
  location.href = '/accounts/login/?next=/frontend/'
}
```

## 6. Vollständiges Minimalbeispiel

Drei Dateien: `index.html`, `js/app.js` und `css/style.css`. Die Seite listet deine Abfragen in einem Dropdown, zeigt die nötigen Eingabefelder, führt die Abfrage aus und zeigt das Ergebnis als Tabelle.

**Wichtig:** Daten schreiben wir mit `textContent`, nicht mit `innerHTML`. Sonst könnte jemand HTML oder Skripte in die Datenbank schreiben, die dann bei allen anderen ausgeführt werden (XSS).

### `index.html`

```html
<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="UTF-8">
  <title>Meine Datenbank-Website</title>
  <link rel="stylesheet" href="css/style.css">
</head>
<body>
  <h1>Abfragen</h1>

  <label for="query">Abfrage:</label>
  <select id="query"></select>

  <div id="inputs"></div>

  <button id="run">Ausführen</button>

  <p id="error" class="error"></p>
  <table id="result"></table>

  <script src="js/app.js"></script>
</body>
</html>
```

### `js/app.js`

```js
const querySelect = document.getElementById('query')
const inputsDiv = document.getElementById('inputs')
const runButton = document.getElementById('run')
const errorP = document.getElementById('error')
const resultTable = document.getElementById('result')

function getCookie(name) {
  const part = document.cookie
    .split('; ')
    .find((c) => c.startsWith(name + '='))
  return part ? decodeURIComponent(part.split('=')[1]) : ''
}

function redirectIfLoggedOut(response) {
  if (response.redirected) {
    location.href = '/accounts/login/?next=/frontend/'
    return true
  }
  return false
}

async function loadQueries() {
  const response = await fetch('/api/query/list')
  if (redirectIfLoggedOut(response)) return
  const data = await response.json()
  for (const q of data.queries) {
    const option = document.createElement('option')
    option.value = q.name
    option.textContent = q.name
    querySelect.appendChild(option)
  }
  await loadInfo()
}

async function loadInfo() {
  inputsDiv.textContent = ''
  const name = querySelect.value
  if (!name) return
  const response = await fetch('/api/query/info?name=' + encodeURIComponent(name))
  if (redirectIfLoggedOut(response)) return
  const info = await response.json()

  for (const input of info.inputs || []) {
    const label = document.createElement('label')
    label.textContent = input + ': '
    const field = document.createElement('input')
    field.dataset.name = input
    label.appendChild(field)
    inputsDiv.appendChild(label)
  }

  for (const dropdown of info.dropdowns || []) {
    const label = document.createElement('label')
    label.textContent = dropdown.name + ': '
    const select = document.createElement('select')
    select.dataset.name = dropdown.name
    for (const opt of dropdown.options) {
      const option = document.createElement('option')
      option.value = opt.value
      option.textContent = opt.label
      select.appendChild(option)
    }
    label.appendChild(select)
    inputsDiv.appendChild(label)
  }
}

function collectValues() {
  const values = {}
  for (const field of inputsDiv.querySelectorAll('[data-name]')) {
    values[field.dataset.name] = field.value
  }
  return values
}

function renderTable(columns, rows) {
  resultTable.textContent = ''
  const head = resultTable.insertRow()
  for (const column of columns) {
    const th = document.createElement('th')
    th.textContent = column
    head.appendChild(th)
  }
  for (const row of rows) {
    const tr = resultTable.insertRow()
    for (const cell of row) {
      tr.insertCell().textContent = cell === null ? '' : cell
    }
  }
}

async function runQuery() {
  errorP.textContent = ''
  resultTable.textContent = ''
  const response = await fetch('/api/query/run', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': getCookie('csrftoken'),
    },
    body: JSON.stringify({ name: querySelect.value, values: collectValues() }),
  })
  if (redirectIfLoggedOut(response)) return

  let data = {}
  try {
    data = await response.json()
  } catch (e) {
    // keine JSON-Antwort, z. B. bei einem CSRF-Fehler
  }
  if (!response.ok) {
    errorP.textContent = data.error || 'Fehler ' + response.status
    return
  }
  renderTable(data.columns, data.rows)
}

querySelect.addEventListener('change', loadInfo)
runButton.addEventListener('click', runQuery)
loadQueries()
```

### `css/style.css`

```css
body {
  font-family: sans-serif;
  max-width: 800px;
  margin: 2rem auto;
  padding: 0 1rem;
}

label {
  display: block;
  margin: 0.5rem 0;
}

table {
  border-collapse: collapse;
  margin-top: 1rem;
}

th, td {
  border: 1px solid #999;
  padding: 0.3rem 0.6rem;
}

th {
  background: #eee;
}

.error {
  color: #b00020;
}
```

## 7. Daten ändern (INSERT / UPDATE / DELETE)

Auch **schreibende Abfragen** funktionieren, wenn du sie als gespeicherte Abfrage mit Platzhaltern anlegst. Beispiel "Neuen Kunden anlegen":

```sql
INSERT INTO kunde (name, stadt) VALUES ('{name}', '{stadt}');
```

Die Website ruft sie wie jede andere Abfrage auf:

```js
await fetch('/api/query/run', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-CSRFToken': getCookie('csrftoken'),
  },
  body: JSON.stringify({
    name: 'Kunden/Neuen Kunden anlegen',
    values: { name: 'Max', stadt: 'Berlin' },
  }),
})
```

Denk daran, die Abfrage für Datenbank-Nutzer freizugeben, wenn auch sie damit Daten ändern dürfen sollen.

## 8. Grenzen

- Keine eigene Serverlogik (kein PHP, kein Python).
- Keine externen Domains oder APIs für die Daten.
- Kein freies SQL aus der Website, nur gespeicherte Abfragen.
- Externe Bibliotheken per CDN-`<script>`-Tag sind technisch möglich. Wir empfehlen aber reines JavaScript wie oben, dann verstehst du jede Zeile.

## 9. Fehlersuche

| Problem | Was tun? |
|---------|----------|
| **Nichts passiert** | Öffne die Browser-Konsole (**F12**, Reiter "Konsole" und "Netzwerk"). Dort stehen JavaScript-Fehler und die Antworten des Servers. |
| **403** bei einer Abfrage | Die Abfrage ist für deinen Account nicht freigegeben (oder der Name ist falsch geschrieben). Der Projekt-Admin muss sie unter "Nutzer & Freigaben" freigeben. |
| **403 "CSRF verification failed"** | Der Header `X-CSRFToken` fehlt oder ist falsch. Prüfe `getCookie('csrftoken')`. Lade die Seite neu, falls das Cookie fehlt. |
| **404** | Den Abfrage-Namen gibt es nicht. Prüfe Schreibweise, Leerzeichen und Ordner (`Ordner/Name`) und nutze `encodeURIComponent` bei `/info`. |
| **400** | SQL-Fehler. Der Text steht in `error`. Teste die Abfrage zuerst in der SQL-IDE. |
| **Plötzlich Login-Seite** | Die Sitzung ist nach 30 Minuten abgelaufen. Melde dich neu an und prüfe `response.redirected` im JS (siehe oben). |
| **CSS/JS wird nicht geladen** | Prüfe die Pfade (relativ zu `index.html`) und die Schreibweise der Dateinamen. |
