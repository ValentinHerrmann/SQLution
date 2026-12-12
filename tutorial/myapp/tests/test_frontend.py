"""Tests for the project frontend: file storage, file API, serving and the query API.

Like test_access_management.py, this module reuses the fixtures of test_account_management.py and is named
so it is collected before test_coverage.py (which replaces several myapp modules in sys.modules with stubs)."""
import io
import json
import os
import sqlite3
import zipfile

import pytest
from django.contrib.auth.models import User

import myapp.views.api  # noqa: F401  (imported early, see test_access_management.py)
import myapp.views.files  # noqa: F401
import myapp.views.frontend  # noqa: F401
import myapp.views.user_functions  # noqa: F401
from django.apps import apps
from myapp.utils import frontend_files as ff
from myapp.utils import query_access as qa

from test_access_management import create_db_users, project_dir, student, write_query  # noqa: F401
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

INDEX = '<h1>Hallo</h1>'


def put(client, path, content, method='put', **extra):
    body = {'content': content, **extra}
    return getattr(client, method)(f'/api/website/{path}', data=json.dumps(body), content_type='application/json')


def make_db(directory):
    with sqlite3.connect(os.path.join(directory, 'datenbank.db')) as con:
        con.execute('CREATE TABLE IF NOT EXISTS t(id INTEGER PRIMARY KEY, name TEXT)')
        con.execute("INSERT OR REPLACE INTO t VALUES (1, 'Anna'), (2, 'Ben')")


def run(client, name, values=None):
    return client.post('/api/query/run', data=json.dumps({'name': name, 'values': values or {}}),
                       content_type='application/json')


@pytest.fixture
def leser(student):
    """A db-user of the project of `student`, who may see the query 'Frei' but not 'Geheim'."""
    directory = project_dir(student)
    make_db(directory)
    write_query(directory, 'Frei', 'SELECT id, name FROM t ORDER BY id')
    write_query(directory, 'Geheim', 'SELECT 1')
    qa.save_access(directory, {'Frei': qa.ALL})
    create_db_users(student, ['leser'])
    return User.objects.get(username='gruppe1_leser')


# --------------------------------------------------------------------------------------
# Paths and storage
# --------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', ['', '/index.html', 'a\\b.html', '../x.html', 'a/../x.html', 'a//b.html', './x.html',
                                  '.hidden.html', 'css/.x.css', 'a.exe', 'noext', 'x.html.bak', 'logo.png'])
def test_check_path_rejects(path):
    with pytest.raises(ValueError):
        ff.check_path(path)


@pytest.mark.parametrize('path', ['index.html', 'css/style.css', 'js/a/b.js', 'data.JSON', 'a.txt'])
def test_check_path_accepts(path):
    assert ff.check_path(path) == path


def test_images_are_served_but_not_edited():
    assert ff.check_path('logo.png', editable=False) == 'logo.png'
    assert ff.content_type('logo.png') == 'image/png'
    assert ff.content_type('a.js') == 'text/javascript; charset=utf-8'
    with pytest.raises(ValueError):
        ff.check_path('a.sql', editable=False)


def test_storage_roundtrip(tmp_path):
    user_dir = str(tmp_path) + '/'
    assert ff.list_files(user_dir) == []
    assert ff.file_version(user_dir, 'css/a.css') == ''
    ff.save_text(user_dir, 'css/a.css', 'body {}')
    ff.save_text(user_dir, 'index.html', INDEX)
    (tmp_path / '~website' / 'logo.png').write_bytes(b'x')
    (tmp_path / '~website' / '.secret.html').write_text('x')
    assert ff.list_files(user_dir) == ['css/a.css', 'index.html', 'logo.png']
    assert ff.list_files(user_dir, editable=True) == ['css/a.css', 'index.html']
    assert ff.read_text(user_dir, 'css/a.css') == 'body {}'
    assert ff.file_version(user_dir, 'css/a.css') != ''
    assert ff.delete_file(user_dir, 'css/a.css')
    assert not ff.delete_file(user_dir, 'css/a.css')
    with pytest.raises(TypeError):
        ff.save_text(user_dir, 'a.txt', b'bytes')


