"""
Business logic utilities for API endpoints.
This module contains non-HTTP-related logic extracted from API views.
"""

import json
import os
import shutil
from typing import List, Dict, Tuple, Optional, Any
from sqlite3 import OperationalError
import psutil

from myapp.utils.directories import fullpath, get_directory_tree_with_sizes, get_user_directory, sqllock_get, sqllock_release
from myapp.utils.sqlite_connector import runSql, backup_db, DB_FILE, SQLITE_HEADER
from myapp.utils.diagram import load_json
from myapp.utils.users import get_logged_in_users_count, get_session_details
from myapp.utils.utils import timestamp
from myapp import views_user
from myapp.utils import query_access
from myapp.utils.json_to_sql import ModelAnalyzer
import re

# Constants
SQL_DOUBLE_EXT = '.sql.sql'
SQL_EXT = '.sql'


def build_endpoint_dict(pattern, path: str) -> Dict[str, Optional[str]]:
    """Build an endpoint dictionary from a URL pattern."""
    name = pattern.name if hasattr(pattern, 'name') else None
    return {
        'path': '/' + path.lstrip('^').rstrip('$').replace('\\', ''),
        'name': name
    }


def extract_api_endpoints(url_patterns, prefix: str = '') -> List[Dict[str, Optional[str]]]:
    """Extract API endpoints from URL patterns."""
    endpoints = []
    if prefix != '' and not prefix.startswith('api/'):
        return endpoints
    
    for pattern in url_patterns:
        if hasattr(pattern, 'url_patterns'):
            # This is an included URLconf, recurse into it
            endpoints.extend(extract_api_endpoints(pattern.url_patterns, prefix + str(pattern.pattern)))
        else:
            # This is a regular URL pattern
            path = prefix + str(pattern.pattern)
            if path.startswith('api/'):
                endpoints.append(build_endpoint_dict(pattern, path))
    
    return endpoints


def _sql_filename(filename: str) -> str:
    """Normalize a SQL filename: '.sql.sql' becomes '.sql' and a missing '.sql' is added."""
    filename = filename.replace(SQL_DOUBLE_EXT, SQL_EXT)
    if not filename.endswith(SQL_EXT):
        filename += SQL_EXT
    return filename


def save_sql_file(user_dir: str, filename: str, sql_content: str) -> None:
    """
    Save SQL content to a file in the user's directory.
    The content is written to a temporary file first, so a failing write never empties an existing file.
    
    Args:
        user_dir: User's directory path
        filename: Name of the SQL file
        sql_content: SQL content to save
    
    Raises:
        TypeError: If sql_content is not a string
        Exception: If file cannot be saved
    """
    if not isinstance(sql_content, str):
        raise TypeError("sql_content must be a string")
    path = fullpath(user_dir, _sql_filename(filename))
    tmp_path = path + '.tmp'
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(sql_content)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def read_sql_file(user_dir: str, filename: str) -> str:
    """
    Read SQL content from a file in the user's directory.
    
    Args:
        user_dir: User's directory path
        filename: Name of the SQL file
    
    Returns:
        SQL file content as string
    
    Raises:
        Exception: If file cannot be read
    """
    with open(fullpath(user_dir, _sql_filename(filename)), 'r', encoding='utf-8') as f:
        return f.read()


def sql_file_version(user_dir: str, filename: str) -> str:
    """
    Version of a SQL file (its modification time in ns), used to detect edit conflicts.
    
    Returns:
        The version as string, or '' if the file does not exist
    """
    try:
        return str(os.stat(fullpath(user_dir, _sql_filename(filename))).st_mtime_ns)
    except FileNotFoundError:
        return ''


def delete_sql_file(user_dir: str, filename: str) -> bool:
    """
    Delete a SQL file from the user's directory. A copy is kept as '<name>.sql_deleted'
    (not listed, but part of the ZIP export); it overwrites an older one.
    
    Args:
        user_dir: User's directory path
        filename: Name of the SQL file
    
    Returns:
        True if file was deleted, False if file didn't exist
    
    Raises:
        Exception: If file cannot be deleted
    """
    filepath = fullpath(user_dir, _sql_filename(filename))
    if os.path.exists(filepath):
        os.replace(filepath, filepath + '_deleted')
        return True
    return False


def list_sql_files(user_dir: str) -> List[str]:
    """
    List all SQL files in the user's directory and its folders ('Ordner/Name.sql').
    
    Args:
        user_dir: User's directory path
    
    Returns:
        SQL filenames: first the top-level ones, then folder by folder, each sorted
    
    Raises:
        Exception: If directory cannot be read
    """
    return [name + SQL_EXT for name in query_access.list_queries(user_dir)]


