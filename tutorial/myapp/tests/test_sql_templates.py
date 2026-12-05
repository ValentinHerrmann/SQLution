from myapp.utils.sql_templates import build_groups, build_templates, placeholder_label, sql_identifier


def col(name, numeric=False, pk=False, auto=False, fk=None):
    return {'name': name, 'type': '', 'numeric': numeric, 'pk': pk, 'auto': auto, 'fk': fk}


SCHULE = {'name': 'Schule', 'columns': [col('id', True, True, True), col('name')]}
LEHRER = {'name': 'Lehrer', 'columns': [
    col('id', True, True, True), col('kuerzel'), col('name'),
    col('schule', True, fk={'table': 'Schule', 'column': 'id'}),
]}
UNTERRICHT = {'name': 'Unterricht', 'columns': [col('lehrer', True, True), col('fach', False, True), col('raum')]}
NOTIZ = {'name': 'Notiz', 'columns': [col('text'), col('autor')]}
NUR_ID = {'name': 'Zaehler', 'columns': [col('id', True, True, True)]}
SCHEMA = [SCHULE, LEHRER, UNTERRICHT, NOTIZ, NUR_ID]


def groups(table):
    """{'SELECT': {'Einfach': sql, ...}, ...}"""
    result = build_groups(table, SCHEMA)
    return {group['kind']: {item['label']: item['sql'] for item in group['items']} for group in result}


def test_identifier_and_label():
    assert sql_identifier('Lehrer_1') == 'Lehrer_1'
    assert sql_identifier('Meine Tabelle') == '"Meine Tabelle"'
    assert sql_identifier('a"b') == '"a""b"'
    assert sql_identifier('Größe') == '"Größe"'
    assert placeholder_label('kuerzel') == 'Kuerzel'
    assert placeholder_label('a{b}[c]') == 'Abc'


def test_build_templates_lists_every_table():
    result = build_templates(SCHEMA)
    assert [table['name'] for table in result] == ['Schule', 'Lehrer', 'Unterricht', 'Notiz', 'Zaehler']
    assert [group['kind'] for group in result[1]['groups']] == ['SELECT', 'INSERT', 'UPDATE', 'DELETE']


def test_lehrer_select():
    select = groups(LEHRER)['SELECT']
    columns = 'SELECT id, kuerzel, name, schule\nFROM Lehrer'
    assert list(select) == ['Einfach', 'Texteingabe', 'Dropdown', 'Kombiniert']
    assert select['Einfach'] == columns + ';'
    assert select['Texteingabe'] == columns + "\nWHERE kuerzel = '{Kuerzel}';"
    assert select['Dropdown'] == columns + '\nWHERE schule = {Schule}[SELECT id, name FROM Schule];'
    assert select['Kombiniert'] == columns + "\nWHERE kuerzel = '{Kuerzel}'\n  AND schule = {Schule}[SELECT id, name FROM Schule];"


def test_lehrer_insert():
    insert = groups(LEHRER)['INSERT']
    head = 'INSERT INTO Lehrer (kuerzel, name, schule)\nVALUES '
    assert list(insert) == ['Einfach', 'Texteingabe', 'Kombiniert']
    assert insert['Einfach'] == head + "('Text', 'Text', 0);"
    assert insert['Texteingabe'] == head + "('{Kuerzel}', '{Name}', {Schule});"
    assert insert['Kombiniert'] == head + "('{Kuerzel}', '{Name}', {Schule}[SELECT id, name FROM Schule]);"


def test_lehrer_update():
    update = groups(LEHRER)['UPDATE']
    dropdown_where = 'WHERE id = {Datensatz}[SELECT id, kuerzel FROM Lehrer];'
    assert list(update) == ['Einfach', 'Texteingabe', 'Dropdown', 'Kombiniert']
    assert update['Einfach'] == "UPDATE Lehrer\nSET kuerzel = 'Text',\n    name = 'Text',\n    schule = 0\nWHERE id = 1;"
    assert update['Texteingabe'] == "UPDATE Lehrer\nSET kuerzel = '{Kuerzel}',\n    name = '{Name}',\n    schule = {Schule}\nWHERE id = {Id};"
    assert update['Dropdown'] == "UPDATE Lehrer\nSET kuerzel = 'Text',\n    name = 'Text',\n    schule = 0\n" + dropdown_where
    assert update['Kombiniert'] == ("UPDATE Lehrer\nSET kuerzel = '{Kuerzel}',\n    name = '{Name}',\n"
                                    "    schule = {Schule}[SELECT id, name FROM Schule]\n" + dropdown_where)


