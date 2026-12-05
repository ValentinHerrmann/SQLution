// File list management for SQL IDE
// Handles file explorer, file operations (create, delete, rename), and file loading

let filenameOnLoad = "";
let contentOnLoad = "";
let versionOnLoad = "";
let loadRequestId = 0; // a response for an older click must not overwrite what a newer click loaded
let loadedFiles = []; // filenames of the last loaded file list (needed to count the files of a folder)
let loadedFolders = []; // folder names of the last loaded file list (offered when moving a file)

/**
 * Builds the API url of a SQL file. A name like "Ordner/Name" keeps its '/'
 * @param {string} f - Filename (with or without .sql)
 * @returns {string} API url
 */
function fileList_url(f) {
    const base = f.replace(/\.sql$/i, '');
    return `/api/sql/${base.split('/').map(encodeURIComponent).join('/')}.sql`;
}

/**
 * @returns {Object} Headers for a JSON request, with the CSRF token if there is one
 */
function fileList_headers() {
    const csrftoken = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
    const headers = { "Content-Type": "application/json" };
    if (csrftoken) headers['X-CSRFToken'] = csrftoken;
    return headers;
}

/**
 * Splits a filename into its folder and its label
 * @param {string} f - Filename, e.g. "Ordner/Name.sql" or "Name.sql"
 * @returns {{folder: string, label: string}} Folder ('' if none) and the filename without folder
 */
function fileList_splitName(f) {
    const pos = f.indexOf('/');
    if (pos === -1) return { folder: '', label: f };
    return { folder: f.slice(0, pos), label: f.slice(pos + 1) };
}

/**
 * Empties the editor (used when the open file or its folder was deleted)
 */
function fileList_clearEditor() {
    const editor = globalThis.sqlAceEditor;
    if (editor) editor.setValue('', -1);
    filenameOnLoad = '';
    contentOnLoad = '';
}

/**
 * Keeps the Playground content for this browser tab (sessionStorage can throw, e.g. when storage is blocked)
 * @param {string} content - Editor content
 */
function storePlayground(content) {
    try {
        sessionStorage.setItem('sql_playground', content);
    } catch (err) {
        console.warn('sessionStorage not available', err);
    }
}

/**
 * @returns {string|null} Playground content stored by storePlayground
 */
function loadPlayground() {
    try {
        return sessionStorage.getItem('sql_playground');
    } catch (err) {
        console.warn('sessionStorage not available', err);
        return null;
    }
}

/**
 * Creates a button for the file list with specified styling and click handler
 * @param {string} title - Button title/tooltip
 * @param {string} color - CSS color for the button
 * @param {string} f - Filename
 * @param {string} icon - Font Awesome icon class
 * @param {Function} onclick - Click event handler
 * @returns {HTMLButtonElement} Configured button element
 */
function createBtnFilelistInline(title, color, f, icon, onclick) {
    let btn = document.createElement('button');
    btn.type = 'button';
    btn.title = title;
    btn.innerHTML = `<i class="${icon}" aria-hidden="true"></i>`;
    btn.style.marginLeft = '0px';
    btn.style.background = 'transparent';
    btn.style.border = 'none';
    btn.style.color = color;
    btn.style.cursor = 'pointer';
    btn.style.display = 'none';
    btn.addEventListener('click', async (e) => onclick(e, f));
    return btn;
}

/**
 * Handles delete button click event
 * @param {Event} e - Click event
 * @param {string} f - Filename to delete
 */
async function on_delBtn_click(e, f) {
    e.stopPropagation();
    const ok = await globalThis.showConfirmDialog(
        `Datei "${f}" wirklich löschen? Eine Kopie bleibt als "${f}_deleted" erhalten (im ZIP-Export enthalten).`,
        "fas fa-trash",
        "var(--accent-danger)"
    );
    if (ok) {
        await deleteFile(f);
    }
}

/**
 * Handles rename button click event
 * @param {Event} e - Click event
 * @param {string} f - Filename to rename
 */
