import json
import math
import sqlite3
from django.http import HttpResponse, JsonResponse
from django.urls import get_resolver
from myapp.utils.decorators import is_db_admin, is_global_admin
from myapp.utils.roles import can_use_frontend
from myapp.utils.audit import log_audit_event
from django.contrib.auth.decorators import login_required,user_passes_test
from myapp.utils.directories import get_user_directory, get_user_suffix, sqllock_get, sqllock_release
from myapp.utils import api_utils, frontend_files, query_access, saved_queries
from myapp.utils.placeholders import fill_placeholders, find_inputs, load_dropdowns
from django.views.decorators.http import require_http_methods

MSG_BUSY = "Server busy, please try again"
NO_DIAGRAM_SAVED = "Kein Diagramm gespeichert."
MSG_INVALID_PATH = "Invalid file path"
MSG_NO_QUERY = "Query not found"
MSG_FILE_NOT_FOUND = "File not found"
MSG_SAVED = "File saved successfully"
MSG_BAD_DROPDOWN = "Das SQL eines Dropdowns ist fehlerhaft. Teste es im SQL-Editor."
MSG_FORBIDDEN = "Forbidden"
REASON_MAX_LENGTH = 200  # AuditLog.forced_reason
MSG_BAD_BODY = "Invalid request body"
AUDIT_FORBIDDEN_QUERY = 'FORBIDDEN_QUERY'


def _read_diagram_response(user_dir: str, filename: str) -> HttpResponse:
    """Return the saved diagram, or 404 if none is saved yet (normal for a new project)."""
    try:
        file_content = api_utils.read_diagram_json(user_dir, filename)
    except FileNotFoundError:
        return HttpResponse(NO_DIAGRAM_SAVED, status=404)
    return HttpResponse(file_content, content_type="application/json")


@require_http_methods(['GET'])
def api_endpoints(request) -> HttpResponse:
    """Return a JSON list of all API endpoints."""
    try:
        resolver = get_resolver()
        endpoints = api_utils.extract_api_endpoints(resolver.url_patterns)
        
        # Sort by path for better readability
        endpoints.sort(key=lambda x: x['path'] or '')
        
        return JsonResponse({
            'endpoints': endpoints,
            'count': len(endpoints)
        }, json_dumps_params={'indent': 2})
    except Exception as _:
        return HttpResponse("Could not get endpoints", status=500)

@require_http_methods(['GET', 'POST', 'PUT', 'DELETE'])
@login_required
@user_passes_test(is_db_admin)
def api_sql(request, filename:str) -> HttpResponse:
    """GET reads, PUT creates (409 if it exists), POST saves (409 if the file was changed meanwhile), DELETE removes a SQL file."""
    user_dir = get_user_directory(request.user.username)
    try:
        query_access.check_name(query_access.query_name(filename))
    except ValueError:
        return HttpResponse("Invalid file name", status=400)
    try:
        sqllock_get(user_dir)
    except TimeoutError:
        return HttpResponse(MSG_BUSY, status=503)
    try:
        if request.method == "PUT" or request.method == "POST":
            body_unicode = request.body.decode('utf-8')
            body = json.loads(body_unicode)
            sql = body['sql']
            if not isinstance(sql, str):
                return HttpResponse("sql must be a string", status=400)
            current_version = api_utils.sql_file_version(user_dir, filename)
            if request.method == "PUT" and current_version:
                return HttpResponse("File already exists", status=409)
            if (request.method == "POST" and current_version and 'version' in body
                    and body['version'] != current_version and not body.get('force')):
                return HttpResponse("File was changed meanwhile", status=409)
            api_utils.save_sql_file(user_dir, filename, sql)
            response = HttpResponse(MSG_SAVED, status=200)
            response['X-File-Version'] = api_utils.sql_file_version(user_dir, filename)
            return response

        if request.method == "GET":
            file_content = api_utils.read_sql_file(user_dir, filename)
            response = HttpResponse(file_content, content_type="text/sql", status=200)
            response['X-File-Version'] = api_utils.sql_file_version(user_dir, filename)
            return response
        
        if request.method == "DELETE":
            deleted = api_utils.delete_sql_file(user_dir, filename)
            if deleted:
                query_access.remove_query(user_dir, filename, lock_held=True)  # api_sql holds the lock
                return HttpResponse("File deleted successfully", status=200)
            return HttpResponse(MSG_FILE_NOT_FOUND, status=404)
        
        return HttpResponse("Internal Server Error", status=500)
    except Exception as e:
        print(f"Error: {e}")
        return HttpResponse("Unknown request", status=500)
    finally:
        sqllock_release(user_dir)


