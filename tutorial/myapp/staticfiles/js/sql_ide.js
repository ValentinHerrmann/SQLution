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
        // the editor height changes with splitters, tabs and the toolbar
        new ResizeObserver(() => editor.resize()).observe(document.getElementById('editor'));

        // Update editor colors when theme changes
        updateEditorColors();
    } catch (err) {
        console.error('Error initializing ACE editor:', err);
    }
}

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

/**
 * Shows a message next to the toolbar buttons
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
            td.textContent = cell === null || cell === undefined ? '' : String(cell);
            tr.appendChild(td);
        }
        tbody.appendChild(tr);
    }
    table.appendChild(tbody);

    resultsContainer.innerHTML = '';
    resultsContainer.appendChild(table);
}

// Run SQL from editor and render results into #sql-results
async function runSqlFromEditor() {
    const editor = globalThis.sqlAceEditor;
    if (!editor) return;
    let sql = editor.getValue();
    try {
        const csrftoken = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
        const headers = { 'Content-Type': 'application/json' };
        if (csrftoken) {
            headers['X-CSRFToken'] = csrftoken;
        }
        const resp = await fetch('/api/sql/resolve_subqueries', {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({ sql: sql })
        });
        if (resp.ok) {
            sql = await resp.text();    
        } else {
            console.error(`Error resolving subqueries: `, resp.status);
            document.getElementById('sql-results').innerHTML = `<div style="padding:8px;color:var(--text-danger);">${escapeHtml(await resp.text())}</div>`;
            return;
        }
    } catch (e) {
        console.error(`Error resolving subqueries:`, e);
    }

    const proceed = await warnIfDDL(sql);
    if(!proceed) {
        return;
    }

    const successContainer = document.getElementById('sql-success');
    const resultsContainer = document.getElementById('sql-results');
    if (!resultsContainer) return;

    // Hide success container at the start
    if (successContainer) {
        successContainer.style.display = 'none';
        successContainer.innerHTML = '';
        successContainer.title = '';
    }

    resultsContainer.innerHTML = '<div style="padding:8px;color:var(--text-secondary);">Ausführen…</div>';
    try {
        const csrftoken = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
        const headers = { 'Content-Type': 'application/json' };
        if (csrftoken) headers['X-CSRFToken'] = csrftoken;
        const resp = await fetch('/api/sql/run', {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({ sql: sql })
        });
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
    const ddlPattern = /(^|;)\s*(CREATE|ALTER|DROP|TRUNCATE|RENAME)\b/i;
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
 * @param {HTMLElement} splitter - Element with role="separator"
 * @param {Object} opts - min, max(), get(), set(px), save(px), fromPointer(event), keys [smaller, bigger]
 * @returns {Function} Applies a size (clamped, not saved), e.g. a stored one
 */
function initSplitter(splitter, opts) {
    const move = (value, persist) => {
        const max = Math.max(opts.min, opts.max());
        const size = Math.min(Math.max(value, opts.min), max);
        opts.set(size);
        splitter.setAttribute('aria-valuemin', opts.min);
        splitter.setAttribute('aria-valuemax', Math.round(max));
        splitter.setAttribute('aria-valuenow', Math.round(size));
        if (persist) opts.save(size);
        globalThis.sqlAceEditor?.resize();
    };
    const stopDrag = () => splitter.classList.remove('dragging');

    splitter.addEventListener('pointerdown', (e) => {
        splitter.setPointerCapture(e.pointerId);
        splitter.classList.add('dragging');
    });
    splitter.addEventListener('pointermove', (e) => {
        if (splitter.hasPointerCapture(e.pointerId)) move(opts.fromPointer(e), true);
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
}

// Tabs above the editor open one pane (schema, templates, tutorial) below them; a second click closes it.
// The tutorial pane has its own tabs, one per topic.
function initTabs() {
    const main = document.getElementById('ide-main');
    if (!main) return;
    initTabGroup([...document.querySelectorAll('.sql-tab:not(.sql-subtab)')], 'tab', true, (tab) => {
        main.classList.toggle('panes-open', Boolean(tab));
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