def test_website_folder_is_no_sql_folder(student):
    directory = project_dir(student)
    with pytest.raises(ValueError):
        qa.check_folder('~website')
    write_query(directory, 'Top')
    ff.save_text(directory, 'index.html', INDEX)
    os.makedirs(os.path.join(directory, '~website'), exist_ok=True)
    with open(os.path.join(directory, '~website', 'Versteckt.sql'), 'w') as f:
        f.write('SELECT 1')
    assert qa.list_queries(directory) == ['Top']
    assert '~website' not in qa.list_folders(directory)
    response = client_for(student).get('/api/sql/list')
    assert 'Versteckt' not in response.content.decode()


def test_sql_folder_named_frontend_works(student):
    directory = project_dir(student)
    qa.create_folder(directory, 'frontend')
    write_query(directory, 'frontend/Liste')
    ff.save_text(directory, 'index.html', INDEX)
    assert 'frontend' in qa.list_folders(directory)
    assert 'frontend/Liste' in qa.list_queries(directory)
    assert 'frontend/Liste.sql' in json.loads(client_for(student).get('/api/sql/list').content)['files']
    assert ff.list_files(directory) == ['index.html']


# --------------------------------------------------------------------------------------
# File API
# --------------------------------------------------------------------------------------

def test_file_api_crud_and_conflicts(student):
    c = client_for(student)
    assert json.loads(c.get('/api/website/list').content) == {'files': []}

    response = put(c, 'index.html', INDEX)
    assert response.status_code == 200
    version = response['X-File-Version']
    assert version
    assert put(c, 'index.html', 'neu').status_code == 409  # PUT creates only

    response = c.get('/api/website/index.html')
    assert response.content.decode() == INDEX
    assert response['X-File-Version'] == version

    assert put(c, 'index.html', 'v2', method='post', version=version).status_code == 200
    assert put(c, 'index.html', 'v3', method='post', version='1').status_code == 409
    assert c.get('/api/website/index.html').content.decode() == 'v2'
    assert put(c, 'index.html', 'v3', method='post', version='1', force=True).status_code == 200
    assert put(c, 'css/s.css', 'a{}', method='post').status_code == 200  # POST creates, too

    assert json.loads(c.get('/api/website/list').content)['files'] == ['css/s.css', 'index.html']
    assert c.delete('/api/website/index.html').status_code == 200
    assert c.delete('/api/website/index.html').status_code == 404
    assert c.get('/api/website/index.html').status_code == 404


def test_file_api_validation(student):
    c = client_for(student)
    for path in ['x.exe', '.hidden.html', 'logo.png']:
        assert put(c, path, 'x').status_code == 400
    assert c.get('/api/website/..%2Fx.html').status_code in (400, 404)
    assert c.put('/api/website/a.html', data='no json', content_type='application/json').status_code == 400
    assert put(c, 'a.html', 5).status_code == 400
    assert not os.path.exists(os.path.join(project_dir(student), '~website', 'a.html'))


def test_file_api_is_for_db_admins_only(student, leser, teacher):
    for user in (leser, teacher):
        c = client_for(user)
        assert c.get('/api/website/list').status_code == 302
        assert put(c, 'index.html', 'x').status_code == 302
    assert not os.path.exists(os.path.join(project_dir(student), '~website'))
    from django.test import Client
    assert Client().get('/api/website/list').status_code == 302


def test_zip_roundtrip_keeps_frontend(student):
    c = client_for(student)
    put(c, 'index.html', INDEX)
    put(c, 'css/s.css', 'a{}')
    data = c.get('/download_zip/').content
    assert '~website/index.html' in zipfile.ZipFile(io.BytesIO(data)).namelist()

    os.remove(os.path.join(project_dir(student), '~website', 'index.html'))
    c.post('/upload_zip/', {'zip_file': io.BytesIO(data)})
    assert ff.read_text(project_dir(student), 'index.html') == INDEX
    assert ff.read_text(project_dir(student), 'css/s.css') == 'a{}'


# --------------------------------------------------------------------------------------
# Serving
# --------------------------------------------------------------------------------------

