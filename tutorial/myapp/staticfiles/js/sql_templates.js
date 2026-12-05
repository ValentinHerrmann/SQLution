// SQL templates ("Vorlagen"): generates SELECT/INSERT/UPDATE/DELETE boilerplate for a table and inserts it into the editor.
// Placeholders: {Name} = text input, {Name}[SELECT ...] = dropdown (first column of the chosen row is the value)

const PK_LABEL = 'Datensatz';
const EXAMPLE_TEXT = "'Text'";
const EXAMPLE_NUMBER = '0';
const EXAMPLE_KEY = '1';
const LABEL_PLAIN = 'Einfach';
const LABEL_TEXT = 'Texteingabe';
const LABEL_DROPDOWN = 'Dropdown';
const LABEL_COMBINED = 'Kombiniert';
const LIST_SEPARATOR = ',\n    ';

function sqlIdentifier(name) {
    return /^\w+$/.test(name) ? name : `"${name.replaceAll('"', '""')}"`;
}

function placeholderLabel(name) {
    const clean = name.replaceAll(/[{}[\]]/g, '');
    return clean.charAt(0).toUpperCase() + clean.slice(1);
}

function findTable(schema, name) {
    return schema.find(table => table.name === name);
}

function firstTextColumn(table, excludeName) {
    return table.columns.find(col => !col.numeric && col.name !== excludeName);
}

// SELECT for the dropdown: referenced table for foreign keys, otherwise the distinct values of the column
function dropdownSql(col, table, schema) {
    if (!col.fk) {
        return `SELECT DISTINCT ${sqlIdentifier(col.name)} FROM ${sqlIdentifier(table.name)}`;
    }
    const target = findTable(schema, col.fk.table);
    const columns = [col.fk.column];
    const textCol = target && firstTextColumn(target, col.fk.column);
    if (textCol) columns.push(textCol.name);
    return `SELECT ${columns.map(sqlIdentifier).join(', ')} FROM ${sqlIdentifier(col.fk.table)}`;
}

// SELECT for choosing a record by its primary key: key plus the first text column to recognize it
function recordSql(table, key) {
    const textCol = firstTextColumn(table, key.name);
    const columns = textCol ? [key, textCol] : [key];
    return `SELECT ${columns.map(col => sqlIdentifier(col.name)).join(', ')} FROM ${sqlIdentifier(table.name)}`;
}

function quoteValue(col, value) {
    return col.numeric ? value : `'${value}'`;
}

function exampleValue(col) {
    if (col.numeric) return col.pk ? EXAMPLE_KEY : EXAMPLE_NUMBER;
    return EXAMPLE_TEXT;
}

function textValue(col) {
    return quoteValue(col, `{${placeholderLabel(col.name)}}`);
}

function dropdownValue(col, table, schema, label = placeholderLabel(col.name), sql = dropdownSql(col, table, schema)) {
    return quoteValue(col, `{${label}}[${sql}]`);
}

// value of a column for the mode 'example', 'text', 'dropdown' or 'combined' (foreign keys as dropdown, others as text input)
function valueFor(mode, col, table, schema) {
    if (mode === 'text') return textValue(col);
    if (mode === 'dropdown' || (mode === 'combined' && col.fk)) return dropdownValue(col, table, schema);
    if (mode === 'combined') return textValue(col);
    return exampleValue(col);
}

function keyColumns(table) {
    const keys = table.columns.filter(col => col.pk);
    return keys.length > 0 ? keys : [table.columns[0]];
}

// WHERE on the primary key; mode 'example', 'text' or 'dropdown' (one dropdown listing the records for a single key)
function whereClause(mode, table, schema) {
    const keys = keyColumns(table);
    const conditions = keys.map(key => {
        if (mode === 'dropdown' && keys.length === 1) {
            return `${sqlIdentifier(key.name)} = ${dropdownValue(key, table, schema, PK_LABEL, recordSql(table, key))}`;
        }
        return `${sqlIdentifier(key.name)} = ${valueFor(mode, key, table, schema)}`;
    });
    return `WHERE ${conditions.join('\n  AND ')}`;
}

function filterColumns(table) {
    const plain = table.columns.filter(col => !col.pk);
    const text = plain.find(col => !col.fk && !col.numeric) || plain.find(col => !col.fk) || plain[0] || table.columns[0];
    const dropdown = plain.find(col => col.fk) || table.columns.find(col => col !== text) || text;
    return { text, dropdown };
}

function selectTemplate(table, schema, whereColumns, modes) {
    const columns = table.columns.map(col => sqlIdentifier(col.name)).join(', ');
    const conditions = whereColumns.map((col, i) => `${sqlIdentifier(col.name)} = ${valueFor(modes[i], col, table, schema)}`);
    const where = conditions.length > 0 ? `\nWHERE ${conditions.join('\n  AND ')}` : '';
    return `SELECT ${columns}\nFROM ${sqlIdentifier(table.name)}${where};`;
}

