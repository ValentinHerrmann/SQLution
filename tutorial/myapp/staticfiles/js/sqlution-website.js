// Hilfsfunktionen für Websites: kümmert sich um Anmeldung (Login) und Sicherheit (CSRF).
// Wird unter /website/~sqlution.js ausgeliefert und von Schüler:innen nicht verändert.
const SQLution = (function () {
  function getCookie(name) {
    const match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return match ? decodeURIComponent(match[1]) : '';
  }

  // Schickt eine Anfrage an die API und gibt die JSON-Antwort zurück.
  async function request(url, options = {}) {
    const headers = {'Content-Type': 'application/json'};
    if (options.method === 'POST') {
      headers['X-CSRFToken'] = getCookie('csrftoken');
    }
    const response = await fetch(url, {...options, headers});
    if (response.redirected) {
      // Sitzung abgelaufen: zurück zur Anmeldung
      location.href = '/accounts/login/?next=' + encodeURIComponent(location.pathname);
      throw new Error('Bitte melde dich neu an.');
    }
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {}; // Antwort ohne JSON: es bleibt bei der Statusmeldung
    }
    if (!response.ok) {
      throw new Error(data.error || 'Fehler ' + response.status);
    }
    return data;
  }

  return {
    // Alle Abfragen, die du sehen darfst
    async listQueries() {
      return (await request('/api/query/list')).queries;
    },
    // Eingaben und Dropdowns einer Abfrage
    queryInfo(name) {
      return request('/api/query/info?name=' + encodeURIComponent(name));
    },
    // Führt eine Abfrage aus: {columns, rows}
    async runQuery(name, values = {}) {
      const data = await request('/api/query/run', {method: 'POST', body: JSON.stringify({name, values})});
      return {columns: data.columns, rows: data.rows};
    },
  };
})();
