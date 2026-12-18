"""Which db-user may see which query (issue #76).

The settings live in the project folder, in ACCESS_FILE, so they travel with the
project (zip export/import, review copies):

    {"Preisliste": "*", "Bestellungen": ["leser", "kasse"]}

Keys are query names (file names without '.sql'), values are either ALL or a list of
db-user short names (the part after '<base>_' in the username). Queries that are not
listed are only visible to the db-admin. This replaces the old file-name convention
('leser_Bestellungen.sql' was only visible to '<base>_leser').

Queries can be grouped in folders (one level): '<project>/Kunden/Liste.sql' has the name
'Kunden/Liste'. Old projects used 'Kunden - Liste.sql'; they are converted once (FOLDERS_MARKER).
"""
import json
import os
import shutil
import tempfile
import zipfile
from contextlib import contextmanager

from myapp.utils.sqlite_connector import DB_FILE, backup_db
from myapp.utils.directories import USER_DB_ROOT, fullpath, sqllock_get, sqllock_release

ACCESS_FILE = '_zugriff.json'
WEBSITE_ACCESS_FILE = '_website_zugriff.json'  # same format, keys are website names
ALL = '*'
SQL_EXT = '.sql'
BACKUP_EXT = '.sql_bak'
FOLDER_SEP = '/'
DELETED_SUFFIX = '_deleted'  # a deleted folder is kept as '<name>_deleted'
HIDDEN_FOLDERS = ('SQL-Dump',)  # folders in a project that never hold queries
FOLDERS_MARKER = '_ordner'  # empty file: the project is already converted to folders


@contextmanager
def locked(directory, lock_held=False):
    """Hold the folder lock while access settings or query names change.
    Callers that already hold it (e.g. api_sql, api_sql_list) pass lock_held=True; the lock is not reentrant."""
    if lock_held:
        yield
        return
    sqllock_get(directory)
    try:
        yield
    finally:
        sqllock_release(directory)


def _query_path(directory, name) -> str:
    return fullpath(directory, name + SQL_EXT)


def query_name(filename: str) -> str:
    """'Bestellungen.sql' -> 'Bestellungen'."""
    return filename[:-len(SQL_EXT)] if filename.endswith(SQL_EXT) else filename


def split_category(name):
    """'Kunden/Liste' -> ('Kunden', 'Liste'); 'Liste' -> ('', 'Liste')."""
    category, _sep, label = name.rpartition(FOLDER_SEP)
    return category, label


def _is_hidden_folder(name) -> bool:
    """Deleted folders ('<name>_deleted'), HIDDEN_FOLDERS and names starting with '.' or '~' are no query folders."""
    return name in HIDDEN_FOLDERS or name.endswith(DELETED_SUFFIX) or name.startswith(('.', '~'))


def list_folders(directory) -> list:
    """The query folders of a project, sorted. Hidden folders (see _is_hidden_folder) are not listed."""
    if not os.path.isdir(directory):
        return []
    return sorted(f for f in os.listdir(directory)
                  if os.path.isdir(os.path.join(directory, f))
                  and not _is_hidden_folder(f))


def _list_folder_queries(directory) -> list:
    """The query names ('Bestellungen') in one folder, sorted."""
    return sorted(query_name(f) for f in os.listdir(directory) if f.endswith(SQL_EXT))


def list_queries(directory) -> list:
    """All query names of a project: first the top-level ones, then 'Ordner/Name' folder by folder, all sorted.
    Does not convert old projects (see list_converted_queries)."""
    if not os.path.isdir(directory):
        return []
    names = _list_folder_queries(directory)
    for folder in list_folders(directory):
        names += [folder + FOLDER_SEP + n for n in _list_folder_queries(os.path.join(directory, folder))]
    return names


def check_folder(name):
    """Raises ValueError if `name` cannot be a folder name."""
    if not name or FOLDER_SEP in name or '\\' in name or _is_hidden_folder(name):
        raise ValueError(f"Invalid folder name: {name!r}")
    return name


def check_name(name):
    """Raises ValueError if `name` cannot be a query name: 'Liste' and 'Kunden/Liste' are fine."""
    parts = name.split(FOLDER_SEP)
    label = parts[-1]
    if len(parts) > 2 or '\\' in name or not label or label.startswith('.'):
        raise ValueError(f"Invalid query name: {name!r}")
    if len(parts) == 2:
        check_folder(parts[0])
    return name


