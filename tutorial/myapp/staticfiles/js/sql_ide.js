// SQL IDE client-side logic: Ace initialization and SQL execution
// File list functionality is in file_list.js
function initAce() {
    try {
        ace.require("ace/ext/language_tools");
        const editor = ace.edit("editor");
        editor.setTheme("ace/theme/twilight");
        editor.session.setMode("ace/mode/sql");
        globalThis.sqlAceEditor = editor;
        editor.setOptions({
            enableBasicAutocompletion: true,
            enableSnippets: true,
            enableLiveAutocompletion: false,
            wrap: true, // long lines wrap at the editor width (at spaces where possible)
        });
        globalThis.sqlAceEditor.setValue("");

        editor.commands.addCommand({
            name: 'runSql',
            bindKey: { win: 'Ctrl-Enter', mac: 'Command-Enter' },
            exec: runSqlFromEditor,
        });
        editor.commands.addCommand({
            name: 'saveSql',
            bindKey: { win: 'Ctrl-S', mac: 'Command-S' },
            exec: () => onSaveClick(),
        });
        // the editor height changes with the splitters and the tab pane
        new ResizeObserver(() => editor.resize()).observe(document.getElementById('editor'));

        // Update editor colors when theme changes
        updateEditorColors();
    } catch (err) {
        console.error('Error initializing ACE editor:', err);
    }
}

const ACE_MODES = { html: 'html', css: 'css', js: 'javascript', json: 'json' };

/**
 * Sets the Ace mode for the open file and hides the SQL-only controls (run, results, templates) for frontend files
 * @param {string} filename - Name of the open file ('' if none)
 * @param {boolean} isFrontend - True for a file of the project website
 */
function applyEditorMode(filename, isFrontend) {
    const extension = filename.split('.').pop().toLowerCase();
    const mode = isFrontend ? (ACE_MODES[extension] ?? 'text') : 'sql';
    globalThis.sqlAceEditor?.session.setMode(`ace/mode/${mode}`);
    document.getElementById('sql-ide')?.classList.toggle('frontend-mode', isFrontend);
}
globalThis.applyEditorMode = applyEditorMode;

function updateEditorColors() {
    const editor = globalThis.sqlAceEditor;
    if (!editor) return;

    // Force refresh of editor rendering
    editor.renderer.updateFull();
}

// File list functionality moved to file_list.js

function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
    }

async function parseErrorResponse(resp) {
    let errorMsg = `HTTP ${resp.status}`;
    try {
        const ct = resp.headers.get('content-type') || '';
        const bodyText = await resp.text();
        if (ct.includes('application/json')) {
            try {
                const jb = JSON.parse(bodyText);
                if (jb?.error) errorMsg = jb.error;
                else if (jb?.message) errorMsg = jb.message;
                else errorMsg = JSON.stringify(jb);
            } catch (e) {
                errorMsg = bodyText || errorMsg;
                console.error('Error parsing JSON error body', e);
            }
        } else {
            errorMsg = bodyText || errorMsg;
        }
    } catch (e) {
        console.error('Error reading error body', e);
    }
    return errorMsg;
}