def execute_sql_query(sql: str, username: str) -> Dict[str, Any]:
    """
    Execute a SQL query and return the results.
    
    Args:
        sql: SQL query string
        username: Username for database context
    
    Returns:
        Dictionary with 'columns', 'result', and 'error' keys
    """
    try:
        if not sql:
            return {'columns': [], 'result': [], 'error': 'No SQL provided'}
        
        cursor = runSql(sql, username)
        if cursor and cursor.description:
            columns = [col[0] for col in cursor.description]
            result = cursor.fetchall()
            # Convert rows to lists for JSON
            result_list = [list(r) for r in result]
            return {'columns': columns, 'result': result_list, 'error': None}
        else:
            return {'columns': [], 'result': [], 'error': None}
    except OperationalError as oe:
        print(f"OperationalError in execute_sql_query: {oe}")
        return {'columns': [], 'result': [], 'error': str(oe)}
    except Exception as e:
        print(f"Error in execute_sql_query: {e}")
        return {'columns': [], 'result': [], 'error': str(e)}


def save_database_file(user_dir: str, data: bytes) -> None:
    """
    Save database file from binary data. The old database is backed up first (see backup_db).
    
    Args:
        user_dir: User's directory path
        data: Binary database content
    
    Raises:
        ValueError: If data is not a SQLite database
        Exception: If file cannot be saved
    """
    if not data.startswith(SQLITE_HEADER):
        raise ValueError("Not a SQLite database")
    file_path = os.path.join(user_dir, DB_FILE)
    tmp_path = file_path + '.tmp'
    with open(tmp_path, 'wb') as destination:
        destination.write(data)
    backup_db(user_dir)
    os.replace(tmp_path, file_path)


def read_diagram_json(user_dir: str, filename: str) -> bytes:
    """
    Read diagram JSON file.
    
    Args:
        user_dir: User's directory path
        filename: Name of the JSON file (model.json or editor_model.json)
    
    Returns:
        File content as bytes
    
    Raises:
        FileNotFoundError: If no diagram is saved yet
    """
    with open(os.path.join(user_dir, filename), 'rb') as f:
        return f.read()


def save_diagram_json(user_dir: str, filename: str, data: bytes, process_diagram: bool = False, username: Optional[str] = None) -> None:
    """
    Save diagram JSON file and optionally process it.
    
    Args:
        user_dir: User's directory path
        filename: Name of the JSON file (model.json or editor_model.json)
        data: JSON data as bytes
        process_diagram: Whether to process the diagram (for model.json)
        username: Username (required if process_diagram is True)
    
    Raises:
        Exception: If file cannot be saved
    """
    
    json_string = data.decode('utf-8')
    jsondict = json.loads(json_string)
    jsondict = ModelAnalyzer._renamed_element_ids_to_readble_names(jsondict)
    
    with open(os.path.join(user_dir, filename), 'wb+') as f:
        f.write(json.dumps(jsondict).encode('utf-8'))
    
    if process_diagram and username:
        load_json(data, username)


def collect_system_data() -> Dict[str, Any]:
    """
    Collect comprehensive system information including disk, RAM, CPU, users, and audit logs.
    
    Returns:
        Dictionary containing all system data
    
    Raises:
        Exception: If system data cannot be collected
    """
    print(f"{timestamp()}Collecting system data...")
    
    # Get user databases directory information
    try:
        user_databases_path = os.path.join(os.getcwd(), 'user_databases')
        user_data = get_directory_tree_with_sizes(user_databases_path)
    except Exception as e:
        print(f"Error getting user directory data: {e}")
        user_data = []

    # Get system drive usage
    try:
        if os.name == 'nt':  # Windows
            current_drive = os.path.splitdrive(os.getcwd())[0] + os.sep
            total, used, free = shutil.disk_usage(current_drive)
        else:  # Unix/Linux
            total, used, free = shutil.disk_usage("/")
        
        fullness_percentage = (used / total) * 100
    except Exception as e:
        print(f"Error getting disk usage: {e}")
        total, used, free = 0, 0, 0
        fullness_percentage = 0

    # Convert to GB
    total_gb = round(total / (1024 ** 3), 2)
    used_gb = round(used / (1024 ** 3), 2)
    free_gb = round(free / (1024 ** 3), 2)

    # Get RAM usage
    try:
        ram = psutil.virtual_memory()
        ram_total = round(ram.total / (1024 ** 3), 2)
        ram_used = round(ram.used / (1024 ** 3), 2)
        ram_free = round(ram.available / (1024 ** 3), 2)
        ram_percentage = ram.percent
    except Exception as e:
        print(f"Error getting RAM usage: {e}")
        ram_total = ram_used = ram_free = ram_percentage = 0

    # Get CPU usage
    try:
        cpu_percentage = psutil.cpu_percent(0.5)
    except Exception as e:
        print(f"Error getting CPU usage: {e}")
        cpu_percentage = 0

    # Get logged-in users count
    logged_in_users = get_logged_in_users_count()
    print(f"{timestamp()}Logged in users count: {logged_in_users}")

    # Get detailed session information
    session_details = get_session_details()
    print(session_details)
    
    # Get recent audit logs
    recent_audit_logs = views_user.get_recent_audit_logs()
    
    # Prepare response data
    response_data = {
        'directories': user_data,
        "fullness_percentage": int(round(fullness_percentage, 0)),
        "total_gb": "{:.2f}".format(total_gb),
        "used_gb": "{:.2f}".format(used_gb),
        "free_gb": "{:.2f}".format(free_gb),
        "ram_total": "{:.2f}".format(ram_total),
        "ram_used": "{:.2f}".format(ram_used),
        "ram_free": "{:.2f}".format(ram_free),
        "ram_percentage": int(round(ram_percentage, 0)),
        "cpu_percentage": int(round(cpu_percentage, 0)),
        "logged_in_users": logged_in_users,
        "session_info": session_details,
        "recent_audit_logs": [
            {
                'timestamp': log.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                'username': log.username,
                'action': log.action,
                'action_display': dict(log.ACTION_CHOICES).get(log.action, log.action),
                'ip_address': log.ip_address or 'Unknown',
                'operating_system': log.operating_system or 'Unknown',
                'location': log.location or 'Unknown',
                'session_id': log.session_id or 'Unknown'
            } for log in recent_audit_logs
        ]
    }
    
    return response_data