async function on_rnBtn_click(e, f) {
    e.stopPropagation();
    const { folder, label } = fileList_splitName(f);
    let newName = await globalThis.showInputDialog(`Neuer Name für "${label}"`, label.replace(/\.sql$/i, ''));
    if (!newName) return;
    if (!newName.toLowerCase().endsWith('.sql')) newName += '.sql';
    if (folder) newName = `${folder}/${newName}`;
    if (await renameFile(f, newName) && filenameOnLoad === f) {
        filenameOnLoad = newName;
    }
    await loadFileList();
}

/**
 * Handles move button click event: asks for a folder and moves the file there
 * @param {Event} e - Click event
 * @param {string} f - Filename to move
 */
async function on_mvBtn_click(e, f) {
    e.stopPropagation();
    const { folder, label } = fileList_splitName(f);
    const options = [{ value: '', label: '(kein Ordner)' }, ...loadedFolders.map((name) => ({ value: name, label: name }))];
    const newFolder = await globalThis.showSelectDialog(`In welchen Ordner soll "${label}" verschoben werden?`, options, folder);
    if (newFolder === null || newFolder === folder) return;
    const newName = newFolder ? `${newFolder}/${label}` : label;
    if (await renameFile(f, newName) && filenameOnLoad === f) {
        filenameOnLoad = newName;
    }
    await loadFileList();
}

/**
 * Renames a SQL file on the server. Its visibility for db-users moves along.
 * @param {string} oldName - Current filename
 * @param {string} newName - New filename
 * @returns {Promise<boolean>} True if the rename was successful
 */
async function renameFile(oldName, newName) {
    try {
        const resp = await fetch('/api/sql/rename', {
            method: "POST",
            headers: fileList_headers(),
            body: JSON.stringify({ old: oldName, new: newName })
        });
        if (resp.ok) return true;
        if (resp.status === 409) {
            showAlertDialog(`Eine Datei "${newName}" gibt es schon.`, "fas fa-exclamation-triangle", "var(--accent-danger)");
        } else if (resp.status === 400) {
            await showAlertDialog("Ungültiger Name.", "fas fa-exclamation-triangle", "var(--accent-danger)");
        } else {
            showAlertDialog("Fehler beim Umbenennen der SQL Datei.", "fas fa-exclamation-triangle", "var(--accent-danger)");
        }
    } catch (err) {
        console.error('Rename error', err);
        showAlertDialog("Fehler beim Umbenennen der SQL Datei.", "fas fa-exclamation-triangle", "var(--accent-danger)");
    }
    return false;
}

/**
 * Creates a delete button for a file
 * @param {string} f - Filename
 * @returns {HTMLButtonElement} Delete button
 */
function createDelBtn(f) {
    return createBtnFilelistInline('Löschen', 'var(--text-danger)', f, 'fas fa-trash', on_delBtn_click);
}

/**
 * Creates a rename button for a file
 * @param {string} f - Filename
 * @returns {HTMLButtonElement} Rename button
 */
function createRnBtn(f) {
    return createBtnFilelistInline('Umbenennen', 'var(--text-warning)', f, 'fas fa-edit', on_rnBtn_click);
}

/**
 * Creates a move button for a file
 * @param {string} f - Filename
 * @returns {HTMLButtonElement} Move button
 */
function createMvBtn(f) {
    return createBtnFilelistInline('Verschieben', 'var(--text-warning)', f, 'fas fa-folder-open', on_mvBtn_click);
}

/**
 * Deletes a SQL file from the server
 * @param {string} f - Filename to delete
 */
async function deleteFile(f) {
    try {
        const body = {
            method: 'DELETE',
            headers: fileList_headers()
        }

        const resp = await fetch(fileList_url(f), body);
        if (resp.ok) {
            // if deleted file was open, clear editor
            if (filenameOnLoad === f) fileList_clearEditor();
            await loadFileList();
        } else {
            showAlertDialog("Fehler beim Löschen der SQL Datei.", "fas fa-exclamation-triangle", "var(--accent-danger)");
        }
    }
    catch (err) {
        console.error('Delete error', err);
        alert('Fehler beim Löschen der Datei.');
    }
}

/**
 * Creates a list item element for a file or a folder
 * @param {string} f - Filename or folder name
 * @param {string} label - Text shown in the row
 * @param {boolean} isFolder - Folder rows are only selected, they load nothing into the editor
 * @returns {HTMLLIElement} List item element
 */