# --------------------------------------------------------------------------------------
# Reading and writing the access file
# --------------------------------------------------------------------------------------

def _normalize(access) -> dict:
    """Keep only well-formed entries: ALL or a list of short names."""
    result = {}
    if not isinstance(access, dict):
        return result
    for query, value in access.items():
        if value == ALL:
            result[query] = ALL
        elif isinstance(value, list):
            names = sorted({n for n in value if isinstance(n, str) and n})
            if names:
                result[query] = names
    return result


def read_access(directory, filename=ACCESS_FILE):
    """The access settings from the file; {} if there is none, None if it is broken."""
    path = os.path.join(directory, filename)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return _normalize(json.load(f))
    except (OSError, ValueError) as e:
        print(f"Reading {path} failed: {e}")
        return None


def load_access(directory, lock_held=False) -> dict:
    """The access settings of a project. Old projects are converted on first read (under the folder lock)."""
    if not os.path.isdir(directory):
        return {}
    if not os.path.exists(os.path.join(directory, ACCESS_FILE)):
        convert_legacy_prefixes(directory, lock_held)
    # A broken file hides everything (safe default). It is not converted, because that would rename the queries a second time.
    access = read_access(directory)
    if access is None:
        return {}
    if not os.path.exists(os.path.join(directory, FOLDERS_MARKER)):
        convert_category_names(directory, lock_held)
        return read_access(directory) or {}
    return access


def write_access(directory, access, existing=None, filename=ACCESS_FILE) -> dict:
    """Write an access file. With `existing` (a collection of names), entries for other names are dropped."""
    access = {k: v for k, v in _normalize(access).items() if existing is None or k in existing}
    path = os.path.join(directory, filename)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(access, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)  # atomic: readers never see a half-written file
    return access


def save_access(directory, access) -> dict:
    """Write the access settings. Entries for queries that no longer exist are dropped."""
    return write_access(directory, access, set(list_queries(directory)))


def list_converted_queries(directory) -> list:
    """All query names, after converting an old project (the db-admin then sees the new names)."""
    load_access(directory)
    return list_queries(directory)


# --------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------

def can_see(access, query, short_name) -> bool:
    value = access.get(query)
    return value == ALL or (isinstance(value, list) and short_name in value)


def visible_queries(directory, short_name) -> list:
    """The query names a db-user may see."""
    access = load_access(directory)
    return [q for q in list_queries(directory) if can_see(access, q, short_name)]


# --------------------------------------------------------------------------------------
# Keeping the file in sync with the queries
# --------------------------------------------------------------------------------------

def rename_query(directory, old, new, lock_held=False):
    """Rename a query file (it may move into another folder) and move its access entry and references along."""
    old, new = query_name(old), check_name(query_name(new))
    src, dst = _query_path(directory, old), _query_path(directory, new)
    with locked(directory, lock_held):
        if not os.path.exists(src):
            raise FileNotFoundError(old)
        if os.path.exists(dst):
            raise FileExistsError(new)
        access = load_access(directory, lock_held=True)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
        if old in access:
            access[new] = access.pop(old)
        _rewrite_subquery_references(directory, {old: new}, set())
        save_access(directory, access)


def remove_query(directory, name, lock_held=False):
    """Drop the access entry of a deleted query (the file itself is deleted by the caller)."""
    with locked(directory, lock_held):
        access = load_access(directory, lock_held=True)
        if access.pop(query_name(name), None) is not None:
            save_access(directory, access)


# --------------------------------------------------------------------------------------
# Folders
# --------------------------------------------------------------------------------------

def create_folder(directory, name, lock_held=False):
    """Create an (empty) folder for queries."""
    check_folder(name)
    with locked(directory, lock_held):
        path = fullpath(directory, name)
        if os.path.exists(path):
            raise FileExistsError(name)
        os.makedirs(path)


def rename_folder(directory, old, new, lock_held=False):
    """Rename a folder. The access entries and references of its queries move along."""
    check_folder(old)
    check_folder(new)
    with locked(directory, lock_held):
        if not os.path.isdir(fullpath(directory, old)):
            raise FileNotFoundError(old)
        if os.path.exists(fullpath(directory, new)):
            raise FileExistsError(new)
        access = load_access(directory, lock_held=True)
        renames = {q: new + q[len(old):] for q in list_queries(directory) if q.startswith(old + FOLDER_SEP)}
        os.rename(fullpath(directory, old), fullpath(directory, new))
        for query, new_query in renames.items():
            if query in access:
                access[new_query] = access.pop(query)
        _rewrite_subquery_references(directory, renames, set())
        save_access(directory, access)