const LINK_PATTERN = /(?:https?:\/\/|www\.)[^\s<>"']+|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+/gi;
const LINK_TRAILING_PUNCTUATION = '.,;:!?)"\'>';

function stripTrailingPunctuation(link) {
    let end = link.length;
    while (end > 0 && LINK_TRAILING_PUNCTUATION.includes(link[end - 1])) end--;
    return link.slice(0, end);
}

function linkHref(link) {
    const lower = link.toLowerCase();
    if (lower.startsWith('http')) return link;
    if (lower.startsWith('www.')) return 'https://' + link;
    return 'mailto:' + link;
}

// Append text to an element; URLs, www. addresses and e-mail addresses become links (no innerHTML)
function appendLinkified(element, text) {
    let position = 0;
    for (const match of text.matchAll(LINK_PATTERN)) {
        const link = stripTrailingPunctuation(match[0]);
        if (!link) continue;
        if (match.index > position) {
            element.appendChild(document.createTextNode(text.slice(position, match.index)));
        }
        const a = document.createElement('a');
        a.href = linkHref(link);
        if (!a.href.startsWith('mailto:')) {
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
        }
        a.textContent = link;
        element.appendChild(a);
        position = match.index + link.length;
    }
    if (position < text.length) {
        element.appendChild(document.createTextNode(text.slice(position)));
    }
}

/**
 * Shows a message as a pill at the top of the results
 * @param {string} kind - 'success' or 'error'
 * @param {string} html - Message (already escaped)
 */
function showSqlStatus(kind, html) {
    if (kind === 'error') document.getElementById('sql-results')?.replaceChildren();
    const container = document.getElementById('sql-success');
    if (!container) return;
    container.style.display = 'block';
    container.innerHTML = `<div class="sql-status-${kind}">${html}</div>`;
    container.title = container.textContent;
}

function renderResultsTable(columns, rows, resultsContainer) {
    if(columns.length > 0) {
        resultsContainer.style.padding = '10px';
    }
    else {
        resultsContainer.style.padding = '0px';
    }

    const table = document.createElement('table');
    table.setAttribute('border', '1');
    table.style.width = '100%';
    table.style.borderCollapse = 'collapse';

    const thead = document.createElement('thead');
    const headerRow = document.createElement('tr');
    for (const col of columns) {
        const th = document.createElement('th');
        th.style.paddingLeft = '4px';
        th.textContent = col;
        headerRow.appendChild(th);
    }
    thead.appendChild(headerRow);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    for (const r of rows) {
        const tr = document.createElement('tr');
        for (const cell of r) {
            const td = document.createElement('td');
            td.style.borderColor = 'var(--border-color)';
            td.style.paddingLeft = '4px';
            appendLinkified(td, cell === null || cell === undefined ? '' : String(cell));
            tr.appendChild(td);
        }
        tbody.appendChild(tr);
    }
    table.appendChild(tbody);

    resultsContainer.innerHTML = '';
    resultsContainer.appendChild(table);
}

// Headers for JSON POST requests (with CSRF token)
function jsonHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    const csrftoken = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (csrftoken) headers['X-CSRFToken'] = csrftoken;
    return headers;
}

function postJson(url, payload) {
    return fetch(url, { method: 'POST', headers: jsonHeaders(), body: JSON.stringify(payload) });
}

// Resolves subqueries; returns the SQL, or null if that failed with an error message (shown in the results)
async function resolveSubqueries(sql) {
    try {
        const resp = await postJson('/api/sql/resolve_subqueries', { sql: sql });
        if (resp.ok) return await resp.text();
        console.error(`Error resolving subqueries: `, resp.status);
        document.getElementById('sql-results').innerHTML = `<div style="padding:8px;color:var(--text-danger);">${escapeHtml(await resp.text())}</div>`;
        return null;
    } catch (e) {
        console.error(`Error resolving subqueries:`, e);
        return sql;
    }
}

// Asks for the values of the placeholders {name} / {name}[SQL] of the SQL.
// Returns {values} ({} values = no placeholders), or null if aborted (error shown or 'Abbrechen')
async function askPlaceholderValues(sql) {
    const resp = await postJson('/api/sql/placeholders', { sql: sql });
    if (resp.redirected || !(resp.headers.get('content-type') || '').includes('application/json')) {
        showSqlStatus('error', 'Sitzung abgelaufen. Bitte neu anmelden.');
        return null;
    }
    const data = await resp.json();
    if (!resp.ok) {
        showSqlStatus('error', `Fehler: ${escapeHtml(data.error)}`);
        return null;
    }
    if (data.inputs.length + data.dropdowns.length === 0) return { values: undefined };
    const values = await showPlaceholderDialog(data.inputs, data.dropdowns);
    if (values === null) return null;
    // empty fields keep their placeholder as written (e.g. braces in JSON text)
    return { values: Object.fromEntries(Object.entries(values).filter(([, value]) => value !== '')) };
}