@require_http_methods(['POST'])
@login_required
@user_passes_test(is_db_admin)
def api_sql_rename(request) -> HttpResponse:
    """Rename a SQL file. Its visibility for db-users (_zugriff.json) moves along."""
    user_dir = get_user_directory(request.user.username)
    try:
        body = json.loads(request.body.decode('utf-8'))
        query_access.rename_query(user_dir, body['old'], body['new'])
        return HttpResponse("File renamed successfully", status=200)
    except TimeoutError:
        return HttpResponse(MSG_BUSY, status=503)
    except FileNotFoundError:
        return HttpResponse(MSG_FILE_NOT_FOUND, status=404)
    except FileExistsError:
        return HttpResponse("A file with this name already exists", status=409)
    except ValueError:
        return HttpResponse("Invalid file name", status=400)
    except Exception as e:
        print(f"Error in api_sql_rename: {e}")
        return HttpResponse("Internal error while renaming the SQL file.", status=500)


@require_http_methods(['PUT', 'POST', 'DELETE'])
@login_required
@user_passes_test(is_db_admin)
def api_sql_folder(request) -> HttpResponse:
    """PUT {name} creates, POST {old, new} renames, DELETE {name} deletes a folder for SQL files."""
    user_dir = get_user_directory(request.user.username)
    try:
        body = json.loads(request.body.decode('utf-8'))
        if request.method == "PUT":
            query_access.create_folder(user_dir, body['name'])
        elif request.method == "POST":
            query_access.rename_folder(user_dir, body['old'], body['new'])
        else:
            query_access.delete_folder(user_dir, body['name'])
        return HttpResponse("Folder saved successfully", status=200)
    except TimeoutError:
        return HttpResponse(MSG_BUSY, status=503)
    except FileNotFoundError:
        return HttpResponse("Folder not found", status=404)
    except FileExistsError:
        return HttpResponse("A folder with this name already exists", status=409)
    except ValueError:
        return HttpResponse("Invalid folder name", status=400)
    except Exception as e:
        print(f"Error in api_sql_folder: {e}")
        return HttpResponse("Internal error while changing the folder.", status=500)


@require_http_methods(['GET'])
@login_required
@user_passes_test(is_db_admin)
def api_sql_list(request) -> HttpResponse:
    """Return the SQL filenames ('Ordner/Name.sql' for folder queries) and the folders of the current user's directory as JSON."""
    from myapp.utils.directories import sqllock_get
    user_dir = get_user_directory(request.user.username)
    try:
        sqllock_get(user_dir)
        if request.method == "GET":
            query_access.load_access(user_dir, lock_held=True)  # converts an old project once (see query_access)
            files = api_utils.list_sql_files(user_dir)
            return JsonResponse({'files': files, 'folders': query_access.list_folders(user_dir)})
        else:
            return HttpResponse("Method not allowed", status=405)
    except Exception as e:
        print(f"Error in api_sql_list: {e}")
        return HttpResponse("Internal error while listing user's SQL files", status=500)
    finally:
        sqllock_release(user_dir)


@require_http_methods(['POST'])
@login_required
@user_passes_test(is_db_admin)
def api_run_sql(request) -> HttpResponse:
    """Execute provided SQL and return JSON with columns/result or error."""
    try:
        if request.method != 'POST':
            return HttpResponse("Method not allowed", status=405)

        body_unicode = request.body.decode('utf-8')
        body = json.loads(body_unicode)
        sql = body.get('sql', '')
        values = body.get('values')
        if isinstance(values, dict):
            sql = fill_placeholders(sql, values)

        result = api_utils.execute_sql_query(sql, request.user.username)
        
        if result['error'] and not sql:
            return JsonResponse(result, status=400)
        elif result['error']:
            # Determine if it's an operational error (400) or server error (500)
            # For now, treat SQL errors as 400 (bad request)
            return JsonResponse(result, status=400)
        else:
            return JsonResponse(result)
    except Exception as e:
        print(f"Error in api_run_sql: {e}")
        return JsonResponse({'columns': [], 'result': [], 'error': str(e)}, status=500)

