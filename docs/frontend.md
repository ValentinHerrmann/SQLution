# Eigene Website mit SQLution bauen

Du kannst für dein Projekt **eigene Websites** mit HTML, CSS und JavaScript bauen. Ein Projekt kann mehrere Websites haben, jede in ihrem eigenen Ordner. Die Daten holt sie sich aus deinen gespeicherten Abfragen.

## 1. Wer darf was?

- Die Websites baut der Account `<projekt>_admin`.
- Öffnen können sie nur Accounts desselben Projekts: `<projekt>_admin` und die Datenbank-Nutzer `<projekt>_<name>`.
- Der Projekt-Admin legt auf der Seite **"Nutzer & Freigaben"** im Bereich **"Websites"** fest, wer welche Website sehen darf (wie bei den Abfragen). Unterseiten, CSS, JS und Bilder einer Website haben dieselbe Freigabe wie die Website.

## 2. Websites und Dateien anlegen

- Im SQL-Editor gibt es den Bereich **"Frontend (Website)"**. Mit **"+"** legst du eine neue Website an. Der Name darf kein `/` enthalten und nicht mit `.` oder `~` beginnen. SQLution legt darin eine Start-`index.html` an.
- In einer Website fügst du mit dem **"+"**-Button Dateien hinzu. Erlaubt sind `.html`, `.css`, `.js`, `.json` und `.txt`, auch in Unterordnern (z. B. `css/style.css`).
- Jede Website hat einen Button mit der Weltkugel zum Öffnen sowie Buttons zum Umbenennen und Löschen.
- Bilder kannst du nicht im Editor anlegen. Leg sie in der Projekt-ZIP im Ordner `~website/<name>/` ab und importiere die ZIP. Die Websites sind auch im ZIP-Export enthalten.
- `https://sqlution.de/website/<name>/` zeigt die `index.html` der Website. Unterseiten und Dateien liegen unter `/website/<name>/<pfad>`. Relative Links wie `href="css/style.css"` funktionieren.
- `https://sqlution.de/website/` zeigt alle Websites, die du öffnen darfst.
- In der oberen Navigation heißt der Eintrag **"Website"**, wenn du genau eine Website öffnen darfst, sonst **"Websites"**. Wenn du genau eine Website öffnen darfst, landest du nach dem Login direkt auf ihr.

## 3. Woher kommen die Daten?

Die Website führt **nur gespeicherte Abfragen** aus, kein freies SQL.

- Datenbank-Nutzer dürfen nur Abfragen ausführen, die für sie freigegeben sind (wie bei den Nutzerfunktionen). Website und Abfragen werden **getrennt** freigegeben. Ein Nutzer braucht beides.
- Der Name einer Abfrage ist der Name aus dem SQL-Editor, z. B. `Kunden/Liste`.
- Platzhalter funktionieren wie in den Nutzerfunktionen. Ihre Werte schickst du in `values` mit.
- Auch schreibende Abfragen (INSERT, UPDATE, DELETE) rufst du so auf.

## 4. Die API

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
  location.href = '/accounts/login/?next=' + encodeURIComponent(location.pathname)
}
```

## 5. Vollständiges Beispiel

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
    location.href = '/accounts/login/?next=' + encodeURIComponent(location.pathname)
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

## 6. Grenzen

- Keine eigene Serverlogik (kein PHP, kein Python).
- Keine externen Domains oder APIs für die Daten.
- Externe Bibliotheken per CDN-`<script>`-Tag sind technisch möglich. Wir empfehlen aber reines JavaScript wie oben, dann verstehst du jede Zeile.

## 7. Fehlersuche

| Problem | Was tun? |
|---------|----------|
| **Nichts passiert** | Browser-Konsole öffnen (**F12**, Reiter "Konsole" und "Netzwerk"). Dort stehen JavaScript-Fehler und die Antworten des Servers. |
| **403 "CSRF verification failed"** | Der Header `X-CSRFToken` fehlt oder ist falsch. Seite neu laden, falls das Cookie fehlt. |
| **403 beim Öffnen der Website** | Die Website ist für deinen Account nicht freigegeben. Frag deinen Projekt-Admin. |
| **403** bei einer Abfrage | Die Abfrage ist für deinen Account nicht freigegeben oder der Name ist falsch geschrieben. |
| **404** | Die Abfrage gibt es nicht. `encodeURIComponent` bei `/info` nicht vergessen. |
| **400** | SQL-Fehler, der Text steht in `error`. Teste die Abfrage im SQL-Editor. |
| **Plötzlich Login-Seite** | Die Sitzung ist abgelaufen (siehe oben). |
