"""Running a saved query with its placeholders ({input}, {name}[dropdown SQL]).

Used by the Nutzerfunktionen and by the query API of the project frontend.
"""
import sqlite3

from myapp.utils import query_access
from myapp.utils.api_utils import resolve_subqueries, subquery_error_message
from myapp.utils.directories import fullpath
from myapp.utils.placeholders import find_inputs, load_dropdowns, strip_dropdown_sql, substitute_placeholders
from myapp.utils.sqlite_connector import runSql, split_statements

SUBQUERY_ERRORS = (RecursionError, FileNotFoundError)
MSG_EXTRA_STATEMENTS = 'Ungültige Eingabe: Werte dürfen keine weiteren SQL-Befehle enthalten.'


def list_for_viewer(user_dir: str, suffix: str) -> list:
    """Query names a viewer sees: the db-admin (suffix '') everything, a db-user what was released."""
    if suffix == '':
        return query_access.list_converted_queries(user_dir)
    return query_access.visible_queries(user_dir, suffix)


def may_see(user_dir: str, suffix: str, name: str) -> bool:
    return suffix == '' or query_access.can_see(query_access.load_access(user_dir), name, suffix)


def read_query(user_dir: str, name: str) -> str:
    """The SQL of a saved query. Raises ValueError for an invalid name and FileNotFoundError if it does not exist."""
    query_access.check_name(name)
    with open(fullpath(user_dir, f"{name}.sql"), "r") as f:
        return f.read()


def prepare_query(sql: str, username: str):
    """(sql without dropdown SQL, input names, dropdowns).
    Raises SUBQUERY_ERRORS for broken '<<subqueries>>' and sqlite3.Error if the SQL of a dropdown fails."""
    sql = resolve_subqueries(sql, username)  # before extracting inputs and dropdowns
    return strip_dropdown_sql(sql), find_inputs(sql), load_dropdowns(sql, username)


def _count_statements(sql: str) -> int:
    return sum(1 for s in split_statements(sql) if s.strip() != '')


def _deny_attach(action, *_args) -> int:
    """sqlite3 authorizer: saved queries never attach other databases."""
    return sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) else sqlite3.SQLITE_OK


def run_prepared(sql: str, values: dict, username: str):
    """Fill in the placeholders and run: (sql as run, columns, rows, error).
    Unquoted placeholders ({id}) are put in as they are, so a value must not add statements (nor attach databases)."""
    columns, rows, error = [], [], ''
    template = sql
    try:
        sql = substitute_placeholders(sql, values)
        if _count_statements(sql) != _count_statements(template):
            return sql, columns, rows, MSG_EXTRA_STATEMENTS
        cursor = runSql(sql, username, _deny_attach)
        if cursor.description:
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
    except Exception as e:
        error = str(e)
    return sql, columns, rows, error


def query_info(user_dir: str, username: str, name: str) -> dict:
    """{'inputs': [...], 'dropdowns': [...]} of a saved query. Raises FileNotFoundError, SUBQUERY_ERRORS or sqlite3.Error."""
    _sql, inputs, dropdowns = prepare_query(read_query(user_dir, name), username)
    return {'inputs': inputs, 'dropdowns': dropdowns}


def run_saved_query(user_dir: str, username: str, name: str, values: dict) -> dict:
    """{'columns', 'rows', 'error'} of a saved query. Raises FileNotFoundError if it does not exist."""
    sql = read_query(user_dir, name)
    try:
        sql = strip_dropdown_sql(resolve_subqueries(sql, username))  # the options of dropdowns are not needed to run
    except SUBQUERY_ERRORS as e:
        return {'columns': [], 'rows': [], 'error': subquery_error_message(e)}
    _sql, columns, rows, error = run_prepared(sql, values, username)
    return {'columns': columns, 'rows': rows, 'error': error}
