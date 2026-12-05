// SQL templates ("Vorlagen"): the buttons are rendered by the server (utils/sql_templates.py).
// Here: show the buttons of the chosen table and insert a template into the editor (undo with Ctrl+Z).
document.addEventListener('DOMContentLoaded', () => {
    const select = document.getElementById('vorlagen-table');
    if (!select) return;
    select.addEventListener('change', () => {
        for (const box of document.querySelectorAll('[data-vorlagen-table]')) box.hidden = box.dataset.vorlagenTable !== select.value;
    });
    document.getElementById('vorlagen-buttons').addEventListener('click', event => {
        const sql = event.target.closest('button[data-sql]')?.dataset.sql;
        const editor = globalThis.sqlAceEditor;
        if (!sql || !editor) return;
        if (editor.session.getLine(editor.getCursorPosition().row).trim() === '') {
            editor.insert(`${sql}\n`);
        } else {
            editor.navigateLineEnd();
            editor.insert(`\n${sql}\n`);
        }
        editor.focus();
    });
});