def delete_folder(directory, name, lock_held=False):
    """Delete a folder with its queries. A copy is kept as '<name>_deleted' (replacing an older one).
    References to its queries stay, like after deleting a single query."""
    check_folder(name)
    path = fullpath(directory, name)
    with locked(directory, lock_held):
        if not os.path.isdir(path):
            raise FileNotFoundError(name)
        access = load_access(directory, lock_held=True)
        if os.path.exists(path + DELETED_SUFFIX):
            shutil.rmtree(path + DELETED_SUFFIX)
        os.rename(path, path + DELETED_SUFFIX)
        access = {q: v for q, v in access.items() if not q.startswith(name + FOLDER_SEP)}
        save_access(directory, access)


# --------------------------------------------------------------------------------------
# Conversion of the old file-name convention
# --------------------------------------------------------------------------------------

def _plan_legacy_renames(names):
    """Returns (access, renames) for the old convention.

    'X'        -> visible to all
    'P_Rest'   -> renamed to 'Rest', visible to 'P'
    If 'Rest' is already taken, the query keeps its old name (still only visible to 'P').
    """
    access = {}
    renames = {}
    taken = set(names)
    for name in names:
        if '_' not in name:
            access[name] = ALL
            continue
        prefix, rest = name.split('_', 1)
        if not prefix or not rest:
            continue  # '_x' / 'x_' were visible to nobody but the db-admin; stays that way
        if rest in taken:
            access[name] = [prefix]
        else:
            taken.add(rest)
            renames[name] = rest
            access[rest] = [prefix]
    return access, renames


def _backup(directory, name, backed_up):
    """Copy '<name>.sql' to '<name>.sql_bak' once (an existing backup is never overwritten)."""
    if name in backed_up:
        return
    target = fullpath(directory, name + BACKUP_EXT)
    if not os.path.exists(target):
        shutil.copy2(_query_path(directory, name), target)
    backed_up.add(name)


def _rewrite_subquery_references(directory, renames, backed_up):
    """'<<P_Rest>>' (or '<<P_Rest.sql>>') -> '<<Rest>>' in every query."""
    for name in list_queries(directory):
        path = _query_path(directory, name)
        with open(path, 'r', encoding='utf-8') as f:
            sql = f.read()
        new_sql = sql
        for old, new in renames.items():
            new_sql = new_sql.replace(f'<<{old}{SQL_EXT}>>', f'<<{new}>>').replace(f'<<{old}>>', f'<<{new}>>')
        if new_sql != sql:
            _backup(directory, name, backed_up)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_sql)


def convert_legacy_prefixes(directory, lock_held=False) -> dict:
    """Turn the old file-name convention into an access file (runs once per project).

    Every file is backed up as '<name>.sql_bak' before it is renamed or changed.
    Runs under the folder lock (lock_held=True if the caller has it already). After taking
    the lock it checks again whether another request has converted the project meanwhile.
    """
    with locked(directory, lock_held):
        if os.path.exists(os.path.join(directory, ACCESS_FILE)):
            return read_access(directory) or {}
        access, renames = _plan_legacy_renames(list_queries(directory))
        backed_up = set()
        for old, new in renames.items():
            _backup(directory, old, backed_up)
            os.rename(_query_path(directory, old), _query_path(directory, new))
            backed_up.add(new)  # its content is already backed up under the old name
        if renames:
            _rewrite_subquery_references(directory, renames, backed_up)
        return save_access(directory, access)


def _is_valid_name(name) -> bool:
    """check_name as True/False."""
    try:
        check_name(name)
    except ValueError:
        return False
    return True


def _plan_category_renames(names):
    """{'Kunden - Liste': 'Kunden/Liste'} for the top-level queries of the old convention.
    A query whose new name is invalid or already taken keeps its old name."""
    renames = {}
    taken = set(names)
    for name in names:
        if FOLDER_SEP in name or ' - ' not in name:
            continue
        category, label = name.split(' - ', 1)
        new = category + FOLDER_SEP + label
        if new not in taken and _is_valid_name(new):
            taken.add(new)
            renames[name] = new
    return renames


