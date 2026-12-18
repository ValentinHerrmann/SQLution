import sqlite3
import os
import glob
import shutil
from datetime import datetime
from myapp.utils.directories import get_user_directory
import re
from html import escape
from django.utils.safestring import mark_safe


DB_FILE = "datenbank.db"
SQLITE_HEADER = b'SQLite format 3\x00'
BACKUPS_TO_KEEP = 3

def backup_db(user_dir:str):
    """Copy datenbank.db of a folder to datenbank_<YYYY-MM-DD_HH-MM-SS>.db.bak and keep only the newest backups.
    The database itself stays in place (the caller replaces it afterwards)."""
    dbname = os.path.join(user_dir, DB_FILE)
    if not os.path.exists(dbname):
        return
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    shutil.copy2(dbname, os.path.join(user_dir, f"datenbank_{stamp}.db.bak"))
    backups = sorted(glob.glob(os.path.join(glob.escape(user_dir), "datenbank_*.db.bak")))  # the timestamp sorts by age
    for old in backups[:-BACKUPS_TO_KEEP]:
        os.remove(old)

def get_db_name(username:str):

    if username is None or username == '':
        return ""
    userdir = get_user_directory(username)
    os.makedirs(userdir, exist_ok=True)
    dbname = userdir + "/datenbank.db"
    return dbname

def split_statements(sql:str):
    """Splits SQL at ';' but not inside literals, triggers etc. (until sqlite3 says the statement is complete)."""
    statements = []
    current = ''
    chunks = sql.split(';')
    for i, chunk in enumerate(chunks):
        current += chunk
        if i < len(chunks) - 1:
            current += ';'
            if sqlite3.complete_statement(current):
                statements.append(current)
                current = ''
    if current.strip() != '':
        statements.append(current)  # incomplete rest (e.g. last statement without ';')
    return statements

def create_db(sql:str, username:str):
    dbname = get_db_name(username)
    if dbname is None:
        #print("No database name provided.")
        return None
    if dbname == "":
        raise FileNotFoundError("No database name provided.")
    tmpname = dbname + ".tmp"  # the old database stays untouched until the new one is complete
    if os.path.exists(tmpname):
        os.remove(tmpname)
    con = sqlite3.connect(tmpname, isolation_level=None)
    try:
        cur = con.cursor()
        for s in split_statements(sql):
            if s.strip() == '':
                continue
            try:
                cur.execute(s)
            except sqlite3.Error as e:
                raise sqlite3.DatabaseError(f"SQL error during DB creation: {e}") from e
    except BaseException:
        con.close()
        os.remove(tmpname)
        raise
    con.close()
    backup_db(os.path.dirname(dbname))
    os.replace(tmpname, dbname)
    with open(dbname, 'rb') as file:
        binary_data = file.read()
        return binary_data
    return None

def runSql(sql:str, username:str, authorizer=None):
    """Run all statements. With an `authorizer` (see sqlite3.Connection.set_authorizer) forbidden actions fail."""
    dbname = get_db_name(username)
    if dbname is None:
        raise Exception('No database name provided')
    with sqlite3.connect(dbname, isolation_level=None) as con:
        if authorizer is not None:
            con.set_authorizer(authorizer)
        cur = con.cursor()
        for s in split_statements(sql):
            if s.strip() == '':
                continue
            cur.execute(s)
        #con.commit()
    return cur


def parse_table_schema(create_sql):
    """Parst CREATE TABLE SQL und extrahiert Spalten, Primär- und Fremdschlüssel."""
    columns = []
    primary_keys = set()
    foreign_keys = set()

    # Extrahiere Definitionen innerhalb der Klammern
    match = re.search(r'\((.*)\)', create_sql, re.DOTALL)
    if not match:
        return columns, primary_keys, foreign_keys
    body = match.group(1)

    # Zerlege Einträge durch Kommas, ohne Kommas innerhalb von Klammern zu trennen
    parts = re.split(r',\s*(?![^()]*\))', body)

    for part in parts:
        part = part.strip()

        # Spaltendefinition (keine Constraints)
        col_match = re.match(r'^"?(\w+)"?\s+([\w()]+)', part)
        if col_match and not part.upper().startswith(("PRIMARY KEY", "FOREIGN KEY", "CONSTRAINT")):
            col_name, col_type = col_match.groups()
            if col_type.upper() == "INTEGER" and "PRIMARY KEY AUTOINCREMENT" in part.upper():
                col_type = 'AUTO'
            columns.append((col_name, col_type))
            
            # Inline Primärschlüssel
            if re.search(r'\bPRIMARY\s+KEY\b', part, re.IGNORECASE):
                primary_keys.add(col_name)

        # Separat definierter Primärschlüssel
        elif part.upper().startswith("PRIMARY KEY"):
            pk_match = re.search(r'\((.*?)\)', part)
            if pk_match:
                pk_cols = [col.strip().strip('"') for col in pk_match.group(1).split(',')]
                primary_keys.update(pk_cols)

        # Fremdschlüssel
        elif part.upper().startswith("FOREIGN KEY"):
            fk_match = re.search(r'\((.*?)\)', part)
            if fk_match:
                fk_cols = [col.strip().strip('"') for col in fk_match.group(1).split(',')]
                foreign_keys.update(fk_cols)

    return columns, primary_keys, foreign_keys