@require_http_methods(['POST'])
@login_required
@user_passes_test(is_db_admin)
def api_sql_placeholders(request) -> HttpResponse:
    """Placeholders {name} and {name}[SQL] of the (resolved) SQL: input names and dropdown options."""
    try:
        sql = json.loads(request.body.decode('utf-8')).get('sql', '')
        return JsonResponse({'inputs': find_inputs(sql), 'dropdowns': load_dropdowns(sql, request.user.username)})
    except sqlite3.Error as e:
        # the SQL error of a dropdown is shown to the db-admin on purpose (like in /api/sql/run)
        return JsonResponse({'error': str(e)}, status=400)
    except Exception as e:
        print(f"Error in api_sql_placeholders: {e}")
        return JsonResponse({'error': "Interner Fehler beim Lesen der Platzhalter."}, status=500)

@require_http_methods(['POST'])
@login_required
@user_passes_test(is_db_admin)
def api_upload_db(request) -> HttpResponse:
    user_dir = get_user_directory(request.user.username)
    try:
        if request.method == "POST":
            api_utils.save_database_file(user_dir, request.body)
            return HttpResponse(MSG_SAVED, status=201)
    except ValueError:
        return HttpResponse("Not a SQLite database", status=400)
    except Exception as e:
        print(f"Error: {e}")
        return HttpResponse("Internal error while uploading database.", status=500)
    return HttpResponse("Method Not Allowed", status=405)

@require_http_methods(['GET', 'POST'])
@login_required
@user_passes_test(is_db_admin)
def api_db_diagram_json(request):
    from myapp.utils.directories import sqllock_get
    user_dir = get_user_directory(request.user.username)
    try:
        sqllock_get(user_dir)
        if request.method == "GET":
            return _read_diagram_response(user_dir, 'model.json')
        elif request.method == "POST":
            api_utils.save_diagram_json(user_dir, 'model.json', request.body, 
                                       process_diagram=True, username=request.user.username)
            return HttpResponse("", status=200)
        else:
            return HttpResponse("", status=405)
    except Exception as e:
        print(f"Error: {e}")
        return HttpResponse("Internal error while handling database diagram JSON.", status=500)
    finally:
        sqllock_release(user_dir)
        
        

@require_http_methods(['GET', 'POST'])
@login_required
@user_passes_test(is_db_admin)
def api_editor_diagram_json(request):
    from myapp.utils.directories import sqllock_get
    user_dir = get_user_directory(request.user.username)
    try:
        sqllock_get(user_dir)
        if request.method == "GET":
            return _read_diagram_response(user_dir, 'editor_model.json')
        elif request.method == "POST":
            api_utils.save_diagram_json(user_dir, 'editor_model.json', request.body)
            return HttpResponse("", status=200)
        else:
            return HttpResponse("", status=405)
    except Exception as e:
        print(f"Error: {e}")
        return HttpResponse("Internal error while handling editor diagram JSON.", status=500)
    finally:
        sqllock_release(user_dir)

@require_http_methods(['GET'])
@login_required
@user_passes_test(is_global_admin)
def get_system_data(request) -> HttpResponse:
    from myapp.utils.utils import timestamp
    print(f"{timestamp()}get_system_data endpoint called by {request.user.username}")
    
    try:
        # Collect all system data
        response_data = api_utils.collect_system_data()
        
        # Log data and perform rotation check
        api_utils.log_and_rotate_system_data(response_data)
        
        # Return data as JSON
        return JsonResponse(response_data)
    except Exception as e:
        print(f"{timestamp()}Error in get_system_data: {e}")
        return HttpResponse("Internal error while collecting system data", status=500)

@require_http_methods(['POST'])
@login_required
def api_resolve_subqueries(request) -> HttpResponse:
    try: 
        body_unicode = request.body.decode('utf-8')
        body = json.loads(body_unicode)
        sql = body.get('sql', '')
        sql = api_utils.resolve_subqueries(sql, request.user.username)
        return HttpResponse(sql, content_type="text/sql", status=200)
    except (RecursionError, FileNotFoundError) as err:
        print(f"{type(err).__name__} in resolve_subqueries: {err}")
        return HttpResponse(api_utils.subquery_error_message(err), content_type="text/plain; charset=utf-8", status=400)
    except Exception as e:
        print(f"{timestamp()}Error in resolve_subqueries: {e}")
        return HttpResponse("Internal error while resolving subqueries", status=500)


