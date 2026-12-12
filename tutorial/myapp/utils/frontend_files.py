"""The own frontend (HTML/CSS/JS) of a project, stored in '<project>/~website/'.

The db-admin edits the files in the IDE; SQLution serves them at '/website/<path>'.
"""
import os

from myapp.utils.directories import fullpath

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


def frontend_dir(user_dir: str) -> str:
    return fullpath(user_dir, WEBSITE_FOLDER)


def content_type(path: str) -> str:
    """The content type of a (checked) path."""
    return SERVE_TYPES[os.path.splitext(path)[1].lower()]


def check_path(path: str, editable: bool = True) -> str:
    """Raises ValueError if `path` (relative, with '/') is no file of the frontend folder."""
    if not path or path.startswith('/') or '\\' in path:
        raise ValueError(f"Invalid path: {path!r}")
    if any(segment == '' or segment.startswith('.') for segment in path.split('/')):
        raise ValueError(f"Invalid path: {path!r}")
    types = EDIT_TYPES if editable else SERVE_TYPES
    if os.path.splitext(path)[1].lower() not in types:
        raise ValueError(f"File type not allowed: {path!r}")
    return path


def _file(user_dir: str, path: str, editable: bool = True) -> str:
    return fullpath(frontend_dir(user_dir), check_path(path, editable))


def list_files(user_dir: str, editable: bool = False) -> list:
    """Relative paths ('css/style.css') of all files that can be served (editable=True: only the editable ones), sorted."""
    base = frontend_dir(user_dir)
    found = []
    for root, _dirs, files in os.walk(base):
        for name in files:
            relative = os.path.relpath(os.path.join(root, name), base).replace(os.sep, '/')
            try:
                check_path(relative, editable=editable)
            except ValueError:
                continue  # temp files, dotfiles, other types
            found.append(relative)
    return sorted(found)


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