def get_table_dict(db_path):
    cursor = runSql("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL AND type='table' AND NOT name LIKE 'sqlite_%'",db_path)
    result = cursor.fetchall()

    table_dict = {}
    for name, sql in result:
        cols, pks, fks = parse_table_schema(sql)
        table_dict[name] = {}

        for col, type in cols:
            table_dict[name][col] = {
                'type': type,
                'primary_key': col in pks,
                'is_foreign_key': col in fks
            }
    return table_dict

def generate_html_table(name, columns, pks, fks):
    col_strs = []
    for col, dtype in columns:
        text = f"{escape(dtype.replace('INTEGER','INT'))} {escape(col)}"
        if col in pks:
            text = f"<u>{text}</u>"
        if col in fks:
            text = f"<u class='dotted'>{text}</u>"
        col_strs.append(text)
    return f"{escape(name)}({', '.join(col_strs)})"

def convert_sqlite_master_to_html(db_path):
    cursor = runSql("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL AND type='table' AND NOT name LIKE 'sqlite_%'",db_path)
    result = cursor.fetchall()

    html_lines = ["<style> u.dotted{border-bottom: 4px dotted;text-decoration: none;}</style>"]
    for name, sql in result:
        cols, pks, fks = parse_table_schema(sql)
        html_line = generate_html_table(name, cols, pks, fks)
        html_lines.append(html_line)

    # table, column and type names are escaped in generate_html_table
    return mark_safe("<br>\n".join(html_lines))


NUMERIC_TYPE_PARTS = ('INT', 'REAL', 'FLOA', 'DOUB', 'NUM', 'DEC', 'BOOL')


def is_numeric_type(col_type:str):
    """True for column types whose values are written without quotes in SQL."""
    return any(part in col_type.upper() for part in NUMERIC_TYPE_PARTS)


def quote_identifier(name:str):
    return '"' + name.replace('"', '""') + '"'


def build_template_columns(cursor, table:str, foreign_keys:dict):
    """Columns of one table (from PRAGMA table_info) for the SQL templates in the IDE."""
    infos = cursor.execute(f"PRAGMA table_info({quote_identifier(table)})").fetchall()
    pk_count = sum(1 for info in infos if info[5] > 0)
    columns = []
    for _, name, col_type, _, _, pk in infos:
        columns.append({
            'name': name,
            'type': col_type,
            'numeric': is_numeric_type(col_type),
            'pk': pk > 0,
            # a single INTEGER primary key is filled by SQLite itself (AUTOINCREMENT or rowid)
            'auto': pk > 0 and pk_count == 1 and col_type.upper() == 'INTEGER',
            'fk': foreign_keys.get(name),
        })
    return columns


def get_foreign_keys(cursor, table:str):
    """Maps column -> {'table': referenced table, 'column': referenced column or None}."""
    rows = cursor.execute(f"PRAGMA foreign_key_list({quote_identifier(table)})").fetchall()
    return {row[3]: {'table': row[2], 'column': row[4]} for row in rows}


def fill_foreign_key_targets(tables:list):
    """FOREIGN KEY ... REFERENCES Table without a column points to the primary key of that table."""
    by_name = {table['name']: table for table in tables}
    for table in tables:
        for column in table['columns']:
            fk = column['fk']
            if fk and fk['column'] is None:
                target = by_name.get(fk['table'])
                pks = [col['name'] for col in target['columns'] if col['pk']] if target else []
                fk['column'] = pks[0] if pks else column['name']


def get_template_schema(username:str):
    """JSON-serializable schema [{'name', 'columns': [{'name', 'type', 'numeric', 'pk', 'auto', 'fk'}]}] for the SQL templates."""
    with sqlite3.connect(get_db_name(username)) as con:
        cur = con.cursor()
        names = [row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND NOT name LIKE 'sqlite_%'").fetchall()]
        tables = [{'name': name, 'columns': build_template_columns(cur, name, get_foreign_keys(cur, name))} for name in names]
    fill_foreign_key_targets(tables)
    return tables


    dbname = get_db_name(username)
    if dbname is None:
        #print("No database name provided.")
        return None
    try:
        if(username.endswith('_admin')):
            username = username[:-6]
        db_model = DatabaseModel.objects.get(user=username)

        if(db_model.db is None or db_model.db == b''):
            runSql(db_model.sql, username)

            #print(f"Database for user {username} is empty.")
            return
        else:
            with open(dbname, 'wb') as file:
                file.write(db_model.db)
                #print(f"Database {dbname} loaded from the database.")
    except Exception as e:
        print(f"Database for user {username} does not exist in the database.")
        