# --------------------------------------------------------------------------------------
# Files of the project frontend (db-admin only)
# --------------------------------------------------------------------------------------

def _frontend_response(content: str, user_dir: str, path: str) -> HttpResponse:
    response = HttpResponse(content, content_type="text/plain; charset=utf-8", status=200)
    response['X-File-Version'] = frontend_files.file_version(user_dir, path)
    return response


def _frontend_save(request, user_dir: str, path: str) -> HttpResponse:
    """PUT creates (409 if it exists), POST saves (409 if the file was changed meanwhile unless 'force')."""
    try:
        body = json.loads(request.body.decode('utf-8'))
        content = body['content']
    except (ValueError, KeyError, TypeError):
        return HttpResponse(MSG_BAD_BODY, status=400)
    if not isinstance(content, str):
        return HttpResponse("content must be a string", status=400)
    current_version = frontend_files.file_version(user_dir, path)
    if request.method == "PUT" and current_version:
        return HttpResponse("File already exists", status=409)
    if (request.method == "POST" and current_version and 'version' in body
            and body['version'] != current_version and not body.get('force')):
        return HttpResponse("File was changed meanwhile", status=409)
    frontend_files.save_text(user_dir, path, content)
    response = HttpResponse(MSG_SAVED, status=200)
    response['X-File-Version'] = frontend_files.file_version(user_dir, path)
    return response


def _frontend_handle(request, user_dir: str, path: str) -> HttpResponse:
    if request.method in ("PUT", "POST"):
        return _frontend_save(request, user_dir, path)
    if request.method == "GET":
        try:
            return _frontend_response(frontend_files.read_text(user_dir, path), user_dir, path)
        except FileNotFoundError:
            return HttpResponse(MSG_FILE_NOT_FOUND, status=404)
    if frontend_files.delete_file(user_dir, path):
        return HttpResponse("File deleted successfully", status=200)
    return HttpResponse(MSG_FILE_NOT_FOUND, status=404)


@require_http_methods(['GET'])
@login_required
@user_passes_test(is_db_admin)
def api_frontend_list(request) -> HttpResponse:
    """List the websites of the project with their editable files (relative to the website)."""
    return JsonResponse({'websites': frontend_files.list_files(get_user_directory(request.user.username), editable=True)})


@require_http_methods(['PUT', 'POST', 'DELETE'])
@login_required
@user_passes_test(is_db_admin)
def api_frontend_site(request) -> HttpResponse:
    """PUT {name} creates, POST {old, new} renames, DELETE {name} deletes a website."""
    user_dir = get_user_directory(request.user.username)
    try:
        body = json.loads(request.body.decode('utf-8'))
        if request.method == "PUT":
            frontend_files.create_website(user_dir, body['name'])
        elif request.method == "POST":
            frontend_files.rename_website(user_dir, body['old'], body['new'])
        else:
            frontend_files.delete_website(user_dir, body['name'])
        return HttpResponse("Website saved successfully", status=200)
    except TimeoutError:
        return HttpResponse(MSG_BUSY, status=503)
    except FileNotFoundError:
        return HttpResponse("Website not found", status=404)
    except FileExistsError:
        return HttpResponse("A website with this name already exists", status=409)
    except (ValueError, KeyError, TypeError):
        return HttpResponse("Invalid website name", status=400)
    except Exception as e:
        print(f"Error in api_frontend_site: {e}")
        return HttpResponse("Internal error while changing the website.", status=500)


@require_http_methods(['GET', 'POST', 'PUT', 'DELETE'])
@login_required
@user_passes_test(is_db_admin)
def api_frontend(request, filename: str) -> HttpResponse:
    """GET reads, PUT creates (409 if it exists), POST saves (409 if the file was changed meanwhile), DELETE removes a frontend file."""
    user_dir = get_user_directory(request.user.username)
    try:
        frontend_files.check_path(filename, editable=request.method != 'DELETE')  # images can be deleted
    except ValueError:
        return HttpResponse(MSG_INVALID_PATH, status=400)
    try:
        sqllock_get(user_dir)
    except TimeoutError:
        return HttpResponse(MSG_BUSY, status=503)
    try:
        return _frontend_handle(request, user_dir, filename)
    except Exception as e:
        print(f"Error in api_frontend: {e}")
        return HttpResponse("Unknown request", status=500)
    finally:
        sqllock_release(user_dir)


