"""The websites (HTML/CSS/JS) of a project, stored in '<project>/~website/<name>/'.

The db-admin edits the files in the IDE; SQLution serves them at '/website/<name>/<path>'.
Which db-user may see which website is stored in WEBSITE_ACCESS_FILE (same format as the query access).
"""
import os
import shutil

from myapp.utils import query_access as qa
from myapp.utils.directories import fullpath, get_user_directory, get_user_suffix
from myapp.utils.roles import can_view_website

# '~' makes it no query folder (see query_access._is_hidden_folder), so a SQL folder 'frontend' is possible
WEBSITE_FOLDER = '~website'
TEXT_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.txt': 'text/plain; charset=utf-8',
}
EDIT_TYPES = dict(TEXT_TYPES)
SERVE_TYPES = {
    **TEXT_TYPES,
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.webp': 'image/webp',
    '.ico': 'image/x-icon',
}
TMP_EXT = '.tmp'
INDEX_FILE = 'index.html'
STARTER_HTML = """<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="utf-8">
  <title>Meine Website</title>
</head>
<body>
  <h1>Meine Website</h1>
  <button id="laden">Abfrage ausführen</button>
  <pre id="ergebnis"></pre>
  <script>
    // Hinweis: Die Abfrage muss separat für die Nutzer freigegeben werden (Nutzer & Freigaben).
    function getCookie(name) {
      const match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
      return match ? decodeURIComponent(match[1]) : '';
    }
    document.getElementById('laden').addEventListener('click', async () => {
      const response = await fetch('/api/query/run', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken')},
        body: JSON.stringify({name: 'Abfrage', values: {}}),
      });
      if (response.redirected) {
        location.href = '/accounts/login/?next=' + encodeURIComponent(location.pathname);
        return;
      }
      document.getElementById('ergebnis').textContent = JSON.stringify(await response.json(), null, 2);
    });
  </script>
</body>
</html>
"""


def check_website_name(name):
    """Raises ValueError if `name` cannot be a website name (same rules as for query folders)."""
    return qa.check_folder(name)


def frontend_dir(user_dir: str) -> str:
    return fullpath(user_dir, WEBSITE_FOLDER)


def content_type(path: str) -> str:
    """The content type of a (checked) path."""
    return SERVE_TYPES[os.path.splitext(path)[1].lower()]


def check_path(path: str, editable: bool = True) -> str:
    """Raises ValueError if `path` ('<website>/css/style.css', with '/') is no file of a website."""
    if not path or path.startswith('/') or '\\' in path:
        raise ValueError(f"Invalid path: {path!r}")
    segments = path.split('/')
    if len(segments) < 2 or any(segment == '' or segment.startswith('.') for segment in segments):
        raise ValueError(f"Invalid path: {path!r}")
    check_website_name(segments[0])
    types = EDIT_TYPES if editable else SERVE_TYPES
    if os.path.splitext(path)[1].lower() not in types:
        raise ValueError(f"File type not allowed: {path!r}")
    return path


def _file(user_dir: str, path: str, editable: bool = True) -> str:
    return fullpath(frontend_dir(user_dir), check_path(path, editable))


def list_websites(user_dir: str) -> list:
    """The names of the websites of a project, sorted. Deleted ('<name>_deleted') and invalid folders are skipped."""
    base = frontend_dir(user_dir)
    if not os.path.isdir(base):
        return []
    found = []
    for name in os.listdir(base):
        try:
            check_website_name(name)
        except ValueError:
            continue
        if os.path.isdir(os.path.join(base, name)):
            found.append(name)
    return sorted(found)


def _site_files(user_dir: str, name: str, editable: bool) -> list:
    """Paths relative to the website ('css/style.css') of all files that can be served, sorted."""
    base = fullpath(frontend_dir(user_dir), name)
    found = []
    for root, _dirs, files in os.walk(base):
        for file in files:
            relative = os.path.relpath(os.path.join(root, file), base).replace(os.sep, '/')
            try:
                check_path(f'{name}/{relative}', editable=editable)
            except ValueError:
                continue  # temp files, dotfiles, other types
            found.append(relative)
    return sorted(found)


def list_files(user_dir: str, editable: bool = False) -> list:
    """[{'name': website, 'files': [paths relative to the website]}] (editable=True: only the editable files)."""
    return [{'name': name, 'files': _site_files(user_dir, name, editable)} for name in list_websites(user_dir)]