def test_lehrer_delete():
    delete = groups(LEHRER)['DELETE']
    assert delete == {
        'Einfach': 'DELETE FROM Lehrer\nWHERE id = 1;',
        'Texteingabe': 'DELETE FROM Lehrer\nWHERE id = {Id};',
        'Dropdown': 'DELETE FROM Lehrer\nWHERE id = {Datensatz}[SELECT id, kuerzel FROM Lehrer];',
    }


def test_table_without_foreign_key_has_no_combined_insert_and_distinct_select():
    result = groups(SCHULE)
    assert list(result['INSERT']) == ['Einfach', 'Texteingabe']
    assert result['INSERT']['Einfach'] == "INSERT INTO Schule (name)\nVALUES ('Text');"
    # only one filter column besides the key: text and dropdown column are the same, so no combined variant
    assert list(result['SELECT']) == ['Einfach', 'Texteingabe', 'Dropdown', 'Kombiniert']
    assert result['SELECT']['Dropdown'] == 'SELECT id, name\nFROM Schule\nWHERE id = {Id}[SELECT DISTINCT id FROM Schule];'


def test_composite_primary_key():
    result = groups(UNTERRICHT)
    assert result['INSERT']['Einfach'] == "INSERT INTO Unterricht (lehrer, fach, raum)\nVALUES (1, 'Text', 'Text');"
    assert result['UPDATE']['Einfach'] == "UPDATE Unterricht\nSET raum = 'Text'\nWHERE lehrer = 1\n  AND fach = 'Text';"
    assert result['UPDATE']['Texteingabe'] == "UPDATE Unterricht\nSET raum = '{Raum}'\nWHERE lehrer = {Lehrer}\n  AND fach = '{Fach}';"
    # no single key to list: dropdown variant asks for every key column separately
    assert result['DELETE']['Dropdown'] == (
        'DELETE FROM Unterricht\nWHERE lehrer = {Lehrer}[SELECT DISTINCT lehrer FROM Unterricht]\n'
        "  AND fach = '{Fach}[SELECT DISTINCT fach FROM Unterricht]';")


def test_table_without_primary_key_uses_first_column():
    result = groups(NOTIZ)
    assert result['UPDATE']['Einfach'] == "UPDATE Notiz\nSET autor = 'Text'\nWHERE text = 'Text';"
    assert result['DELETE']['Texteingabe'] == "DELETE FROM Notiz\nWHERE text = '{Text}';"
    assert result['DELETE']['Dropdown'] == "DELETE FROM Notiz\nWHERE text = '{Datensatz}[SELECT text, autor FROM Notiz]';"
    assert result['INSERT']['Einfach'] == "INSERT INTO Notiz (text, autor)\nVALUES ('Text', 'Text');"


def test_table_with_only_auto_key_offers_select_and_delete():
    result = groups(NUR_ID)
    assert list(result) == ['SELECT', 'DELETE']
    assert result['SELECT']['Einfach'] == 'SELECT id\nFROM Zaehler;'
    assert result['DELETE']['Dropdown'] == 'DELETE FROM Zaehler\nWHERE id = {Datensatz}[SELECT id FROM Zaehler];'


def test_foreign_key_to_unknown_table_lists_only_key():
    table = {'name': 'Waise', 'columns': [col('id', True, True, True), col('x', True, fk={'table': 'Weg', 'column': 'id'})]}
    result = {group['kind']: {i['label']: i['sql'] for i in group['items']} for group in build_groups(table, [table])}
    assert result['SELECT']['Dropdown'] == 'SELECT id, x\nFROM Waise\nWHERE x = {X}[SELECT id FROM Weg];'


def test_names_with_special_characters_are_quoted():
    table = {'name': 'Meine Tabelle', 'columns': [col('Schüler-ID', True, True, True), col('Vor name')]}
    result = build_groups(table, [table])
    assert result[0]['items'][0]['sql'] == 'SELECT "Schüler-ID", "Vor name"\nFROM "Meine Tabelle";'
    assert result[1]['items'][0]['sql'] == "INSERT INTO \"Meine Tabelle\" (\"Vor name\")\nVALUES ('Text');"
