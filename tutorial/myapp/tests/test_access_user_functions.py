"""Tests for the placeholders {name} / {name}[SQL] of the Nutzerfunktionen and their execution.

Like test_access_management.py, this module is named so it is collected before test_coverage.py
(which replaces several myapp modules in sys.modules with stubs)."""
import os
import sqlite3

import pytest
from django.contrib.auth.models import User

import myapp.views.user_functions  # noqa: F401  (imported early, see test_access_management.py)
from myapp.utils.directories import get_user_home_directory
from myapp.views.api import MSG_DROPDOWN_SQL_ERROR
from myapp.utils.placeholders import (
    find_dropdowns,
    fill_placeholders,
    find_inputs,
    load_dropdowns,
    strip_dropdown_sql,
    substitute_placeholders,
)

from test_account_management import (  # noqa: F401  (fixtures are used by name)
    admin,
    client_for,
    create,
    isolated,
    make_group_admin,
    teacher,
    test_database,
)

pytestmark = pytest.mark.no_auth_bypass


# --------------------------------------------------------------------------------------
# Finding and stripping
# --------------------------------------------------------------------------------------

def test_adjacent_inputs_are_both_found():
    assert find_inputs('SELECT {a}{b}') == ['a', 'b']


def test_inputs_are_deduplicated_and_dropdowns_excluded():
    sql = "SELECT {a}, {a}, {b} FROM t WHERE x={b}[SELECT 1] AND y={c}"
    assert find_inputs(sql) == ['a', 'c']
    assert find_dropdowns(sql) == [('b', 'SELECT 1')]


def test_glob_and_column_brackets_are_preserved():
    sql = "SELECT [col] FROM t WHERE n GLOB '[a-z]*' AND k={x}[SELECT id FROM t]"
    assert find_inputs(sql) == []
    assert strip_dropdown_sql(sql) == "SELECT [col] FROM t WHERE n GLOB '[a-z]*' AND k={x}"


# --------------------------------------------------------------------------------------
# Substituting
# --------------------------------------------------------------------------------------

def test_dropdown_values_are_inserted_unchanged_outside_quotes():
    for value in ['(1)', 'a,b', "it's", '']:
        assert substitute_placeholders('SELECT {x}', {'x': value}) == 'SELECT ' + value


def test_value_containing_placeholder_is_not_substituted_again():
    assert substitute_placeholders('SELECT {a}, {b}', {'a': '{b}', 'b': '2'}) == 'SELECT {b}, 2'


def test_unknown_placeholder_stays():
    assert substitute_placeholders('SELECT {a}, {z}', {'a': '1'}) == 'SELECT 1, {z}'


def test_quotes_are_doubled_inside_literals():
    assert substitute_placeholders("WHERE n='{n}'", {'n': "O'Brien"}) == "WHERE n='O''Brien'"
    assert substitute_placeholders('WHERE n="{n}"', {'n': 'a"b'}) == 'WHERE n="a""b"'
    # the other quote character is not touched
    assert substitute_placeholders('WHERE n="{n}"', {'n': "O'Brien"}) == 'WHERE n="O\'Brien"'
    # a closed literal before the placeholder does not count
    assert substitute_placeholders("WHERE a='x' AND n={n}", {'n': "O'B"}) == "WHERE a='x' AND n=O'B"
    assert substitute_placeholders("WHERE a='it''s' AND n='{n}'", {'n': "O'B"}) == "WHERE a='it''s' AND n='O''B'"


def test_string_key_works_end_to_end_in_sqlite():
    """Issue #35: a text primary key chosen from a dropdown, the placeholder in quotes."""
    sql = strip_dropdown_sql("SELECT * FROM t WHERE id='{x}[SELECT id FROM t]'")
    con = sqlite3.connect(':memory:')
    con.execute("CREATE TABLE t (id TEXT PRIMARY KEY, n TEXT)")
    con.execute("INSERT INTO t VALUES ('O''Brien', 'x'), ('abc', 'y')")
    for key, expected in [("O'Brien", 'x'), ('abc', 'y')]:
        query = substitute_placeholders(sql, {'x': key})
        assert con.execute(query).fetchall() == [(key, expected)]


# --------------------------------------------------------------------------------------
# The view
# --------------------------------------------------------------------------------------

@pytest.fixture
def project(teacher):
    """db-admin 'gruppe1_admin' with a DB containing a table with a text primary key (NULL, comma, apostrophe)."""
    create(teacher, ['gruppe1'])
    student = User.objects.get(username='gruppe1_admin')
    directory = get_user_home_directory(student.username)
    os.makedirs(directory, exist_ok=True)
    con = sqlite3.connect(os.path.join(directory, 'datenbank.db'))
    con.execute("CREATE TABLE t (id TEXT PRIMARY KEY, name TEXT)")
    con.executemany("INSERT INTO t VALUES (?, ?)", [("O'Brien", 'Irish'), ('a,b', 'Comma'), ('(x)', None)])
    con.commit()
    con.close()
    return student, directory