function fileList_createListElement(f, label = f, isFolder = false) {
    const li = document.createElement('li');
    li.style.display = 'flex';
    li.style.justifyContent = 'space-between';
    li.style.alignItems = 'center';
    li.style.padding = '10px';
    li.style.paddingRight = '2px';
    li.style.cursor = 'pointer';
    li.style.borderBottom = '1px solid var(--border)';
    li.style.borderRadius = '4px';
    li.style.marginBottom = '0px';

    const nameSpan = document.createElement('span');
    nameSpan.textContent = label;
    nameSpan.style.flex = '1 1 auto';
    if (isFolder) {
        nameSpan.innerHTML = '<i class="fas fa-folder" aria-hidden="true"></i> ';
        const bold = document.createElement('b');
        bold.textContent = label;
        nameSpan.appendChild(bold);
    }

    li.addEventListener('click', () => isFolder ? fileList_select(li) : loadFileIntoEditor(f, li));
    li.appendChild(nameSpan);

    return li;
}

/**
 * Creates button container with delete and rename buttons
 * @param {string} f - Filename
 * @returns {HTMLDivElement} Button container
 */
function fileList_createBtns(f) {
    const btn_li = document.createElement('div');
    btn_li.style.display = 'flex';
    btn_li.style.flexDirection = 'column';
    btn_li.style.gap = '1px';
    btn_li.style.alignItems = 'center';

    const delBtn = createDelBtn(f);
    const rnBtn = createRnBtn(f);
    const mvBtn = createMvBtn(f);
    btn_li.appendChild(rnBtn);
    btn_li.appendChild(mvBtn);
    btn_li.appendChild(delBtn);
    return btn_li;
}

/**
 * Highlights a list item and shows only its buttons
 * @param {HTMLLIElement} liElement - List item to select
 */
function fileList_select(liElement) {
    // hide all buttons on all list items
    for (const el of document.querySelectorAll('#file-list li')) {
        el.style.background = '';
        const buttons = el.querySelectorAll('button');
        for (const b of buttons) {
            b.style.display = 'none';
        }
    }
    // show all buttons for the selected list item
    if (liElement) {
        liElement.style.background = 'var(--text-muted)';
        const buttons = liElement.querySelectorAll('button');
        for (const b of buttons) {
            b.style.display = 'inline-block';
        }
    }
}

/**
 * Sends a request for a folder and tells the user if it failed
 * @param {string} method - PUT (create), POST (rename) or DELETE
 * @param {Object} body - Request body, e.g. {name} or {old, new}
 * @param {string} name - Folder name for the error message
 * @returns {Promise<boolean>} True if the request was successful
 */
async function fileList_folderRequest(method, body, name) {
    let message = "Fehler beim Bearbeiten des Ordners.";
    try {
        const resp = await fetch('/api/sql/folder', {
            method: method,
            headers: fileList_headers(),
            body: JSON.stringify(body)
        });
        if (resp.ok) return true;
        if (resp.status === 409) message = `Einen Ordner "${name}" gibt es schon.`;
        if (resp.status === 400) message = "Ungültiger Ordnername.";
    } catch (err) {
        console.error('Folder error', err);
    }
    await showAlertDialog(message, "fas fa-exclamation-triangle", "var(--accent-danger)");
    return false;
}

/**
 * Handles the "new file in folder" button click event
 * @param {Event} e - Click event
 * @param {string} folder - Folder name
 */
async function on_addInFolderBtn_click(e, folder) {
    e.stopPropagation();
    await addSQLFileDialog('', folder);
}

/**
 * Handles the folder rename button click event
 * @param {Event} e - Click event
 * @param {string} folder - Folder name
 */
async function on_rnFolderBtn_click(e, folder) {
    e.stopPropagation();
    const newName = await globalThis.showInputDialog(`Neuer Name für den Ordner "${folder}"`, folder);
    if (!newName || newName === folder) return;
    if (await fileList_folderRequest('POST', { old: folder, new: newName }, newName)) {
        if (filenameOnLoad.startsWith(folder + '/')) {
            filenameOnLoad = newName + filenameOnLoad.slice(folder.length);
        }
        await loadFileList();
    }
}

/**
 * Handles the folder delete button click event
 * @param {Event} e - Click event
 * @param {string} folder - Folder name
 */