// Run SQL from editor and render results into #sql-results
async function runSqlFromEditor() {
    const editor = globalThis.sqlAceEditor;
    if (!editor || document.getElementById('sql-ide')?.classList.contains('frontend-mode')) return;
    const sql = await resolveSubqueries(editor.getValue());
    if (sql === null) return;

    const successContainer = document.getElementById('sql-success');
    const resultsContainer = document.getElementById('sql-results');
    if (!resultsContainer) return;

    // before the placeholders: the SQL of dropdowns [...] runs when they are loaded
    const proceed = await warnIfDDL(sql);
    if (!proceed) return;

    let placeholders;
    try {
        placeholders = await askPlaceholderValues(sql);
    } catch (err) {
        console.error('Placeholder error', err);
        showSqlStatus('error', `Fehler beim Ausführen der Abfrage: ${escapeHtml(err)}`);
        return;
    }
    if (placeholders === null) return;

    // Hide success container at the start
    if (successContainer) {
        successContainer.style.display = 'none';
        successContainer.innerHTML = '';
        successContainer.title = '';
    }

    resultsContainer.innerHTML = '<div style="padding:8px;color:var(--text-secondary);">Ausführen…</div>';
    try {
        const resp = await postJson('/api/sql/run', { sql: sql, values: placeholders.values });
        if (!resp.ok) {
            const errorMsg = await parseErrorResponse(resp);
            showSqlStatus('error', `Fehler beim Ausführen der Abfrage: ${escapeHtml(errorMsg)}`);
            console.error('Run SQL HTTP error', resp.status, errorMsg);
            return;
        }
        const data = await resp.json();
        if (data.error) {
            showSqlStatus('error', `Fehler: ${escapeHtml(data.error)}`);
            return;
        }
        const columns = data.columns || [];
        const rows = data.result || [];
        renderResultsTable(columns, rows, resultsContainer);
        showSqlStatus('success', '<i class="fas fa-check-circle" aria-hidden="true"></i> Abfrage erfolgreich ausgeführt.');
    } catch (err) {
        console.error('Run SQL error', err);
        showSqlStatus('error', `Fehler beim Ausführen der Abfrage: ${escapeHtml(err)}`);
    }
}

