// File list management for SQL IDE
// Handles file explorer, file operations (create, delete, rename), and file loading

let filenameOnLoad = "";
let contentOnLoad = "";
let versionOnLoad = "";
let loadRequestId = 0; // a response for an older click must not overwrite what a newer click loaded
let loadedFiles = []; // filenames of the last loaded file list (needed to count the files of a folder)
let loadedFolders = []; // folder names of the last loaded file list (offered when moving a file)
let loadedWebsites = []; // websites of the project: [{name, files}], listed in their own section
let loadedFrontend = []; // all website files as "<website>/<path>" (the API path)
let frontendAvailable = false; // true once the website list was loaded (the section is hidden otherwise)
let openFileIsFrontend = false; // kind of the open file, fixed when it is opened (a failing list reload must not change it)
const FRONTEND_EXTENSIONS = ['html', 'css', 'js', 'json', 'txt'];
const FRONTEND_TITLE = 'Frontend (Website)';
const FOLDER_TEXTS = {
    url: '/api/sql/folder',
    error: "Fehler beim Bearbeiten des Ordners.",
    exists: (name) => `Einen Ordner "${name}" gibt es schon.`,
    invalid: "Ungültiger Ordnername."
};
const WEBSITE_TEXTS = {
    url: '/api/website/site',
    error: "Fehler beim Bearbeiten der Website.",
    exists: (name) => `Eine Website "${name}" gibt es schon.`,
    invalid: "Ungültiger Name der Website."
};

/**
 * @param {string} f - Filename
 * @returns {boolean} True if the file belongs to the project website of a website and not to the SQL files
 */
function fileList_isFrontend(f) {
    if (f === filenameOnLoad) return openFileIsFrontend;
    return loadedFrontend.includes(f);
}

/**
 * Builds the API url of a file. A name like "Ordner/Name" keeps its '/'
 * @param {string} f - SQL filename (with or without .sql) or website file as "<website>/<path>"
 * @returns {string} API url
 */
function fileList_url(f) {
    if (fileList_isFrontend(f)) return `/api/website/${fileList_encodePath(f)}`;
    return `/api/sql/${fileList_encodePath(f.replace(/\.sql$/i, ''))}.sql`;
}

/**
 * @param {string} path - Path with '/' as separator
 * @returns {string} Path with every segment URL-encoded
 */
function fileList_encodePath(path) {
    return path.split('/').map(encodeURIComponent).join('/');
}

/**
 * @param {string} f - Filename
 * @returns {string} Name of the kind of file for messages
 */