def read_bytes(user_dir: str, path: str) -> bytes:
    """Raises ValueError for an invalid path and FileNotFoundError if the file does not exist."""
    with open(_file(user_dir, path, editable=False), 'rb') as f:
        return f.read()


def read_text(user_dir: str, path: str) -> str:
    with open(_file(user_dir, path), 'r', encoding='utf-8') as f:
        return f.read()


def save_text(user_dir: str, path: str, content: str) -> None:
    """Write `content` to a temp file first, so a failing write never empties an existing file."""
    if not isinstance(content, str):
        raise TypeError("content must be a string")
    target = _file(user_dir, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp_path = target + TMP_EXT
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(content)
        os.replace(tmp_path, target)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def delete_file(user_dir: str, path: str) -> bool:
    """True if the file was deleted, False if it did not exist."""
    target = _file(user_dir, path, editable=False)  # images can be deleted too
    if not os.path.isfile(target):
        return False
    os.remove(target)
    return True


def file_version(user_dir: str, path: str) -> str:
    """Modification time in ns as string (to detect edit conflicts), '' if the file does not exist."""
    try:
        return str(os.stat(_file(user_dir, path)).st_mtime_ns)
    except FileNotFoundError:
        return ''


# --------------------------------------------------------------------------------------
# Access: which db-user sees which website
# --------------------------------------------------------------------------------------

def load_website_access(directory) -> dict:
    """{website: '*' | [short names]}; a broken file hides everything."""
    return qa.read_access(directory, qa.WEBSITE_ACCESS_FILE) or {}


def save_website_access(directory, access) -> dict:
    """Write the access settings. Entries for websites that do not exist are dropped."""
    return qa.write_access(directory, access, set(list_websites(directory)), qa.WEBSITE_ACCESS_FILE)


def can_see_website(directory, short_name, name) -> bool:
    """The db-admin (short name '') sees every website, a db-user only the released ones."""
    return short_name == '' or qa.can_see(load_website_access(directory), name, short_name)


def visible_websites(directory, short_name) -> list:
    return [n for n in list_websites(directory) if can_see_website(directory, short_name, n)]


def user_websites(user) -> list:
    """The websites `user` may open: all for the db-admin and while reviewing, else the released ones."""
    if not can_view_website(user):
        return []
    directory = get_user_directory(user.username)
    if getattr(user, 'review_as_db_user', ''):
        return list_websites(directory)
    return visible_websites(directory, get_user_suffix(user.username))


# --------------------------------------------------------------------------------------
# Create, rename and delete a website
# --------------------------------------------------------------------------------------

def create_website(user_dir: str, name: str, lock_held: bool = False) -> None:
    """Create the website folder with a starter index.html. Raises FileExistsError if it exists."""
    check_website_name(name)
    with qa.locked(user_dir, lock_held):
        if os.path.exists(fullpath(frontend_dir(user_dir), name)):
            raise FileExistsError(name)
        save_text(user_dir, f'{name}/{INDEX_FILE}', STARTER_HTML)


def rename_website(user_dir: str, old: str, new: str, lock_held: bool = False) -> None:
    """Rename a website; its access entry moves along."""
    check_website_name(old)
    check_website_name(new)
    src, dst = fullpath(frontend_dir(user_dir), old), fullpath(frontend_dir(user_dir), new)
    with qa.locked(user_dir, lock_held):
        if not os.path.isdir(src):
            raise FileNotFoundError(old)
        if os.path.exists(dst):
            raise FileExistsError(new)
        access = load_website_access(user_dir)
        os.rename(src, dst)
        if old in access:
            access[new] = access.pop(old)
        save_website_access(user_dir, access)


def delete_website(user_dir: str, name: str, lock_held: bool = False) -> None:
    """Delete a website. A copy is kept as '<name>_deleted' (replacing an older one)."""
    check_website_name(name)
    path = fullpath(frontend_dir(user_dir), name)
    with qa.locked(user_dir, lock_held):
        if not os.path.isdir(path):
            raise FileNotFoundError(name)
        access = load_website_access(user_dir)
        if os.path.exists(path + qa.DELETED_SUFFIX):
            shutil.rmtree(path + qa.DELETED_SUFFIX)
        os.rename(path, path + qa.DELETED_SUFFIX)
        access.pop(name, None)
        save_website_access(user_dir, access)
