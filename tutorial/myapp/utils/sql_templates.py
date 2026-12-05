"""SQL templates ("Vorlagen") for the SQL IDE: SELECT/INSERT/UPDATE/DELETE boilerplate for each table.

Placeholders: {Name} = text input, {Name}[SELECT ...] = dropdown (first column of the chosen row is the value).
The schema comes from sqlite_connector.get_template_schema.
"""

import re

PK_LABEL = 'Datensatz'
EXAMPLE_TEXT = "'Text'"
EXAMPLE_NUMBER = '0'
EXAMPLE_KEY = '1'
LABEL_PLAIN = 'Einfach'
LABEL_TEXT = 'Texteingabe'
LABEL_DROPDOWN = 'Dropdown'
LABEL_COMBINED = 'Kombiniert'
LIST_SEPARATOR = ',\n    '
AND_SEPARATOR = '\n  AND '
MODE_EXAMPLE = 'example'
MODE_TEXT = 'text'
MODE_DROPDOWN = 'dropdown'
MODE_COMBINED = 'combined'


def sql_identifier(name: str) -> str:
    if re.fullmatch(r'\w+', name, re.ASCII):
        return name
    return '"' + name.replace('"', '""') + '"'


def placeholder_label(name: str) -> str:
    clean = re.sub(r'[{}\[\]]', '', name)
    return clean[:1].upper() + clean[1:]


def find_table(schema: list, name: str):
    return next((table for table in schema if table['name'] == name), None)


def first_text_column(table: dict, exclude_name: str):
    return next((col for col in table['columns'] if not col['numeric'] and col['name'] != exclude_name), None)


def dropdown_sql(col: dict, table: dict, schema: list) -> str:
    """SELECT for the dropdown: referenced table for foreign keys, otherwise the distinct values of the column."""
    if not col['fk']:
        return f"SELECT DISTINCT {sql_identifier(col['name'])} FROM {sql_identifier(table['name'])}"
    target = find_table(schema, col['fk']['table'])
    columns = [col['fk']['column']]
    text_col = first_text_column(target, col['fk']['column']) if target else None
    if text_col:
        columns.append(text_col['name'])
    return f"SELECT {', '.join(sql_identifier(name) for name in columns)} FROM {sql_identifier(col['fk']['table'])}"


def record_sql(table: dict, key: dict) -> str:
    """SELECT for choosing a record by its primary key: key plus the first text column to recognize it."""
    text_col = first_text_column(table, key['name'])
    columns = [key, text_col] if text_col else [key]
    return f"SELECT {', '.join(sql_identifier(col['name']) for col in columns)} FROM {sql_identifier(table['name'])}"


def quote_value(col: dict, value: str) -> str:
    return value if col['numeric'] else f"'{value}'"


def example_value(col: dict) -> str:
    if col['numeric']:
        return EXAMPLE_KEY if col['pk'] else EXAMPLE_NUMBER
    return EXAMPLE_TEXT


def text_value(col: dict) -> str:
    return quote_value(col, '{' + placeholder_label(col['name']) + '}')


def dropdown_value(col: dict, table: dict, schema: list, label: str = None, sql: str = None) -> str:
    label = placeholder_label(col['name']) if label is None else label
    sql = dropdown_sql(col, table, schema) if sql is None else sql
    return quote_value(col, '{' + label + '}[' + sql + ']')


def value_for(mode: str, col: dict, table: dict, schema: list) -> str:
    """Value of a column for the mode 'example', 'text', 'dropdown' or 'combined' (foreign keys as dropdown, others as text input)."""
    if mode == MODE_TEXT:
        return text_value(col)
    if mode == MODE_DROPDOWN or (mode == MODE_COMBINED and col['fk']):
        return dropdown_value(col, table, schema)
    if mode == MODE_COMBINED:
        return text_value(col)
    return example_value(col)


def key_columns(table: dict) -> list:
    keys = [col for col in table['columns'] if col['pk']]
    return keys if keys else [table['columns'][0]]


def where_clause(mode: str, table: dict, schema: list) -> str:
    """WHERE on the primary key; mode 'example', 'text' or 'dropdown' (one dropdown listing the records for a single key)."""
    keys = key_columns(table)
    conditions = []
    for key in keys:
        if mode == MODE_DROPDOWN and len(keys) == 1:
            value = dropdown_value(key, table, schema, PK_LABEL, record_sql(table, key))
        else:
            value = value_for(mode, key, table, schema)
        conditions.append(f"{sql_identifier(key['name'])} = {value}")
    return 'WHERE ' + AND_SEPARATOR.join(conditions)