async function on_delFolderBtn_click(e, folder) {
    e.stopPropagation();
    const count = loadedFiles.filter((f) => f.startsWith(folder + '/')).length;
    const ok = await globalThis.showConfirmDialog(
        `Ordner "${folder}" und alle ${count} SQL-Dateien darin wirklich löschen? Eine Kopie bleibt als "${folder}_deleted" erhalten (im ZIP-Export enthalten).`,
        "fas fa-trash",
        "var(--accent-danger)"
    );
    if (!ok || !await fileList_folderRequest('DELETE', { name: folder }, folder)) return;
    if (filenameOnLoad.startsWith(folder + '/')) fileList_clearEditor();
    await loadFileList();
}

/**
 * Creates button container with new file, rename and delete buttons for a folder
 * @param {string} folder - Folder name
 * @returns {HTMLDivElement} Button container
 */
function fileList_createFolderBtns(folder) {
    const btn_li = document.createElement('div');
    btn_li.style.display = 'flex';
    btn_li.style.flexDirection = 'column';
    btn_li.style.gap = '1px';
    btn_li.style.alignItems = 'center';
    btn_li.appendChild(createBtnFilelistInline('Neue SQL-Datei in diesem Ordner', 'var(--text-warning)', folder, 'fas fa-plus', on_addInFolderBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Ordner umbenennen', 'var(--text-warning)', folder, 'fas fa-edit', on_rnFolderBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Ordner löschen', 'var(--text-danger)', folder, 'fas fa-trash', on_delFolderBtn_click));
    return btn_li;
}

/**
 * Prepares the file list container and shows loading state
 * @returns {HTMLUListElement} File list container element
 */
function fileList_prepareOuterScope() {
    const ul = document.getElementById('file-list');
    if (ul) {
        ul.innerHTML = '<li style="padding:0px; color:var(--text-secondary);">Lade Dateien…</li>';
    }
    return ul;
}

/**
 * Fetches file list data from the server
 * @returns {Promise<{files: string[], folders: string[]}>} Filenames (Playground first) and folder names
 */
async function fileList_loadData() {
    const resp = await fetch('/api/sql/list');
    if (!resp.ok) {
        throw new Error('Could not load file list');
    }
    const data = await resp.json();
    let files = data.files || [];
    files.unshift('Playground');
    return { files: files, folders: data.folders || [] };
}

/**
 * Adds a file row to the list
 * @param {HTMLUListElement} ul - File list container
 * @param {string} f - Filename
 * @returns {HTMLLIElement} The new row
 */
function fileList_appendFile(ul, f) {
    const li = fileList_createListElement(f, fileList_splitName(f).label);
    if (f !== 'Playground') {
        li.appendChild(fileList_createBtns(f));
    }
    if (f.includes('/')) {
        li.style.paddingLeft = '28px';
    }
    ul.appendChild(li);
    return li;
}

/**
 * Adds a folder row and the rows of its files to the list
 * @param {HTMLUListElement} ul - File list container
 * @param {string} folder - Folder name
 */
function fileList_appendFolder(ul, folder) {
    const li = fileList_createListElement(folder, folder, true);
    li.appendChild(fileList_createFolderBtns(folder));
    ul.appendChild(li);
    for (const f of loadedFiles.filter((name) => name.startsWith(folder + '/'))) {
        fileList_appendFile(ul, f);
    }
}

/**
 * Loads and displays the file list in the explorer
 */
async function loadFileList() {
    const ul = fileList_prepareOuterScope();
    if (!ul) {
        throw new Error('Could not load file list');
    }
    try {
        const data = await fileList_loadData();
        loadedFiles = data.files;
        loadedFolders = data.folders;

        ul.innerHTML = '';
        let firstLi = null;
        for (const f of loadedFiles.filter((name) => !name.includes('/'))) {
            const li = fileList_appendFile(ul, f);
            firstLi ??= li;
        }
        for (const folder of loadedFolders) {
            fileList_appendFolder(ul, folder);
        }

        if (firstLi) {
            await loadFileIntoEditor(loadedFiles[0], firstLi);
        }
    } catch (err) {
        ul.innerHTML = '<li style="padding:0.8rem; color:var(--text-danger);">Fehler beim Laden der Dateien.</li>';
        console.error(err);
    }
}