function fileList_kindName(f) {
    return fileList_isFrontend(f) ? 'Datei' : 'SQL Datei';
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
 * Remembers the open file and shows its name in the toolbar
 * @param {string} name - Filename ('' if no file is open)
 */
function fileList_setFilename(name) {
    openFileIsFrontend = loadedFrontend.includes(name);
    filenameOnLoad = name;
    const label = document.getElementById('current-file-name');
    if (label) label.textContent = name;
    globalThis.applyEditorMode?.(name, openFileIsFrontend);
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
    fileList_setFilename('');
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
    const copyHint = fileList_isFrontend(f) ? '' : ` Eine Kopie bleibt als "${f}_deleted" erhalten (im ZIP-Export enthalten).`;
    const ok = await globalThis.showConfirmDialog(
        `Datei "${f}" wirklich löschen?${copyHint}`,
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
        fileList_setFilename(newName);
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
        fileList_setFilename(newName);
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
            await showAlertDialog(`Fehler beim Löschen der ${fileList_kindName(f)}.`, "fas fa-exclamation-triangle", "var(--accent-danger)");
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
 * @param {string} icon - Font Awesome icon class of a folder row
 * @returns {HTMLLIElement} List item element
 */
function fileList_createListElement(f, label = f, isFolder = false, icon = 'fas fa-folder') {
    const li = document.createElement('li');
    li.className = 'file-item';
    li.title = label;
    const nameSpan = document.createElement('span');
    nameSpan.textContent = label;
    nameSpan.className = 'file-item-name';
    if (isFolder) {
        nameSpan.innerHTML = `<i class="${icon}" aria-hidden="true"></i> `;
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
    btn_li.className = 'file-item-buttons';

    // frontend files can only be deleted (no rename, no folders for moving)
    if (!fileList_isFrontend(f)) {
        btn_li.appendChild(createRnBtn(f));
        btn_li.appendChild(createMvBtn(f));
    }
    btn_li.appendChild(createDelBtn(f));
    return btn_li;
}

/**
 * Highlights a list item and shows only its buttons
 * @param {HTMLLIElement} liElement - List item to select
 */
function fileList_select(liElement) {
    // hide all buttons on all list items
    for (const el of document.querySelectorAll('#file-list li')) {
        el.classList.remove('file-item-active');
        const buttons = el.querySelectorAll('button');
        for (const b of buttons) {
            b.style.display = 'none';
        }
    }
    // show all buttons for the selected list item
    if (liElement) {
        liElement.classList.add('file-item-active');
        const buttons = liElement.querySelectorAll('button');
        for (const b of buttons) {
            b.style.display = 'inline-block';
        }
    }
}

/**
 * Sends a request for a folder or a website and tells the user if it failed
 * @param {string} method - PUT (create), POST (rename) or DELETE
 * @param {Object} body - Request body, e.g. {name} or {old, new}
 * @param {string} name - Name for the error message
 * @param {Object} texts - FOLDER_TEXTS or WEBSITE_TEXTS
 * @returns {Promise<boolean>} True if the request was successful
 */
async function fileList_folderRequest(method, body, name, texts = FOLDER_TEXTS) {
    let message = texts.error;
    try {
        const resp = await fetch(texts.url, {
            method: method,
            headers: fileList_headers(),
            body: JSON.stringify(body)
        });
        if (resp.ok) return true;
        if (resp.status === 409) message = texts.exists(name);
        if (resp.status === 400) message = texts.invalid;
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
            fileList_setFilename(newName + filenameOnLoad.slice(folder.length));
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
    btn_li.className = 'file-item-buttons';
    btn_li.appendChild(createBtnFilelistInline('Neue SQL-Datei in diesem Ordner', 'var(--text-warning)', folder, 'fas fa-plus', on_addInFolderBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Ordner umbenennen', 'var(--text-warning)', folder, 'fas fa-edit', on_rnFolderBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Ordner löschen', 'var(--text-danger)', folder, 'fas fa-trash', on_delFolderBtn_click));
    return btn_li;
}

/**
 * Handles the "new file in website" button click event
 * @param {Event} e - Click event
 * @param {string} site - Website name
 */
async function on_addInWebsiteBtn_click(e, site) {
    e.stopPropagation();
    await addWebsiteFileDialog(site);
}

/**
 * Handles the website rename button click event
 * @param {Event} e - Click event
 * @param {string} site - Website name
 */
async function on_rnWebsiteBtn_click(e, site) {
    e.stopPropagation();
    const newName = await globalThis.showInputDialog(`Neuer Name für die Website "${site}"`, site);
    if (!newName || newName === site) return;
    if (!await fileList_folderRequest('POST', { old: site, new: newName }, newName, WEBSITE_TEXTS)) return;
    if (filenameOnLoad.startsWith(site + '/')) {
        const renamed = newName + filenameOnLoad.slice(site.length);
        loadedFrontend = loadedFrontend.map((f) => f === filenameOnLoad ? renamed : f);
        fileList_setFilename(renamed);
    }
    await loadFileList();
}

/**
 * Handles the website delete button click event
 * @param {Event} e - Click event
 * @param {string} site - Website name
 */
async function on_delWebsiteBtn_click(e, site) {
    e.stopPropagation();
    const count = loadedFrontend.filter((f) => f.startsWith(site + '/')).length;
    const ok = await globalThis.showConfirmDialog(
        `Website "${site}" und alle ${count} Dateien darin wirklich löschen? Eine Kopie bleibt als "${site}_deleted" erhalten (im ZIP-Export enthalten).`,
        "fas fa-trash",
        "var(--accent-danger)"
    );
    if (!ok || !await fileList_folderRequest('DELETE', { name: site }, site, WEBSITE_TEXTS)) return;
    if (filenameOnLoad.startsWith(site + '/')) fileList_clearEditor();
    await loadFileList();
}

/**
 * Handles the "open website" button click event
 * @param {Event} e - Click event
 * @param {string} site - Website name
 */
function on_openWebsiteBtn_click(e, site) {
    e.stopPropagation();
    globalThis.open(`/website/${encodeURIComponent(site)}/`, '_blank', 'noopener');
}

/**
 * Creates button container with open, new file, rename and delete buttons for a website
 * @param {string} site - Website name
 * @returns {HTMLDivElement} Button container
 */
function fileList_createWebsiteBtns(site) {
    const btn_li = document.createElement('div');
    btn_li.className = 'file-item-buttons';
    btn_li.appendChild(createBtnFilelistInline('Website öffnen', 'var(--text-warning)', site, 'fas fa-globe', on_openWebsiteBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Neue Datei in dieser Website', 'var(--text-warning)', site, 'fas fa-plus', on_addInWebsiteBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Website umbenennen', 'var(--text-warning)', site, 'fas fa-edit', on_rnWebsiteBtn_click));
    btn_li.appendChild(createBtnFilelistInline('Website löschen', 'var(--text-danger)', site, 'fas fa-trash', on_delWebsiteBtn_click));
    return btn_li;
}

/**
 * Prepares the file list container and shows loading state
 * @returns {HTMLUListElement} File list container element
 */
function fileList_prepareOuterScope() {
    const ul = document.getElementById('file-list');
    if (ul) {
        ul.innerHTML = '<li class="sql-file-list-info">Lade Dateien…</li>';
    }
    return ul;
}

/**
 * Fetches the websites of the project. Without access (or without the API) the section stays hidden.
 * @returns {Promise<Object[]|null>} Websites [{name, files}], null if they are not available
 */
async function fileList_loadFrontend() {
    try {
        const resp = await fetch('/api/website/list');
        if (!resp.ok) return null;
        return (await resp.json()).websites || [];
    } catch (err) {
        console.warn('Website list not available', err);
        return null;
    }
}

/**
 * Fetches file list data from the server
 * @returns {Promise<{files: string[], folders: string[], frontend: Object[]|null}>} Filenames (Playground first), folder names and websites
 */
async function fileList_loadData() {
    const resp = await fetch('/api/sql/list');
    if (!resp.ok) {
        throw new Error('Could not load file list');
    }
    const data = await resp.json();
    let files = data.files || [];
    files.unshift('Playground');
    return { files: files, folders: data.folders || [], frontend: await fileList_loadFrontend() };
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
        li.classList.add('file-item-nested');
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
 * Adds a website row and the rows of its files to the list
 * @param {HTMLUListElement} ul - File list container
 * @param {{name: string, files: string[]}} site - Website
 */
function fileList_appendWebsite(ul, site) {
    const li = fileList_createListElement(site.name, site.name, true, 'fas fa-globe');
    li.classList.add('file-item-nested');
    li.appendChild(fileList_createWebsiteBtns(site.name));
    ul.appendChild(li);
    for (const path of site.files) {
        const row = fileList_createListElement(`${site.name}/${path}`, path);
        row.classList.add('file-item-nested-2');
        row.appendChild(fileList_createBtns(`${site.name}/${path}`));
        ul.appendChild(row);
    }
}

/**
 * Adds the section "Frontend (Website)" with its websites to the list
 * @param {HTMLUListElement} ul - File list container
 */
function fileList_appendFrontend(ul) {
    const li = fileList_createListElement(FRONTEND_TITLE, FRONTEND_TITLE, true, 'fas fa-globe');
    const btns = document.createElement('div');
    btns.className = 'file-item-buttons';
    btns.appendChild(createBtnFilelistInline('Neue Website', 'var(--text-warning)', FRONTEND_TITLE, 'fas fa-plus', on_addFrontendBtn_click));
    li.appendChild(btns);
    ul.appendChild(li);
    for (const site of loadedWebsites) {
        fileList_appendWebsite(ul, site);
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
        if (data.frontend !== null) {
            loadedWebsites = data.frontend; // a failing reload keeps the last list
            loadedFrontend = loadedWebsites.flatMap((site) => site.files.map((path) => `${site.name}/${path}`));
            frontendAvailable = true;
        }
        document.getElementById('open-website-btn')?.toggleAttribute('hidden', !frontendAvailable);

        ul.innerHTML = '';
        let firstLi = null;
        for (const f of loadedFiles.filter((name) => !name.includes('/'))) {
            const li = fileList_appendFile(ul, f);
            firstLi ??= li;
        }
        for (const folder of loadedFolders) {
            fileList_appendFolder(ul, folder);
        }
        if (frontendAvailable) fileList_appendFrontend(ul);

        if (firstLi) {
            await loadFileIntoEditor(loadedFiles[0], firstLi);
        }
    } catch (err) {
        ul.innerHTML = '<li class="sql-file-list-error">Fehler beim Laden der Dateien.</li>';
        console.error(err);
    }
}

/**
 * Saves a SQL file or a frontend file to the server
 * @param {string} filename - Name of the file to save
 * @param {string} content - Content to save
 * @param {boolean} force - Overwrite even if the file was changed by someone else
 * @returns {Promise<boolean>} True if save was successful
 */
async function saveFile(filename, content, force = false) {
    try {
        console.log("Saving file: " + filename);
        const isLoadedFile = filename === filenameOnLoad;
        const payload = fileList_isFrontend(filename) ? { content: content } : { sql: content };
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
            console.error("Fehler beim Speichern der Datei.", resp.status, resp.statusText);
            await showAlertDialog(`Fehler beim Speichern der ${fileList_kindName(filename)}.`, "fas fa-exclamation-triangle", "var(--accent-danger)");
            return false;
        }
    } catch (err) {
        console.error('Error saving file:', err);
        await showAlertDialog(`Fehler beim Speichern der ${fileList_kindName(filename)}.`, "fas fa-exclamation-triangle", "var(--accent-danger)");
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
                fileList_setFilename(filename);
                return;
            }
            const content = '-- Ein Playground ist eine Code-Umgebung zum Ausprobieren von SQL-Abfragen.\n-- Was du machst, wird gelöscht, sobald du dich abmeldest oder den Browser schließt.\n\n-- Um deine SQL-Abfragen zu speichern, erstelle eine neue SQL-Datei über das\n-- "+"-Symbol oben links im Dateiexplorer.\n\n\n';
            editor.setValue(content, -1);
            contentOnLoad = content;
            fileList_setFilename(filename);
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
            fileList_setFilename(filename);
        }
    } catch (err) {
        console.error(err);
        showAlertDialog('Fehler beim Laden der Datei. Siehe Konsole.', "fas fa-exclamation-triangle");
    }
}

/**
 * Creates a new file on the server and reloads the file list
 * @param {string} filename - Name of the new file
 * @param {Object} payload - Request body, e.g. {sql} or {content}
 * @param {string} kindName - Kind of file for the error messages
 * @param {string} url - API url of the new file
 * @returns {Promise<boolean>} True if file was created successfully
 */
async function fileList_createFile(filename, payload, kindName, url = fileList_url(filename)) {
    let ret = false
    try {
        const resp = await fetch(url, {
            method: "PUT",
            headers: fileList_headers(),
            body: JSON.stringify(payload)
        });

        if (resp.ok) {
            console.debug("File created successfully: " + filename);
            ret = true;
        } else if (resp.status === 409) {
            showAlertDialog(`Eine Datei "${filename}" gibt es schon.`, "fas fa-exclamation-triangle");
        } else if (resp.status === 400) {
            await showAlertDialog("Ungültiger Name.", "fas fa-exclamation-triangle");
        } else {
            console.error("Fehler beim Erstellen der Datei.", resp.status, resp.statusText);
            await showAlertDialog(`Fehler beim Erstellen der ${kindName}.`, "fas fa-exclamation-triangle");
        }
    } catch (err) {
        console.error('Error creating file:', err);
        await showAlertDialog(`Fehler beim Erstellen der ${kindName}.`, "fas fa-exclamation-triangle");
    }
    await loadFileList();
    return ret;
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
    return await fileList_createFile(filename, { sql: sql }, 'SQL Datei');
}

/**
 * Shows dialog to create a new, empty file in a website. Without an extension ".html" is added.
 * @param {string} site - Website name
 * @returns {Promise<boolean>} True if file was created successfully
 */
async function addWebsiteFileDialog(site) {
    let filename = await globalThis.showInputDialog(`Name der neuen Datei in "${site}" (z.B. index.html, css/style.css)`, '', 'fas fa-plus');
    if (!filename) return false;
    const extension = /\.([^./]+)$/.exec(filename)?.[1].toLowerCase();
    if (!extension) {
        filename += '.html';
    } else if (!FRONTEND_EXTENSIONS.includes(extension)) {
        await showAlertDialog(`Ungültige Dateiendung. Erlaubt sind: ${FRONTEND_EXTENSIONS.map((e) => '.' + e).join(', ')}`, "fas fa-exclamation-triangle");
        return false;
    }
    const path = `${site}/${filename}`;
    return await fileList_createFile(path, { content: '' }, 'Datei', `/api/website/${fileList_encodePath(path)}`);
}

/**
 * Shows dialog to create a new website (the server creates a starter index.html)
 * @returns {Promise<boolean>} True if the website was created successfully
 */
async function addWebsiteDialog() {
    const name = await globalThis.showInputDialog('Name der neuen Website', '', 'fas fa-globe');
    if (!name) return false;
    const ret = await fileList_folderRequest('PUT', { name: name }, name, WEBSITE_TEXTS);
    await loadFileList();
    return ret;
}

/**
 * Handles the "new website" button click event
 * @param {Event} e - Click event
 */
async function on_addFrontendBtn_click(e) {
    e.stopPropagation();
    await addWebsiteDialog();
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
globalThis.addWebsiteDialog = addWebsiteDialog;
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