def test_serving_own_project(student, leser):
    ff.save_text(project_dir(student), 'index.html', INDEX)
    ff.save_text(project_dir(student), 'js/app.js', 'var a;')
    for user in (student, leser):  # the db-user works on the same project
        c = client_for(user)
        response = c.get('/website/')
        assert response.status_code == 200
        assert response.content.decode() == INDEX
        assert response['Content-Type'] == 'text/html; charset=utf-8'
        assert response['X-Content-Type-Options'] == 'nosniff'
        assert c.get('/website/index.html').status_code == 200
        assert c.get('/website/js/app.js')['Content-Type'] == 'text/javascript; charset=utf-8'


def test_serving_missing_and_bad_files_is_404(student):
    directory = project_dir(student)
    ff.save_text(directory, 'index.html', INDEX)
    os.makedirs(os.path.join(directory, '~website', 'sub'))
    with open(os.path.join(directory, '~website', 'run.exe'), 'w') as f:
        f.write('x')
    with open(os.path.join(directory, '~website', '.env.txt'), 'w') as f:
        f.write('x')
    c = client_for(student)
    for path in ['nix.html', 'run.exe', '.env.txt', 'sub.html', '../datenbank.db', 'sub/', '%2e%2e/datenbank.db']:
        assert c.get('/website/' + path).status_code == 404, path
    assert c.get('/website/datenbank.db').status_code == 404


def test_other_projects_frontend_is_not_reachable(student, teacher):
    create(teacher, ['gruppe2'])
    other = User.objects.get(username='gruppe2_admin')
    ff.save_text(project_dir(other), 'index.html', 'GEHEIM')
    ff.save_text(project_dir(student), 'index.html', INDEX)
    response = client_for(student).get('/website/')
    assert response.content.decode() == INDEX
    assert client_for(student).get('/website/..%2Fgruppe2%2F~website%2Findex.html').status_code == 404


def test_serving_requires_login(student):
    from django.test import Client
    assert Client().get('/website/').status_code == 302
    assert Client().get('/api/query/list').status_code == 302


def test_group_admin_and_global_admin_get_403_review_may_view(student, teacher, admin, leser):
    ff.save_text(project_dir(student), 'index.html', INDEX)
    for user in (teacher, admin):
        c = client_for(user)
        assert c.get('/website/').status_code == 403
        assert c.get('/api/query/list').status_code == 403
        assert run(c, 'Frei').status_code == 403
    # a group admin reviewing a db-user (middleware sets the flag on the user)
    from django.test import RequestFactory
    from myapp.views import api as api_view
    from myapp.views import frontend as frontend_view
    request = RequestFactory().get('/website/')
    request.user = student
    request.user.review_as_db_user = 'leser'
    assert frontend_view.frontend_file(request).status_code == 200  # may be viewed
    query_request = RequestFactory().get('/api/query/list')
    query_request.user = student
    assert api_view.api_query_list(query_request).status_code == 403  # but not used


# --------------------------------------------------------------------------------------
# Query API
# --------------------------------------------------------------------------------------

def test_query_list_for_admin_and_db_user(student, leser):
    write_query(project_dir(student), 'Kunden/Liste')
    admin_list = json.loads(client_for(student).get('/api/query/list').content)['queries']
    assert {'name': 'Kunden/Liste', 'category': 'Kunden', 'label': 'Liste'} in admin_list
    assert {'name': 'Geheim', 'category': '', 'label': 'Geheim'} in admin_list
    user_list = json.loads(client_for(leser).get('/api/query/list').content)['queries']
    assert user_list == [{'name': 'Frei', 'category': '', 'label': 'Frei'}]


def test_query_info(student, leser):
    write_query(project_dir(student), 'Suche', "SELECT * FROM t WHERE name={Name} AND id={Id}[SELECT id FROM t]")
    c = client_for(student)
    info = json.loads(c.get('/api/query/info?name=Suche').content)
    assert info['inputs'] == ['Name']
    assert info['dropdowns'] == [{'name': 'Id', 'options': [{'value': '1', 'label': '1'}, {'value': '2', 'label': '2'}]}]
    assert c.get('/api/query/info?name=Nix').status_code == 404
    assert c.get('/api/query/info?name=..%2Fx').status_code == 404
    assert c.get('/api/query/info').status_code == 404
    assert client_for(leser).get('/api/query/info?name=Geheim').status_code == 403


def test_query_run_for_admin_and_db_user(student, leser):
    for user in (student, leser):
        response = run(client_for(user), 'Frei')
        assert response.status_code == 200
        assert json.loads(response.content) == {'columns': ['id', 'name'], 'rows': [[1, 'Anna'], [2, 'Ben']], 'error': ''}
    assert run(client_for(student), 'Geheim').status_code == 200