/**
 * Saves a SQL file to the server
 * @param {string} filename - Name of the file to save
 * @param {string} content - SQL content to save
 * @param {boolean} force - Overwrite even if the file was changed by someone else
 * @returns {Promise<boolean>} True if save was successful
 */
async function saveFile(filename, content, force = false) {
    try {
        console.log("Saving file: " + filename);
        const isLoadedFile = filename === filenameOnLoad;
        const payload = { sql: content };
        if (isLoadedFile) payload.version = versionOnLoad;
        if (force) payload.force = true;

        const resp = await fetch(fileList_url(filename), {
            method: "POST",
            headers: fileList_headers(),
            body: JSON.stringify(payload)
        });

        if (resp.ok) {
            console.debug("File saved successfully: " + filename);
            if (isLoadedFile) {
                contentOnLoad = content;
                versionOnLoad = resp.headers.get('X-File-Version') || '';
            }
            showAlertDialog(`Datei "${filename}" erfolgreich gespeichert.`, "fas fa-check-circle", "var(--accent-success)");
            return true;
        } else if (resp.status === 409 && !force) {
            const overwrite = await globalThis.showConfirmDialog(
                "Die Datei wurde inzwischen von jemand anderem geändert. Trotzdem überschreiben?",
                "fas fa-exclamation-triangle",
                "var(--accent-danger)"
            );
            if (overwrite) return await saveFile(filename, content, true);
            return false;
        } else {
            console.error("Fehler beim Speichern der SQL Datei.", resp.status, resp.statusText);
            showAlertDialog("Fehler beim Speichern der SQL Datei.", "fas fa-exclamation-triangle", "var(--accent-danger)");
            return false;
        }
    } catch (err) {
        console.error('Error saving file:', err);
        showAlertDialog("Fehler beim Speichern der SQL Datei.", "fas fa-exclamation-triangle", "var(--accent-danger)");
        return false;
    }
}

/**
 * Saves the currently open file in the editor
 * @returns {Promise<boolean>} True if save was successful
 */
async function saveCurrentFile() {
    const editor = globalThis.sqlAceEditor;
    if (!editor) {
        console.error('Editor not initialized');
        return false;
    }
    const content = editor.getValue();
    if (!filenameOnLoad) {
        console.error('No file loaded to save');
        return false;
    }
    if (filenameOnLoad === 'Playground') {
        showAlertDialog("Der Playground kann nicht gespeichert werden. Bitte erstelle eine neue SQL-Datei über das '+'-Symbol im Dateiexplorer.", "fas fa-exclamation-triangle");
        return false;
    }

    console.log("Content to save: " + content);
    console.log("Filename to save: " + filenameOnLoad);
    return await saveFile(filenameOnLoad, content);
}

/**
 * Loads a file into the editor
 * @param {string} filename - Name of the file to load
 * @param {HTMLLIElement} liElement - List item element that was clicked
 */