function checkDDL(query) {
    if (typeof query !== 'string') {
        return false;
    }
    const ddlPattern = /(^|;|\[)\s*(CREATE|ALTER|DROP|TRUNCATE|RENAME)\b/i;
    return ddlPattern.test(query);
}

async function warnIfDDL(query) {
    if (checkDDL(query)) {
        return await globalThis.showConfirmDialog(
            "Achtung: Diese Abfrage enthält DDL-Befehle (z.B. CREATE, ALTER, DROP). Diese Befehle verändern die Datenbankstruktur (ohne dabei das Klassendiagramm anzupassen) und können nicht rückgängig gemacht werden. Führe solche Befehle nur aus, wenn du weißt, was du tust!",
            "fas fa-exclamation-triangle"
        );
    }
    return true;
}

// Settings of the IDE layout are kept in the browser (localStorage can throw, e.g. when storage is blocked)
function loadSetting(key) {
    try {
        return localStorage.getItem('sqlIde.' + key);
    } catch (err) {
        console.warn('localStorage not available', err);
        return null;
    }
}

function saveSetting(key, value) {
    try {
        localStorage.setItem('sqlIde.' + key, value);
    } catch (err) {
        console.warn('localStorage not available', err);
    }
}

/**
 * Makes a separator draggable and usable with the arrow keys
 * @param {HTMLElement} splitter - The splitter button
 * @param {Object} opts - min, max(), get(), set(px), save(px), fromPointer(event), keys [smaller, bigger],
 *   optional collapseBelow (smaller values are applied as 0)
 * @returns {Function} Applies a size (clamped, not saved), e.g. a stored one
 */
function initSplitter(splitter, opts) {
    let current = 0;
    let dragged = false;
    const move = (value, persist) => {
        const max = Math.max(opts.min, opts.max());
        const collapsed = value < opts.collapseBelow;
        const size = collapsed ? 0 : Math.min(Math.max(value, opts.min), max);
        opts.set(size);
        current = size;
        if (persist) opts.save(size);
        globalThis.sqlAceEditor?.resize();
    };
    // a drag is saved when it ends, so that dragging a pane shut keeps its last size
    const stopDrag = () => {
        splitter.classList.remove('dragging');
        if (dragged) opts.save(current);
        dragged = false;
    };

    splitter.addEventListener('pointerdown', (e) => {
        e.preventDefault(); // no text selection or native drag while dragging
        splitter.focus({ focusVisible: false });
        splitter.setPointerCapture(e.pointerId);
        splitter.classList.add('dragging');
    });
    splitter.addEventListener('pointermove', (e) => {
        if (!splitter.hasPointerCapture(e.pointerId)) return;
        dragged = true;
        move(opts.fromPointer(e), false);
    });
    splitter.addEventListener('pointerup', stopDrag);
    splitter.addEventListener('pointercancel', stopDrag);
    splitter.addEventListener('keydown', (e) => {
        const direction = opts.keys.indexOf(e.key);
        if (direction === -1) return;
        e.preventDefault();
        move(opts.get() + (direction === 0 ? -20 : 20), true);
    });
    return (value) => move(value, false);
}

function initSidebarSplitter() {
    const ide = document.getElementById('sql-ide');
    const sidebar = document.getElementById('file-explorer');
    const splitter = document.getElementById('sidebar-splitter');
    if (!ide || !sidebar || !splitter) return;
    const apply = initSplitter(splitter, {
        min: 150,
        max: () => ide.clientWidth / 2,
        get: () => sidebar.offsetWidth,
        set: (px) => ide.style.setProperty('--sidebar-width', px + 'px'),
        save: (px) => saveSetting('sidebarWidth', Math.round(px)),
        fromPointer: (e) => e.clientX - sidebar.getBoundingClientRect().left - splitter.offsetWidth / 2,
        keys: ['ArrowLeft', 'ArrowRight'],
    });
    const saved = Number(loadSetting('sidebarWidth'));
    if (saved) apply(saved);
}

function initEditorSplitter() {
    const area = document.getElementById('editor-results');
    const editorElem = document.getElementById('editor');
    const splitter = document.getElementById('editor-splitter');
    if (!area || !editorElem || !splitter) return;
    const available = () => area.clientHeight - splitter.offsetHeight;
    const apply = initSplitter(splitter, {
        min: 80,
        max: () => available() - 80,
        get: () => editorElem.offsetHeight,
        set: (px) => area.style.setProperty('--editor-ratio', px / available()),
        save: (px) => saveSetting('editorRatio', px / available()),
        fromPointer: (e) => e.clientY - area.getBoundingClientRect().top - splitter.offsetHeight / 2,
        keys: ['ArrowUp', 'ArrowDown'],
    });
    const saved = Number(loadSetting('editorRatio'));
    if (saved) apply(saved * available());
}

/**
 * Makes buttons with role="tab" switch their panels (found via aria-controls)
 * @param {HTMLElement[]} tabs - The tabs of one tablist
 * @param {string} key - Name under which the selected tab is remembered
 * @param {boolean} closable - A click on the selected tab closes its panel (no tab selected)
 * @param {Function} [onChange] - Called with the selected tab (or null)
 * @returns {Function} Selects a tab (or null)
 */
function initTabGroup(tabs, key, closable, onChange) {
    const show = (selectedTab) => {
        for (const tab of tabs) {
            const selected = tab === selectedTab;
            tab.setAttribute('aria-selected', String(selected));
            document.getElementById(tab.getAttribute('aria-controls')).hidden = !selected;
        }
        saveSetting(key, selectedTab?.id ?? '');
        onChange?.(selectedTab);
    };
    for (const tab of tabs) {
        tab.addEventListener('click', () => show(closable && tab.getAttribute('aria-selected') === 'true' ? null : tab));
    }
    const saved = tabs.find((tab) => tab.id === loadSetting(key));
    show(saved || (closable ? null : tabs[0]));
    return show;
}

// Tabs above the editor open one pane (schema, templates, tutorial); its height is set with the splitter below it.
// Dragging the splitter from the closed state opens the last used tab, dragging it very small (or a click on
// the selected tab) closes the pane. The tutorial pane has its own tabs, one per topic.
function initTabs() {
    const main = document.getElementById('ide-main');
    const tabBar = main?.querySelector('.sql-tabbar');
    const panes = document.getElementById('ide-panes');
    const splitter = document.getElementById('panes-splitter');
    const editorSplitter = document.getElementById('editor-splitter');
    if (!tabBar || !panes || !splitter || !editorSplitter) return;
    const tabs = [...document.querySelectorAll('.sql-tab:not(.sql-subtab)')];
    const minHeight = 60;
    const isOpen = () => main.classList.contains('panes-open');
    const available = () => main.clientHeight - tabBar.offsetHeight - splitter.offsetHeight - editorSplitter.offsetHeight;
    let height = Number(loadSetting('panesHeight'));
    let lastTab = tabs.find((tab) => tab.id === loadSetting('lastTab')) ?? tabs[0];
    const target = () => height || available() * 0.35;
    let select = null;
    const apply = initSplitter(splitter, {
        min: minHeight,
        collapseBelow: minHeight,
        max: () => available() - 160,
        // closed: one arrow key step down opens the pane at its minimum
        get: () => (isOpen() ? panes.offsetHeight : minHeight - 20),
        set: (px) => {
            if (px > 0 && !isOpen()) select(lastTab);
            if (px > 0) main.style.setProperty('--panes-height', px + 'px');
            else if (isOpen()) select(null);
        },
        save: (px) => {
            if (!px) return;
            height = px;
            saveSetting('panesHeight', Math.round(px));
        },
        fromPointer: (e) => e.clientY - tabBar.getBoundingClientRect().bottom - splitter.offsetHeight / 2,
        keys: ['ArrowUp', 'ArrowDown'],
    });
    select = initTabGroup(tabs, 'tab', true, (tab) => {
        main.classList.toggle('panes-open', Boolean(tab));
        if (tab) {
            lastTab = tab;
            saveSetting('lastTab', tab.id);
        }
        apply(tab ? target() : 0);
    });
    globalThis.addEventListener('resize', () => {
        if (isOpen()) apply(target());
    });
    initTabGroup([...document.querySelectorAll('.sql-subtab')], 'topic', false);
}

// Narrow screens: the file list is shown on demand
function initFilesToggle() {
    const ide = document.getElementById('sql-ide');
    const btn = document.getElementById('toggle-files-btn');
    if (!ide || !btn) return;
    btn.addEventListener('click', () => {
        const open = ide.classList.toggle('files-open');
        btn.setAttribute('aria-expanded', String(open));
    });
}

async function onSaveClick(e) {
    e?.preventDefault();
    e?.stopPropagation();
    await saveCurrentFile();
}

// Wire up events once DOM is ready
document.addEventListener('DOMContentLoaded', function () {
    initAce();
    initSidebarSplitter();
    initEditorSplitter();
    initTabs();
    initFilesToggle();

    const syncBtn = document.getElementById('sync-sql-btn');
    if (syncBtn) syncBtn.addEventListener('click', loadFileList);

    const saveBtn = document.getElementById('save-sql-btn');
    if (saveBtn) saveBtn.addEventListener('click', onSaveClick);

    const addBtn = document.getElementById('add-sql-btn');
    if (addBtn) addBtn.addEventListener('click', () => addSQLFileDialog());

    const addFolderBtn = document.getElementById('add-folder-btn');
    if (addFolderBtn) addFolderBtn.addEventListener('click', addFolderDialog);

    const runBtn = document.getElementById('run-sql-btn');
    if (runBtn) runBtn.addEventListener('click', runSqlFromEditor);

    // warn before leaving the page with unsaved changes (the Playground is kept in sessionStorage instead)
    globalThis.addEventListener('beforeunload', (e) => {
        const editor = globalThis.sqlAceEditor;
        if (!editor || !globalThis.getFilenameOnLoad?.()) return;
        if (editor.getValue() === globalThis.getContentOnLoad()) return;
        if (globalThis.getFilenameOnLoad() === 'Playground') {
            globalThis.storePlayground(editor.getValue());
        } else {
            e.preventDefault();
            e.returnValue = '';
        }
    });

    // load files if explorer exists
    if (document.getElementById('file-list')) loadFileList();
});

// Listen for theme changes
globalThis.addEventListener('themeChanged', function() {
    updateEditorColors();
});