function selectTemplates(table, schema) {
    const { text, dropdown } = filterColumns(table);
    const items = [
        { label: LABEL_PLAIN, sql: selectTemplate(table, schema, [], []) },
        { label: LABEL_TEXT, sql: selectTemplate(table, schema, [text], ['text']) },
        { label: LABEL_DROPDOWN, sql: selectTemplate(table, schema, [dropdown], ['dropdown']) },
    ];
    if (text !== dropdown) {
        items.push({ label: LABEL_COMBINED, sql: selectTemplate(table, schema, [text, dropdown], ['text', 'dropdown']) });
    }
    return items;
}

function insertTemplate(table, schema, mode) {
    const columns = table.columns.filter(col => !col.auto);
    const names = columns.map(col => sqlIdentifier(col.name)).join(', ');
    const values = columns.map(col => valueFor(mode, col, table, schema)).join(', ');
    return `INSERT INTO ${sqlIdentifier(table.name)} (${names})\nVALUES (${values});`;
}

function insertTemplates(table, schema) {
    if (table.columns.every(col => col.auto)) return [];
    const items = [
        { label: LABEL_PLAIN, sql: insertTemplate(table, schema, 'example') },
        { label: LABEL_TEXT, sql: insertTemplate(table, schema, 'text') },
    ];
    if (table.columns.some(col => col.fk && !col.auto)) {
        items.push({ label: LABEL_COMBINED, sql: insertTemplate(table, schema, 'combined') });
    }
    return items;
}

// UPDATE always filters on the primary key, so the whole table is never changed by accident
function updateTemplate(table, schema, setMode, whereMode) {
    const keys = keyColumns(table);
    const columns = table.columns.filter(col => !keys.includes(col));
    const assignments = columns.map(col => `${sqlIdentifier(col.name)} = ${valueFor(setMode, col, table, schema)}`);
    return `UPDATE ${sqlIdentifier(table.name)}\nSET ${assignments.join(LIST_SEPARATOR)}\n${whereClause(whereMode, table, schema)};`;
}

function updateTemplates(table, schema) {
    if (table.columns.every(col => keyColumns(table).includes(col))) return [];
    return [
        { label: LABEL_PLAIN, sql: updateTemplate(table, schema, 'example', 'example') },
        { label: LABEL_TEXT, sql: updateTemplate(table, schema, 'text', 'text') },
        { label: LABEL_DROPDOWN, sql: updateTemplate(table, schema, 'example', 'dropdown') },
        { label: LABEL_COMBINED, sql: updateTemplate(table, schema, 'combined', 'dropdown') },
    ];
}

function deleteTemplates(table, schema) {
    const deleteSql = mode => `DELETE FROM ${sqlIdentifier(table.name)}\n${whereClause(mode, table, schema)};`;
    return [
        { label: LABEL_PLAIN, sql: deleteSql('example') },
        { label: LABEL_TEXT, sql: deleteSql('text') },
        { label: LABEL_DROPDOWN, sql: deleteSql('dropdown') },
    ];
}

function buildGroups(table, schema) {
    return [
        { kind: 'SELECT', items: selectTemplates(table, schema) },
        { kind: 'INSERT', items: insertTemplates(table, schema) },
        { kind: 'UPDATE', items: updateTemplates(table, schema) },
        { kind: 'DELETE', items: deleteTemplates(table, schema) },
    ].filter(group => group.items.length > 0);
}

// Inserts the template on its own lines at the cursor and keeps the editor focused (undo with Ctrl+Z)
function insertTemplateIntoEditor(sql) {
    const editor = globalThis.sqlAceEditor;
    if (!editor) return;
    const line = editor.session.getLine(editor.getCursorPosition().row);
    if (line.trim() === '') {
        editor.insert(`${sql}\n`);
    } else {
        editor.navigateLineEnd();
        editor.insert(`\n${sql}\n`);
    }
    editor.focus();
}

function createTemplateButton(item) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-primary btn-sm';
    button.style.margin = '1px 2px';
    button.textContent = item.label;
    button.title = item.sql;
    button.addEventListener('click', () => insertTemplateIntoEditor(item.sql));
    return button;
}

function createGroupRow(group) {
    const row = document.createElement('div');
    const kind = document.createElement('b');
    kind.style.display = 'inline-block';
    kind.style.width = '5.5em';
    kind.textContent = group.kind;
    row.append(kind, ...group.items.map(createTemplateButton));
    return row;
}

function renderTemplateButtons(schema) {
    const select = document.getElementById('vorlagen-table');
    const table = findTable(schema, select.value);
    const container = document.getElementById('vorlagen-buttons');
    container.replaceChildren(...buildGroups(table, schema).map(createGroupRow));
}

function initTemplates() {
    const select = document.getElementById('vorlagen-table');
    const data = document.getElementById('vorlagen-schema');
    if (!select || !data) return;
    const schema = JSON.parse(data.textContent);
    select.replaceChildren(...schema.map(table => new Option(table.name, table.name)));
    select.addEventListener('change', () => renderTemplateButtons(schema));
    renderTemplateButtons(schema);
}

document.addEventListener('DOMContentLoaded', initTemplates);