def test_query_run_fills_placeholders(student):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Suche', "SELECT name FROM t WHERE name='{Name}'")
    result = json.loads(run(client_for(student), 'Suche', {'Name': 'Ben'}).content)
    assert result['rows'] == [['Ben']]


def test_query_run_errors(student):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Kaputt', 'SELECT * FROM gibtsnicht')
    write_query(project_dir(student), 'Sub', 'SELECT * FROM (<<Gibtsnicht>>)')
    write_query(project_dir(student), 'Blob', "SELECT x'0102' AS b")
    c = client_for(student)
    response = run(c, 'Kaputt')
    assert response.status_code == 400
    assert 'gibtsnicht' in json.loads(response.content)['error']
    assert run(c, 'Sub').status_code == 400
    assert run(c, 'Nix').status_code == 404
    assert run(c, '../datenbank').status_code == 404
    assert json.loads(run(c, 'Blob').content)['rows'] == [['<2 Bytes>']]
    assert c.post('/api/query/run', data='kein json', content_type='application/json').status_code == 400
    assert c.post('/api/query/run', data='{"name": "Frei", "values": 5}', content_type='application/json').status_code == 400
    assert c.get('/api/query/run').status_code == 405


def test_forbidden_query_is_audited_without_logout(student, leser):
    c = client_for(leser)
    assert run(c, 'Geheim').status_code == 403
    entry = apps.get_model('myapp', 'AuditLog').objects.get(action='FORBIDDEN_QUERY')
    assert entry.username == 'gruppe1_leser'
    assert 'Geheim' in entry.forced_reason
    assert c.get('/api/query/list').status_code == 200  # still logged in


def test_user_functions_execute_still_works(student, leser):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Suche', "SELECT name FROM t WHERE name='{Name}'")
    c = client_for(student)
    response = c.post('/user_functions/execute/?file=Suche', {'input_Name': 'Ben'})
    assert response.status_code == 200
    assert 'Ben' in response.content.decode()
    assert 'Anna' in client_for(leser).get('/user_functions/execute/?file=Frei').content.decode()


def test_serving_below_a_file_is_404(student):
    ff.save_text(project_dir(student), 'index.html', INDEX)
    assert client_for(student).get('/website/index.html/x.html').status_code == 404


def test_image_is_not_listed_for_editing_but_can_be_deleted(student):
    c = client_for(student)
    put(c, 'index.html', INDEX)
    image = os.path.join(project_dir(student), '~website', 'logo.png')
    with open(image, 'wb') as f:
        f.write(b'x')
    assert json.loads(c.get('/api/website/list').content)['files'] == ['index.html']
    assert c.get('/api/website/logo.png').status_code == 400
    assert c.delete('/api/website/logo.png').status_code == 200
    assert not os.path.exists(image)
    assert c.delete('/api/website/logo.png').status_code == 404


def test_query_with_infinite_value_is_valid_json(student):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Unendlich', 'SELECT 1e999 AS x, -1e999 AS y')
    response = run(client_for(student), 'Unendlich')
    assert response.status_code == 200
    assert json.loads(response.content)['rows'] == [[None, None]]
    assert 'Infinity' not in response.content.decode()


def test_fullpath_refuses_sibling_folder():
    from myapp.utils.directories import fullpath
    assert fullpath('x/abc', 'a.sql') == os.path.join('x', 'abc', 'a.sql')
    assert fullpath('x/abc/', '') == os.path.join('x', 'abc')
    with pytest.raises(Exception):
        fullpath('x/abc', '../abcd/a.sql')


def test_user_functions_execute_refuses_invalid_name(student, leser):
    for user in (student, leser):
        response = client_for(user).get('/user_functions/execute/?file=../x')
        assert response.status_code == 400
        assert 'Ungültiger Abfragename.' in response.content.decode()


def test_forbidden_query_reason_is_truncated(student, leser):
    assert run(client_for(leser), 'Geheim' + 'x' * 300).status_code == 403
    entry = apps.get_model('myapp', 'AuditLog').objects.get(action='FORBIDDEN_QUERY')
    assert len(entry.forced_reason) == 200