async function loadFileIntoEditor(filename, liElement) {
    const requestId = ++loadRequestId;
    try {
        // restore editor height when opening a file (remove result view)
        if (typeof restoreEditorHeight === 'function') {
            restoreEditorHeight();
        }

        const editor = globalThis.sqlAceEditor;
        if (!editor) throw new Error('Editor not initialized');

        if (editor.getValue() !== contentOnLoad) {
            if (filenameOnLoad === 'Playground') {
                storePlayground(editor.getValue());
            }
            else {
                const confirmed = await globalThis.showConfirmDialog(
                    "Änderungen speichern? Wenn nicht gespeichert wird, gehen diese verloren.",
                    "fas fa-save"
                );
                if (requestId !== loadRequestId) return;
                if (confirmed) {
                    if (filenameOnLoad !== 'Playground') {
                        let success = await saveCurrentFile();
                        console.log("Save success: " + success);
                        if (requestId !== loadRequestId) return;
                        if (!success) {
                            showAlertDialog("Speichern der Datei fehlgeschlagen. Abbruch des Ladevorgangs.", "fas fa-exclamation-triangle");
                            return;
                        }
                    }
                }
            }
        }

        // highlight selection and show the buttons only for the selected item
        fileList_select(liElement);
        if (filename === 'Playground') {
            const savedContent = loadPlayground();
            if (savedContent) {
                editor.setValue(savedContent, -1);
                contentOnLoad = savedContent;
                filenameOnLoad = filename;
                return;
            }
            const content = '-- Ein Playground ist eine Code-Umgebung zum Ausprobieren von SQL-Abfragen.\n-- Was du machst, wird gelöscht, sobald du dich abmeldest oder den Browser schließt.\n\n-- Um deine SQL-Abfragen zu speichern, erstelle eine neue SQL-Datei über das\n-- "+"-Symbol oben links im Dateiexplorer.\n\n\n';
            editor.setValue(content, -1);
            contentOnLoad = content;
            filenameOnLoad = filename;
            return;
        }
        else {
            const resp = await fetch(fileList_url(filename));
            if (!resp.ok) throw new Error('Could not load file content');
            const content = await resp.text();
            if (requestId !== loadRequestId) return;
            editor.setValue(content, -1);
            contentOnLoad = content;
            versionOnLoad = resp.headers.get('X-File-Version') || '';
            filenameOnLoad = filename;
        }
    } catch (err) {
        console.error(err);
        showAlertDialog('Fehler beim Laden der Datei. Siehe Konsole.', "fas fa-exclamation-triangle");
    }
}

/**
 * Shows dialog to create a new SQL file
 * @param {string} sql - Initial SQL content for the new file
 * @param {string} folder - Folder for the new file ('' = no folder)
 * @returns {Promise<boolean>} True if file was created successfully
 */
async function addSQLFileDialog(sql = '', folder = '') {
    let filename = await globalThis.showInputDialog(folder ? `Name der neuen SQL-Datei im Ordner "${folder}"` : 'Name der neuen SQL-Datei', '', 'fas fa-plus');
    if (!filename) return false;
    if (!filename.toLowerCase().endsWith('.sql')) filename += '.sql';
    if (folder) filename = `${folder}/${filename}`;
    let ret = false
    try {
        const resp = await fetch(fileList_url(filename), {
            method: "PUT",
            headers: fileList_headers(),
            body: JSON.stringify({ sql: sql })
        });

        if (resp.ok) {
            console.debug("File created successfully: " + filename);
            ret = true;
        } else if (resp.status === 409) {
            showAlertDialog(`Eine Datei "${filename}" gibt es schon.`, "fas fa-exclamation-triangle");
        } else if (resp.status === 400) {
            await showAlertDialog("Ungültiger Name.", "fas fa-exclamation-triangle");
        } else {
            console.error("Fehler beim Erstellen der SQL Datei.", resp.status, resp.statusText);
            showAlertDialog("Fehler beim Erstellen der SQL Datei.", "fas fa-exclamation-triangle");
        }
    } catch (err) {
        console.error('Error creating file:', err);
        showAlertDialog("Fehler beim Erstellen der SQL Datei.", "fas fa-exclamation-triangle");
    }
    await loadFileList();
    return ret;
}

/**
 * Shows dialog to create a new folder
 * @returns {Promise<boolean>} True if the folder was created successfully
 */
async function addFolderDialog() {
    const name = await globalThis.showInputDialog('Name des neuen Ordners', '', 'fas fa-folder-plus');
    if (!name) return false;
    const ret = await fileList_folderRequest('PUT', { name: name }, name);
    await loadFileList();
    return ret;
}

// Expose API for use in other modules
globalThis.loadFileList = loadFileList;
globalThis.loadFileIntoEditor = loadFileIntoEditor;
globalThis.saveFile = saveFile;
globalThis.storePlayground = storePlayground;
globalThis.getContentOnLoad = () => contentOnLoad;
globalThis.getFilenameOnLoad = () => filenameOnLoad;
globalThis.saveCurrentFile = saveCurrentFile;
globalThis.addSQLFileDialog = addSQLFileDialog;
globalThis.addFolderDialog = addFolderDialog;

// Export for module usage
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        loadFileList,
        loadFileIntoEditor,
        saveFile,
        saveCurrentFile,
        addSQLFileDialog,
        addFolderDialog,
        deleteFile,
        filenameOnLoad,
        contentOnLoad
    };
}