def convert_category_names(directory, lock_held=False):
    """Move 'Kategorie - Name.sql' into the folder 'Kategorie' (runs once per project, see FOLDERS_MARKER).

    Every file is backed up as '<name>.sql_bak' before it is moved or changed. Runs under the folder lock;
    after taking it, it checks again whether another request has converted the project meanwhile.
    """
    with locked(directory, lock_held):
        marker = os.path.join(directory, FOLDERS_MARKER)
        access = read_access(directory)
        if os.path.exists(marker) or access is None:
            return
        renames = _plan_category_renames(list_queries(directory))
        backed_up = set()
        for old, new in renames.items():
            _backup(directory, old, backed_up)
            os.makedirs(os.path.dirname(_query_path(directory, new)), exist_ok=True)
            os.rename(_query_path(directory, old), _query_path(directory, new))
            backed_up.add(new)  # its content is already backed up under the old name
            if old in access:
                access[new] = access.pop(old)
        if renames:
            _rewrite_subquery_references(directory, renames, backed_up)
        save_access(directory, access)
        with open(marker, 'w', encoding='utf-8'):
            pass  # an empty file is enough


# --------------------------------------------------------------------------------------
# Import of a project zip
# --------------------------------------------------------------------------------------

def _read(path) -> bytes:
    with open(path, 'rb') as f:
        return f.read()


def _safe_extract(zip_ref, target):
    """Extract a zip into `target`; entries that would leave the folder (zip slip) are refused."""
    base = os.path.abspath(target) + os.sep
    for info in zip_ref.infolist():
        if not os.path.abspath(os.path.join(target, info.filename)).startswith(base):
            raise ValueError(f"Invalid path in zip: {info.filename}")
    zip_ref.extractall(target)


def import_zip(directory, zip_file):
    """Import a project zip into `directory`, under the folder lock.

    - The zip is extracted into a temp folder first. A zip without access file or folder marker (old project)
      is converted there, so only its queries are renamed, never the existing ones.
    - An existing query that the zip overwrites with different content is saved as '<name>.sql_bak'
      (replacing an older backup).
    - Access entries are merged: existing ones stay, the zip's entries win for its own queries.
    """
    os.makedirs(directory, exist_ok=True)
    with zipfile.ZipFile(zip_file, 'r') as zip_ref:
        os.makedirs(USER_DB_ROOT, exist_ok=True)
        temp = tempfile.mkdtemp(prefix='~import_', dir=USER_DB_ROOT)  # '~' never collides with a user folder
        try:
            _safe_extract(zip_ref, temp)
            if ACCESS_FILE not in zip_ref.namelist():
                convert_legacy_prefixes(temp, lock_held=True)  # nobody else can see the temp folder
            if FOLDERS_MARKER not in zip_ref.namelist():
                convert_category_names(temp, lock_held=True)
            with locked(directory):
                _merge_import(temp, directory)
        finally:
            shutil.rmtree(temp, ignore_errors=True)


def _merge_import(temp, directory):
    """Copy the extracted zip over the project and merge the access files (caller holds the lock)."""
    zip_access = load_access(temp, lock_held=True)
    access = load_access(directory, lock_held=True)
    for root, _dirs, files in os.walk(temp):
        for file in files:
            source = os.path.join(root, file)
            relative = os.path.relpath(source, temp)
            if relative in (ACCESS_FILE, WEBSITE_ACCESS_FILE, 'lockfile'):
                continue  # the access file is merged below, the lockfile belongs to this server
            target = fullpath(directory, relative)
            if relative.endswith(SQL_EXT) and os.path.exists(target) and _read(target) != _read(source):
                shutil.copy2(target, target[:-len(SQL_EXT)] + BACKUP_EXT)
            if relative == DB_FILE:
                backup_db(directory)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
    access.update(zip_access)
    save_access(directory, access)
    _merge_website_access(temp, directory)


def _merge_website_access(temp, directory):
    """Merge the website access file of the extracted zip into the one of the project."""
    website_access = read_access(directory, WEBSITE_ACCESS_FILE) or {}
    website_access.update(read_access(temp, WEBSITE_ACCESS_FILE) or {})
    if website_access:
        from myapp.utils import frontend_files  # here, because frontend_files imports this module
        write_access(directory, website_access, set(frontend_files.list_websites(directory)), WEBSITE_ACCESS_FILE)