def filter_columns(table: dict) -> tuple:
    """Columns used for the WHERE variants of SELECT: (text column, dropdown column)."""
    columns = table['columns']
    plain = [col for col in columns if not col['pk']]
    text = (next((col for col in plain if not col['fk'] and not col['numeric']), None)
            or next((col for col in plain if not col['fk']), None)
            or (plain[0] if plain else columns[0]))
    dropdown = (next((col for col in plain if col['fk']), None)
                or next((col for col in columns if col is not text), None)
                or text)
    return text, dropdown


def select_template(table: dict, schema: list, where_columns: list, modes: list) -> str:
    columns = ', '.join(sql_identifier(col['name']) for col in table['columns'])
    conditions = [f"{sql_identifier(col['name'])} = {value_for(mode, col, table, schema)}" for col, mode in zip(where_columns, modes)]
    where = '\nWHERE ' + AND_SEPARATOR.join(conditions) if conditions else ''
    return f"SELECT {columns}\nFROM {sql_identifier(table['name'])}{where};"


def button(label: str, sql: str) -> dict:
    return {'label': label, 'sql': sql}


def select_templates(table: dict, schema: list) -> list:
    text, dropdown = filter_columns(table)
    items = [
        button(LABEL_PLAIN, select_template(table, schema, [], [])),
        button(LABEL_TEXT, select_template(table, schema, [text], [MODE_TEXT])),
        button(LABEL_DROPDOWN, select_template(table, schema, [dropdown], [MODE_DROPDOWN])),
    ]
    if text is not dropdown:
        items.append(button(LABEL_COMBINED, select_template(table, schema, [text, dropdown], [MODE_TEXT, MODE_DROPDOWN])))
    return items


def insert_template(table: dict, schema: list, mode: str) -> str:
    columns = [col for col in table['columns'] if not col['auto']]
    names = ', '.join(sql_identifier(col['name']) for col in columns)
    values = ', '.join(value_for(mode, col, table, schema) for col in columns)
    return f"INSERT INTO {sql_identifier(table['name'])} ({names})\nVALUES ({values});"


def insert_templates(table: dict, schema: list) -> list:
    if all(col['auto'] for col in table['columns']):
        return []
    items = [
        button(LABEL_PLAIN, insert_template(table, schema, MODE_EXAMPLE)),
        button(LABEL_TEXT, insert_template(table, schema, MODE_TEXT)),
    ]
    if any(col['fk'] and not col['auto'] for col in table['columns']):
        items.append(button(LABEL_COMBINED, insert_template(table, schema, MODE_COMBINED)))
    return items


def update_template(table: dict, schema: list, set_mode: str, where_mode: str) -> str:
    """UPDATE always filters on the primary key, so the whole table is never changed by accident."""
    keys = key_columns(table)
    columns = [col for col in table['columns'] if col not in keys]
    assignments = [f"{sql_identifier(col['name'])} = {value_for(set_mode, col, table, schema)}" for col in columns]
    return f"UPDATE {sql_identifier(table['name'])}\nSET {LIST_SEPARATOR.join(assignments)}\n{where_clause(where_mode, table, schema)};"


def update_templates(table: dict, schema: list) -> list:
    keys = key_columns(table)
    if all(col in keys for col in table['columns']):
        return []
    return [
        button(LABEL_PLAIN, update_template(table, schema, MODE_EXAMPLE, MODE_EXAMPLE)),
        button(LABEL_TEXT, update_template(table, schema, MODE_TEXT, MODE_TEXT)),
        button(LABEL_DROPDOWN, update_template(table, schema, MODE_EXAMPLE, MODE_DROPDOWN)),
        button(LABEL_COMBINED, update_template(table, schema, MODE_COMBINED, MODE_DROPDOWN)),
    ]


def delete_template(table: dict, schema: list, mode: str) -> str:
    return f"DELETE FROM {sql_identifier(table['name'])}\n{where_clause(mode, table, schema)};"


def delete_templates(table: dict, schema: list) -> list:
    return [
        button(LABEL_PLAIN, delete_template(table, schema, MODE_EXAMPLE)),
        button(LABEL_TEXT, delete_template(table, schema, MODE_TEXT)),
        button(LABEL_DROPDOWN, delete_template(table, schema, MODE_DROPDOWN)),
    ]


def build_groups(table: dict, schema: list) -> list:
    """[{'kind': 'SELECT', 'items': [{'label', 'sql'}, ...]}, ...] without empty groups."""
    groups = [
        {'kind': 'SELECT', 'items': select_templates(table, schema)},
        {'kind': 'INSERT', 'items': insert_templates(table, schema)},
        {'kind': 'UPDATE', 'items': update_templates(table, schema)},
        {'kind': 'DELETE', 'items': delete_templates(table, schema)},
    ]
    return [group for group in groups if group['items']]


def build_templates(schema: list) -> list:
    """[{'name': table, 'groups': [...]}, ...] for the template of the IDE."""
    return [{'name': table['name'], 'groups': build_groups(table, schema)} for table in schema]