rotation_counter = 0
def log_and_rotate_system_data(response_data: Dict[str, Any]) -> None:
    """
    Log system data to CSV and perform audit log rotation check.
    
    Args:
        response_data: System data dictionary to log
    """
    # Log data to CSV
    print(f"{timestamp()}Logging resource data to CSV...")
    views_user.log_resource_data_to_csv(response_data)
    print(f"{timestamp()}CSV logging completed.")
    
    # Check for audit log rotation (every 10th call to avoid overhead)
    global rotation_counter
    if rotation_counter == 0:
        try:
            print(f"{timestamp()}Checking audit log rotation...")
            views_user.rotate_audit_logs()
        except Exception as e:
            print(f"{timestamp()}Error during audit log rotation check: {e}")
    rotation_counter = (rotation_counter + 1) % 10



# string literals (kept as they are) or comments (removed)
_LITERAL_OR_COMMENT_RE = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|(--[^\r\n]*)|(/\*.*?\*/)""", re.DOTALL)


def strip_sql_comments(sql: str) -> str:
    """Removes -- and /* */ comments, but not inside '...' or "..." literals."""
    def replace(match):
        if match.group(1) is not None:
            return ''
        if match.group(2) is not None:
            return ' '
        return match.group(0)

    return _LITERAL_OR_COMMENT_RE.sub(replace, sql)


def prepare_included_sql(sql: str) -> str:
    """The SQL of an included query as one line without comments and trailing ';'."""
    sql = strip_sql_comments(sql)
    # replace line break with one whitespace
    # as system independant as possible
    sql = sql.replace('\r\n', ' ').replace('\n', ' ').replace('\r', ' ')
    return sql.strip(' \t;')


MSG_INCLUDE_NOT_FOUND = "Eine eingebundene SQL-Datei wurde nicht gefunden."
MSG_INCLUDE_TOO_DEEP = "Die Subquery-Verschachtelung ist zu tief (Endlosschleife?)."


def resolve_subqueries(sql:str, username:str, max_depth:int = 20) -> str:
    for _ in range(max_depth):
        # names can contain parentheses, but not < or > (keeps the pattern linear)
        ext_files = re.findall(r'<<([^<>]+)>>', sql)
        if not ext_files:
            return sql
        for ext in ext_files:
            ext_path = fullpath(get_user_directory(username), ext.replace('.sql','')+'.sql')
            if os.path.exists(ext_path):
                with open(ext_path, "r") as f:
                    sql = sql.replace(f'<<{ext}>>', prepare_included_sql(f.read()))
            else:
                raise FileNotFoundError(f"Eingebundene SQL-Datei '{ext}.sql' nicht gefunden.")
    raise RecursionError("Maximale Subquery-Verschachtelungstiefe erreicht: " + str(max_depth))


def subquery_error_message(err: Exception) -> str:
    """Fixed message for the user (no exception text) for errors of resolve_subqueries."""
    return MSG_INCLUDE_NOT_FOUND if isinstance(err, FileNotFoundError) else MSG_INCLUDE_TOO_DEEP