# --------------------------------------------------------------------------------------
# Query API for the project frontend (db-admin and db-users of the project)
# --------------------------------------------------------------------------------------

def _json_value(value):
    """SQLite values as JSON values (BLOBs are not sent, inf and nan become null)."""
    if isinstance(value, bytes):
        return f"<{len(value)} Bytes>"
    if isinstance(value, float) and not math.isfinite(value):
        return None  # inf and nan are no valid JSON
    return value


def _query_forbidden(request, name: str) -> HttpResponse:
    log_audit_event(request.user, AUDIT_FORBIDDEN_QUERY, request, f"Abfrage {name}"[:REASON_MAX_LENGTH])
    return JsonResponse({'error': MSG_FORBIDDEN}, status=403)


def _query_context(request, name):
    """(user_dir, error response) for a query of the viewer; name None = no specific query."""
    if not can_use_frontend(request.user):
        return None, JsonResponse({'error': MSG_FORBIDDEN}, status=403)
    user_dir = get_user_directory(request.user.username)
    if name is None:
        return user_dir, None
    try:
        query_access.check_name(name)
    except ValueError:
        return None, JsonResponse({'error': MSG_NO_QUERY}, status=404)
    if not saved_queries.may_see(user_dir, get_user_suffix(request.user.username), name):
        return None, _query_forbidden(request, name)
    return user_dir, None


@require_http_methods(['GET'])
@login_required
def api_query_list(request) -> HttpResponse:
    """The saved queries the account may run: {'queries': [{'name', 'category', 'label'}]}."""
    user_dir, error = _query_context(request, None)
    if error:
        return error
    queries = []
    for name in saved_queries.list_for_viewer(user_dir, get_user_suffix(request.user.username)):
        category, label = query_access.split_category(name)
        queries.append({'name': name, 'category': category, 'label': label})
    return JsonResponse({'queries': queries})


@require_http_methods(['GET'])
@login_required
def api_query_info(request) -> HttpResponse:
    """The placeholders of a saved query: {'inputs': [...], 'dropdowns': [...]}."""
    name = request.GET.get('name', '')
    user_dir, error = _query_context(request, name)
    if error:
        return error
    try:
        return JsonResponse(saved_queries.query_info(user_dir, request.user.username, name))
    except (ValueError, FileNotFoundError):
        return JsonResponse({'error': MSG_NO_QUERY}, status=404)
    except saved_queries.SUBQUERY_ERRORS as e:
        return JsonResponse({'error': api_utils.subquery_error_message(e)}, status=400)
    except sqlite3.Error as e:  # the SQL of a dropdown fails
        print(f"Error in api_query_info: {e}")
        return JsonResponse({'error': MSG_BAD_DROPDOWN}, status=400)


def _run_values(body) -> dict:
    values = body.get('values', {})
    if not isinstance(values, dict):
        raise ValueError(MSG_BAD_BODY)
    return {str(key): '' if val is None else str(val) for key, val in values.items()}


@require_http_methods(['POST'])
@login_required
def api_query_run(request) -> HttpResponse:
    """Run a saved query: body {'name', 'values': {placeholder: value}} -> {'columns', 'rows', 'error'}."""
    try:
        body = json.loads(request.body.decode('utf-8'))
        name, values = body['name'], _run_values(body)
        if not isinstance(name, str):
            raise ValueError(MSG_BAD_BODY)
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({'error': MSG_BAD_BODY}, status=400)
    user_dir, error = _query_context(request, name)
    if error:
        return error
    try:
        result = saved_queries.run_saved_query(user_dir, request.user.username, name, values)
    except (ValueError, FileNotFoundError):
        return JsonResponse({'error': MSG_NO_QUERY}, status=404)
    result['rows'] = [[_json_value(v) for v in row] for row in result['rows']]
    return JsonResponse(result, status=400 if result['error'] else 200)