def write_query(directory, name, sql):
    with open(os.path.join(directory, name + '.sql'), 'w', encoding='utf-8') as f:
        f.write(sql)


def test_execute_with_dropdown_and_text_key(project):
    student, directory = project
    write_query(directory, 'Suche', "SELECT name FROM t WHERE id='{Schluessel}[SELECT id, name FROM t ORDER BY id]'")
    c = client_for(student)

    response = c.get('/user_functions/execute/?file=Suche')
    assert response.status_code == 200
    content = response.content.decode()
    assert 'value="O&#x27;Brien"' in content
    assert 'O&#x27;Brien, Irish' in content  # label shows all columns
    assert 'value="a,b"' in content
    assert '(x), ' in content  # NULL becomes an empty string in the label

    for key, name in [("O'Brien", 'Irish'), ('a,b', 'Comma'), ('(x)', None)]:
        response = c.post('/user_functions/execute/?file=Suche', {'dropdown_Schluessel': key})
        content = response.content.decode()
        assert 'Fehler' not in content
        if name:
            assert f'>{name}</td>' in content


def test_execute_with_inputs_and_escaped_query_display(project):
    student, directory = project
    write_query(directory, 'Zwei', "SELECT '{a}' AS a, '{b}' AS b\nFROM t WHERE '<' = '<'")
    c = client_for(student)
    response = c.post('/user_functions/execute/?file=Zwei', {'input_a': "O'B", 'input_b': '<b>x</b>'})
    content = response.content.decode()
    assert 'Fehler' not in content
    assert '>O&#x27;B</td>' in content
    assert '&lt;b&gt;x&lt;/b&gt;' in content  # the admin view shows the query escaped
    assert '<b>x</b>' not in content
    assert '<br>FROM t' in content


# --------------------------------------------------------------------------------------
# Placeholders in the SQL IDE
# --------------------------------------------------------------------------------------

DROPDOWN_SQL = "SELECT name FROM t WHERE id = '{a}' AND name = {b}[SELECT id, name FROM t WHERE id <> '(x)' ORDER BY id]"
JSON_TYPE = 'application/json'


def test_fill_placeholders_strips_dropdown_sql_and_doubles_quotes():
    sql = "SELECT '{a}', {b}[SELECT 1]"
    assert fill_placeholders(sql, {'a': "O'B", 'b': '5'}) == "SELECT 'O''B', 5"


def test_load_dropdowns_deduplicates_and_formats_options(project):
    student, _ = project
    sql = "{x}[SELECT id, name FROM t WHERE id <> '(x)' ORDER BY id] {x}[SELECT 1]"
    assert load_dropdowns(sql, student.username) == [{
        'name': 'x',
        'options': [{'value': "O'Brien", 'label': "O'Brien, Irish"}, {'value': 'a,b', 'label': 'a,b, Comma'}],
    }]


def test_api_placeholders_returns_inputs_and_dropdowns(project):
    student, _ = project
    response = client_for(student).post('/api/sql/placeholders', {'sql': DROPDOWN_SQL}, content_type=JSON_TYPE)
    assert response.status_code == 200
    data = response.json()
    assert data['inputs'] == ['a']
    assert [d['name'] for d in data['dropdowns']] == ['b']
    assert data['dropdowns'][0]['options'][0] == {'value': "O'Brien", 'label': "O'Brien, Irish"}


def test_api_placeholders_refused_for_db_user(project):
    student, _ = project
    db_user = User.objects.create_user(username='gruppe1_anna', password='x')
    response = client_for(db_user).post('/api/sql/placeholders', {'sql': 'SELECT 1'}, content_type=JSON_TYPE)
    assert response.status_code != 200


def test_api_placeholders_invalid_dropdown_sql_returns_400(project):
    student, _ = project
    response = client_for(student).post('/api/sql/placeholders', {'sql': 'SELECT {a}[SELECT * FROM missing]'}, content_type=JSON_TYPE)
    assert response.status_code == 400
    error = response.json()['error']
    assert error == MSG_DROPDOWN_SQL_ERROR
    assert 'no such table' not in error


def test_api_placeholders_invalid_json_returns_generic_500(project):
    student, _ = project
    response = client_for(student).post('/api/sql/placeholders', 'kein json', content_type=JSON_TYPE)
    assert response.status_code == 500
    assert response.json()['error'] == 'Interner Fehler beim Lesen der Platzhalter.'


def test_api_run_sql_substitutes_values(project):
    student, _ = project
    c = client_for(student)
    response = c.post('/api/sql/run', {'sql': DROPDOWN_SQL, 'values': {'a': 'a,b', 'b': "'Comma'"}}, content_type=JSON_TYPE)
    assert response.status_code == 200
    assert response.json()['result'] == [['Comma']]


def test_api_run_sql_without_values_is_unchanged(project):
    student, _ = project
    response = client_for(student).post('/api/sql/run', {'sql': "SELECT '{a}' AS a"}, content_type=JSON_TYPE)
    assert response.status_code == 200
    assert response.json()['result'] == [['{a}']]
