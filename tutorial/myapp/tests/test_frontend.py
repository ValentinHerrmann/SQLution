"""Tests for the project frontend: file storage, file API, serving and the query API.

Like test_access_management.py, this module reuses the fixtures of test_account_management.py and is named
so it is collected before test_coverage.py (which replaces several myapp modules in sys.modules with stubs)."""
import html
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
from myapp.utils import saved_queries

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
SITE = 'seite'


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

@pytest.mark.parametrize('path', ['', '/seite/index.html', 'seite\\b.html', '../x.html', 'seite/../x.html', 'seite//b.html',
                                  './x.html', 'seite/.hidden.html', 'seite/css/.x.css', 'seite/a.exe', 'seite/noext',
                                  'seite/x.html.bak', 'seite/logo.png', 'index.html', 'logo.png',  # root level: no website
                                  '~website/x.html', 'seite_deleted/x.html', '.seite/x.html'])
def test_check_path_rejects(path):
    with pytest.raises(ValueError):
        ff.check_path(path)


@pytest.mark.parametrize('path', ['seite/index.html', 'seite/css/style.css', 'seite/js/a/b.js', 'seite/data.JSON', 'a b/a.txt'])
def test_check_path_accepts(path):
    assert ff.check_path(path) == path


def test_images_are_served_but_not_edited():
    assert ff.check_path('seite/logo.png', editable=False) == 'seite/logo.png'
    assert ff.content_type('seite/logo.png') == 'image/png'
    assert ff.content_type('a.js') == 'text/javascript; charset=utf-8'
    with pytest.raises(ValueError):
        ff.check_path('seite/a.sql', editable=False)


def test_storage_roundtrip(tmp_path):
    user_dir = str(tmp_path) + '/'
    assert ff.list_files(user_dir) == []
    assert ff.file_version(user_dir, 'seite/css/a.css') == ''
    ff.save_text(user_dir, 'seite/css/a.css', 'body {}')
    ff.save_text(user_dir, 'seite/index.html', INDEX)
    (tmp_path / '~website' / 'seite' / 'logo.png').write_bytes(b'x')
    (tmp_path / '~website' / 'seite' / '.secret.html').write_text('x')
    assert ff.list_files(user_dir) == [{'name': 'seite', 'files': ['css/a.css', 'index.html', 'logo.png']}]
    assert ff.list_files(user_dir, editable=True) == [{'name': 'seite', 'files': ['css/a.css', 'index.html']}]
    assert ff.read_text(user_dir, 'seite/css/a.css') == 'body {}'
    assert ff.file_version(user_dir, 'seite/css/a.css') != ''
    assert ff.delete_file(user_dir, 'seite/css/a.css')
    assert not ff.delete_file(user_dir, 'seite/css/a.css')
    with pytest.raises(TypeError):
        ff.save_text(user_dir, 'seite/a.txt', b'bytes')
    with pytest.raises(ValueError):
        ff.save_text(user_dir, 'root.txt', 'x')  # no website


def test_website_folder_is_no_sql_folder(student):
    directory = project_dir(student)
    with pytest.raises(ValueError):
        qa.check_folder('~website')
    write_query(directory, 'Top')
    ff.save_text(directory, 'seite/index.html', INDEX)
    with open(os.path.join(directory, '~website', 'seite', 'Versteckt.sql'), 'w') as f:
        f.write('SELECT 1')
    assert qa.list_queries(directory) == ['Top']
    assert '~website' not in qa.list_folders(directory)
    response = client_for(student).get('/api/sql/list')
    assert 'Versteckt' not in response.content.decode()


def test_sql_folder_named_frontend_works(student):
    directory = project_dir(student)
    qa.create_folder(directory, 'frontend')
    write_query(directory, 'frontend/Liste')
    ff.save_text(directory, 'seite/index.html', INDEX)
    assert 'frontend' in qa.list_folders(directory)
    assert 'frontend/Liste' in qa.list_queries(directory)
    assert 'frontend/Liste.sql' in json.loads(client_for(student).get('/api/sql/list').content)['files']
    assert ff.list_files(directory) == [{'name': 'seite', 'files': ['index.html']}]


# --------------------------------------------------------------------------------------
# File API
# --------------------------------------------------------------------------------------

def test_file_api_crud_and_conflicts(student):
    c = client_for(student)
    assert json.loads(c.get('/api/website/list').content) == {'websites': []}

    response = put(c, 'seite/index.html', INDEX)
    assert response.status_code == 200
    version = response['X-File-Version']
    assert version
    assert put(c, 'seite/index.html', 'neu').status_code == 409  # PUT creates only

    response = c.get('/api/website/seite/index.html')
    assert response.content.decode() == INDEX
    assert response['X-File-Version'] == version

    assert put(c, 'seite/index.html', 'v2', method='post', version=version).status_code == 200
    assert put(c, 'seite/index.html', 'v3', method='post', version='1').status_code == 409
    assert c.get('/api/website/seite/index.html').content.decode() == 'v2'
    assert put(c, 'seite/index.html', 'v3', method='post', version='1', force=True).status_code == 200
    assert put(c, 'seite/css/s.css', 'a{}', method='post').status_code == 200  # POST creates, too

    assert json.loads(c.get('/api/website/list').content) == {'websites': [{'name': 'seite', 'files': ['css/s.css', 'index.html']}]}
    assert c.delete('/api/website/seite/index.html').status_code == 200
    assert c.delete('/api/website/seite/index.html').status_code == 404
    assert c.get('/api/website/seite/index.html').status_code == 404


def test_file_api_validation(student):
    c = client_for(student)
    for path in ['seite/x.exe', 'seite/.hidden.html', 'seite/logo.png', 'root.html']:
        assert put(c, path, 'x').status_code == 400
    assert c.get('/api/website/..%2Fx.html').status_code in (400, 404)
    assert c.put('/api/website/seite/a.html', data='no json', content_type='application/json').status_code == 400
    assert put(c, 'seite/a.html', 5).status_code == 400
    assert not os.path.exists(os.path.join(project_dir(student), '~website', 'seite', 'a.html'))


def test_file_api_is_for_db_admins_only(student, leser, teacher):
    for user in (leser, teacher):
        c = client_for(user)
        assert c.get('/api/website/list').status_code == 302
        assert put(c, 'seite/index.html', 'x').status_code == 302
    assert not os.path.exists(os.path.join(project_dir(student), '~website'))
    from django.test import Client
    assert Client().get('/api/website/list').status_code == 302


def test_zip_roundtrip_keeps_frontend(student):
    c = client_for(student)
    put(c, 'seite/index.html', INDEX)
    put(c, 'seite/css/s.css', 'a{}')
    data = c.get('/download_zip/').content
    assert '~website/seite/index.html' in zipfile.ZipFile(io.BytesIO(data)).namelist()

    os.remove(os.path.join(project_dir(student), '~website', 'seite', 'index.html'))
    c.post('/upload_zip/', {'zip_file': io.BytesIO(data)})
    assert ff.read_text(project_dir(student), 'seite/index.html') == INDEX
    assert ff.read_text(project_dir(student), 'seite/css/s.css') == 'a{}'


# --------------------------------------------------------------------------------------
# Serving
# --------------------------------------------------------------------------------------

def release(directory, site, who):
    ff.save_website_access(directory, {**ff.load_website_access(directory), site: who})


@pytest.fixture
def sites(student, leser):
    """Websites 'frei' (released to leser), 'geheim' (nobody) and 'alle' ('*') in the project of `student`."""
    directory = project_dir(student)
    for name in ('frei', 'geheim', 'alle'):
        ff.save_text(directory, f'{name}/index.html', INDEX + name)
        ff.save_text(directory, f'{name}/js/app.js', 'var a;')
    release(directory, 'frei', ['leser'])
    release(directory, 'alle', qa.ALL)
    return directory


def test_serving_released_website(student, leser, sites):
    c = client_for(leser)
    response = c.get('/website/frei/')
    assert response.status_code == 200
    assert response.content.decode() == INDEX + 'frei'
    assert response['Content-Type'] == 'text/html; charset=utf-8'
    assert response['X-Content-Type-Options'] == 'nosniff'
    assert c.get('/website/frei/index.html').status_code == 200
    assert c.get('/website/frei/js/app.js')['Content-Type'] == 'text/javascript; charset=utf-8'
    assert c.get('/website/alle/').status_code == 200  # '*'


def test_unreleased_website_and_its_assets_are_403(student, leser, sites):
    c = client_for(leser)
    assert c.get('/website/geheim/').status_code == 403
    assert c.get('/website/geheim/index.html').status_code == 403
    assert c.get('/website/geheim/js/app.js').status_code == 403
    assert c.get('/website/geheim').status_code == 302  # the redirect gives nothing away


def test_db_admin_and_review_see_all_websites(student, sites):
    c = client_for(student)
    for name in ('frei', 'geheim', 'alle'):
        assert c.get(f'/website/{name}/').status_code == 200
    from django.test import RequestFactory
    from myapp.views import frontend as frontend_view
    request = RequestFactory().get('/website/geheim/')
    request.user = student
    request.user.review_as_db_user = 'leser'
    assert frontend_view.frontend_file(request, 'geheim').status_code == 200


def test_review_serves_websites_without_scripts(student, sites):
    from django.test import RequestFactory
    from myapp.views import frontend as frontend_view
    request = RequestFactory().get('/website/geheim/')
    request.user = student
    assert 'Content-Security-Policy' not in frontend_view.frontend_file(request, 'geheim')
    request.user.review_as_db_user = 'leser'
    csp = frontend_view.frontend_file(request, 'geheim')['Content-Security-Policy']
    assert csp == "script-src 'none'; object-src 'none'"


def test_db_user_gets_no_review_csp(leser, sites):
    assert 'Content-Security-Policy' not in client_for(leser).get('/website/frei/')


def test_unknown_website_and_file_is_404(student, sites):
    c = client_for(student)
    assert c.get('/website/nix/').status_code == 404
    assert c.get('/website/frei/nix.html').status_code == 404
    assert c.get('/website/frei/sub.html').status_code == 404
    assert c.get('/website/frei/index.html/x.html').status_code == 404
    assert c.get('/website/frei_deleted/').status_code == 404
    assert c.get('/website/frei/../geheim/index.html').status_code in (301, 404)


def test_serving_bad_files_is_404(student):
    directory = project_dir(student)
    ff.save_text(directory, 'seite/index.html', INDEX)
    for name in ('run.exe', '.env.txt'):
        with open(os.path.join(directory, '~website', 'seite', name), 'w') as f:
            f.write('x')
    c = client_for(student)
    for path in ['run.exe', '.env.txt', '../datenbank.db', 'sub/', '%2e%2e/datenbank.db']:
        assert c.get('/website/seite/' + path).status_code == 404, path
    assert c.get('/website/index.html/').status_code == 404  # no website of this name


def test_website_without_slash_redirects(student, sites):
    response = client_for(student).get('/website/frei')
    assert response.status_code == 302
    assert response['Location'] == '/website/frei/'


def test_website_redirect_rejects_invalid_names(student, sites):
    c = client_for(student)
    for name in ['~x', 'a_deleted']:
        assert c.get('/website/' + name).status_code == 404, name


def test_website_list_shows_only_visible_websites(student, leser, sites):
    content = client_for(leser).get('/website/').content.decode()
    assert 'href="/website/frei/"' in content
    assert 'href="/website/alle/"' in content
    assert '/website/geheim/' not in content
    admin_content = client_for(student).get('/website/').content.decode()
    assert '/website/geheim/' in admin_content


def test_website_list_hint_without_websites(student, leser):
    content = client_for(leser).get('/website/').content.decode()
    assert 'Für dich ist noch keine Website freigegeben.' in content


def test_other_projects_frontend_is_not_reachable(student, teacher):
    create(teacher, ['gruppe2'])
    other = User.objects.get(username='gruppe2_admin')
    ff.save_text(project_dir(other), 'seite/index.html', 'GEHEIM')
    ff.save_text(project_dir(student), 'seite/index.html', INDEX)
    assert client_for(student).get('/website/seite/').content.decode() == INDEX
    assert client_for(student).get('/website/..%2Fgruppe2%2F~website%2Fseite%2Findex.html').status_code == 404


def test_serving_requires_login(student):
    from django.test import Client
    assert Client().get('/website/').status_code == 302
    assert Client().get('/website/seite/').status_code == 302
    assert Client().get('/api/query/list').status_code == 302


def test_group_admin_and_global_admin_get_403(student, teacher, admin, leser, sites):
    for user in (teacher, admin):
        c = client_for(user)
        assert c.get('/website/').status_code == 403
        assert c.get('/website/frei/').status_code == 403
        assert c.get('/api/query/list').status_code == 403
        assert run(c, 'Frei').status_code == 403
    from django.test import RequestFactory
    from myapp.views import api as api_view
    query_request = RequestFactory().get('/api/query/list')
    query_request.user = student
    query_request.user.review_as_db_user = 'leser'
    assert api_view.api_query_list(query_request).status_code == 403  # reviewing: viewed, but not used


# --------------------------------------------------------------------------------------
# Websites: create, rename, delete, access
# --------------------------------------------------------------------------------------

def site_call(client, method, **body):
    return getattr(client, method)('/api/website/site', data=json.dumps(body), content_type='application/json')


def test_website_name_validation():
    for name in ('', 'a/b', 'a\\b', '~x', '.x', 'x_deleted', 'SQL-Dump'):
        with pytest.raises(ValueError):
            ff.check_website_name(name)
    assert ff.check_website_name('Meine Seite') == 'Meine Seite'


def test_create_rename_delete_website_with_access(tmp_path):
    user_dir = str(tmp_path) + '/'
    ff.create_website(user_dir, 'a')
    assert 'SQLution' in ff.read_text(user_dir, 'a/js/app.js')
    with pytest.raises(FileExistsError):
        ff.create_website(user_dir, 'a')
    ff.save_website_access(user_dir, {'a': ['leser'], 'weg': qa.ALL})
    assert ff.load_website_access(user_dir) == {'a': ['leser']}  # unknown website dropped

    ff.rename_website(user_dir, 'a', 'b')
    assert ff.list_websites(user_dir) == ['b']
    assert ff.load_website_access(user_dir) == {'b': ['leser']}
    with pytest.raises(FileNotFoundError):
        ff.rename_website(user_dir, 'a', 'c')
    ff.create_website(user_dir, 'c')
    with pytest.raises(FileExistsError):
        ff.rename_website(user_dir, 'b', 'c')

    ff.delete_website(user_dir, 'b')
    assert ff.list_websites(user_dir) == ['c']  # 'b_deleted' is not listed
    assert os.path.isfile(tmp_path / '~website' / 'b_deleted' / 'index.html')
    assert ff.load_website_access(user_dir) == {}
    ff.create_website(user_dir, 'b')
    ff.delete_website(user_dir, 'b')  # replaces the older copy
    with pytest.raises(FileNotFoundError):
        ff.delete_website(user_dir, 'b')


def test_create_website_copies_starter_files(tmp_path):
    user_dir = str(tmp_path) + '/'
    ff.create_website(user_dir, 'a')
    for path in ('index.html', 'css/style.css', 'js/app.js', 'img/logo.svg'):
        assert os.path.isfile(tmp_path / '~website' / 'a' / path), path
    assert [site['files'] for site in ff.list_files(user_dir, editable=True)] == [
        ['css/style.css', 'index.html', 'js/app.js']]  # the logo is served only
    assert 'img/logo.svg' in ff.list_files(user_dir)[0]['files']


def test_website_helper_js(student, leser):
    for user in (student, leser):
        response = client_for(user).get('/website/~sqlution.js')
        assert response.status_code == 200
        assert response['Content-Type'] == 'text/javascript; charset=utf-8'
        assert response['X-Content-Type-Options'] == 'nosniff'
        assert b'SQLution' in response.content
    from django.test import Client
    assert Client().get('/website/~sqlution.js').status_code == 302


def test_website_cannot_be_named_like_the_helper(student):
    with pytest.raises(ValueError):
        ff.create_website(project_dir(student), '~sqlution.js')


def test_website_access_helpers(tmp_path):
    user_dir = str(tmp_path) + '/'
    for name in ('a', 'b', 'c'):
        ff.create_website(user_dir, name)
    ff.save_website_access(user_dir, {'a': qa.ALL, 'b': ['leser']})
    assert ff.visible_websites(user_dir, 'leser') == ['a', 'b']
    assert ff.visible_websites(user_dir, 'andere') == ['a']
    assert ff.visible_websites(user_dir, '') == ['a', 'b', 'c']
    assert ff.can_see_website(user_dir, '', 'c')
    assert not ff.can_see_website(user_dir, 'leser', 'c')


def test_site_api(student, leser):
    c = client_for(student)
    assert site_call(c, 'put', name='neu').status_code == 200
    assert site_call(c, 'put', name='neu').status_code == 409
    assert site_call(c, 'put', name='a/b').status_code == 400
    assert site_call(c, 'put').status_code == 400
    assert c.put('/api/website/site', data='no json', content_type='application/json').status_code == 400
    assert json.loads(c.get('/api/website/list').content) == {
        'websites': [{'name': 'neu', 'files': ['css/style.css', 'index.html', 'js/app.js']}]}
    assert site_call(c, 'post', old='neu', new='alt').status_code == 200
    assert site_call(c, 'post', old='neu', new='x').status_code == 404
    assert site_call(c, 'put', name='b').status_code == 200
    assert site_call(c, 'post', old='alt', new='b').status_code == 409
    assert site_call(c, 'post', old='alt', new='~b').status_code == 400
    assert site_call(c, 'delete', name='alt').status_code == 200
    assert site_call(c, 'delete', name='alt').status_code == 404
    assert os.path.isdir(os.path.join(project_dir(student), '~website', 'alt_deleted'))
    assert site_call(client_for(leser), 'put', name='x').status_code == 302
    assert c.get('/api/website/site').status_code == 405


# --------------------------------------------------------------------------------------
# Rights matrix
# --------------------------------------------------------------------------------------

def test_matrix_post_saves_both_files(student, leser, sites):
    directory = project_dir(student)
    response = client_for(student).post('/db_users/access/', {
        'access': ['leser:Frei', f'{qa.ALL}:Geheim'],
        'website_access': ['leser:geheim', f'{qa.ALL}:frei', 'leser:nix', 'fremd:alle', 'leser:frei_deleted']})
    assert response.status_code == 302
    assert qa.load_access(directory) == {'Frei': ['leser'], 'Geheim': qa.ALL}
    assert ff.load_website_access(directory) == {'geheim': ['leser'], 'frei': qa.ALL}


def test_matrix_keeps_releases_of_db_user_named_web(student, leser, sites):
    directory = project_dir(student)
    create_db_users(student, ['web'])
    response = client_for(student).post('/db_users/access/', {
        'access': ['web:Frei', 'leser:Frei'], 'website_access': ['web:geheim']})
    assert response.status_code == 302
    assert qa.load_access(directory) == {'Frei': ['leser', 'web']}
    assert ff.load_website_access(directory) == {'geheim': ['web']}


def test_matrix_save_busy_shows_error(student, leser, monkeypatch):
    def busy(_directory):
        raise TimeoutError('busy')
    c = client_for(student)
    with monkeypatch.context() as patch:
        patch.setattr(qa, 'sqllock_get', busy)
        response = c.post('/db_users/access/', {'access': ['leser:Geheim']})
    assert response.status_code == 302
    assert 'Gerade beschäftigt' in c.get('/db_users/').content.decode()
    assert qa.load_access(project_dir(student)) == {'Frei': qa.ALL}


def test_matrix_page_shows_websites_without_queries(student, leser):
    ff.create_website(project_dir(student), 'seite')
    os.remove(os.path.join(project_dir(student), 'Frei.sql'))
    os.remove(os.path.join(project_dir(student), 'Geheim.sql'))
    content = client_for(student).get('/db_users/').content.decode()
    assert 'name="website_access" value="leser:seite"' in content
    assert f'name="website_access" value="{qa.ALL}:seite"' in content
    assert 'Websites' in content


def test_import_drops_website_access_of_missing_websites(student, leser):
    directory = project_dir(student)
    ff.create_website(directory, 'da')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr(qa.WEBSITE_ACCESS_FILE, json.dumps({'da': qa.ALL, 'fehlt': qa.ALL}))
    qa.import_zip(directory, buffer)
    assert ff.load_website_access(directory) == {'da': qa.ALL}


def test_new_website_does_not_inherit_stale_access(student, leser):
    directory = project_dir(student)
    ff.create_website(directory, 'x')
    qa.write_access(directory, {'neu': qa.ALL, 'x': ['leser']}, filename=qa.WEBSITE_ACCESS_FILE)  # 'neu' is stale
    ff.create_website(directory, 'neu')
    assert ff.load_website_access(directory) == {'x': ['leser']}
    assert ff.visible_websites(directory, 'leser') == ['x']  # not 'neu'


def test_zip_roundtrip_merges_website_access(student, leser, sites):
    directory = project_dir(student)
    c = client_for(student)
    data = c.get('/download_zip/').content
    assert '_website_zugriff.json' in zipfile.ZipFile(io.BytesIO(data)).namelist()
    ff.save_website_access(directory, {'frei': qa.ALL, 'geheim': ['leser']})  # changed after the export
    ff.create_website(directory, 'neu')
    ff.save_website_access(directory, {**ff.load_website_access(directory), 'neu': ['leser']})
    c.post('/upload_zip/', {'zip_file': io.BytesIO(data)})
    # the zip's entries win, the others stay
    assert ff.load_website_access(directory) == {'frei': ['leser'], 'alle': qa.ALL, 'neu': ['leser'], 'geheim': ['leser']}


# --------------------------------------------------------------------------------------
# Navigation and login
# --------------------------------------------------------------------------------------

def nav(client):
    return client.get('/overview/').content.decode()


def test_nav_entry_depends_on_visible_websites(student, leser):
    directory = project_dir(student)
    page = client_for(leser).get('/website/').content.decode()
    assert '>Website</a>' not in page
    assert '>Websites</a>' not in page
    ff.create_website(directory, 'eins')
    ff.create_website(directory, 'zwei')
    release(directory, 'eins', ['leser'])
    page = client_for(leser).get('/website/').content.decode()
    assert 'href="/website/eins/">Website</a>' in page
    release(directory, 'zwei', qa.ALL)
    page = client_for(leser).get('/website/').content.decode()
    assert 'href="/website/">Websites</a>' in page
    assert 'nav-link active' in page


def test_nav_has_no_website_entry_for_admins(teacher, admin, student):
    ff.create_website(project_dir(student), 'eins')
    for user in (teacher, admin):
        page = client_for(user).get('/user_management/').content.decode() if user is teacher else \
            client_for(user).get('/admin_overview/').content.decode()
        assert '>Website</a>' not in page


def login(username, password, **extra):
    from django.test import Client
    return Client().post('/accounts/login/' + extra.get('query', ''), {'username': username, 'password': password})


def test_login_redirect_depends_on_websites(student, teacher):
    directory = project_dir(student)
    result = create_db_users(student, ['leser'])
    (username, password), = result.created
    assert login(username, password)['Location'] == '/logged_in/'
    assert client_for(User.objects.get(username=username)).get('/logged_in/')['Location'] == '/'  # no website
    ff.create_website(directory, 'eins')
    ff.create_website(directory, 'zwei')
    release(directory, 'eins', ['leser'])
    leser_client = client_for(User.objects.get(username=username))
    assert leser_client.get('/logged_in/')['Location'] == '/website/eins/'
    release(directory, 'zwei', qa.ALL)
    assert leser_client.get('/logged_in/')['Location'] == '/'  # two websites: home
    assert client_for(student).get('/logged_in/')['Location'] == '/'  # db-admin: home
    release(directory, 'zwei', [])
    release(directory, 'eins', ['leser'])
    # an explicit next wins over everything
    response = login(username, password, query='?next=/overview/')
    assert response['Location'] == '/overview/'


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


BROKEN_DROPDOWN = "SELECT name FROM t WHERE id={x}[SELECT nope FROM missing]"


def test_broken_dropdown_sql_is_no_server_error(student, leser):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Kaputt', BROKEN_DROPDOWN)
    c = client_for(student)
    info = c.get('/api/query/info?name=Kaputt')
    assert info.status_code == 400
    assert json.loads(info.content)['error'] == myapp.views.api.MSG_BAD_DROPDOWN
    assert json.loads(run(c, 'Kaputt', {'x': '2'}).content) == {'columns': ['name'], 'rows': [['Ben']], 'error': ''}
    page = c.get('/user_functions/execute/?file=Kaputt')
    assert page.status_code == 200
    assert 'missing' in page.content.decode()


def _query_error(c, name, values=None):
    return json.loads(run(c, name, values).content)['error']


def test_placeholder_value_cannot_add_statements(student, leser):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Nach_Id', 'SELECT name FROM t WHERE id = {id}')
    c = client_for(student)
    assert json.loads(run(c, 'Nach_Id', {'id': '2'}).content)['rows'] == [['Ben']]
    assert _query_error(c, 'Nach_Id', {'id': '1; DROP TABLE t'}) == saved_queries.MSG_EXTRA_STATEMENTS
    page = c.post('/user_functions/execute/?file=Nach_Id', {'input_id': '1; DROP TABLE t'})
    assert saved_queries.MSG_EXTRA_STATEMENTS in html.unescape(page.content.decode())
    with sqlite3.connect(os.path.join(project_dir(student), 'datenbank.db')) as con:
        assert con.execute('SELECT COUNT(*) FROM t').fetchone() == (2,)


def test_saved_queries_cannot_attach_databases(student, leser, tmp_path):
    make_db(project_dir(student))
    other = str(tmp_path / 'other.db')
    write_query(project_dir(student), 'Anhaengen', f"ATTACH DATABASE '{other}' AS o")
    write_query(project_dir(student), 'Wert', '{befehl}')
    c = client_for(student)
    assert 'not authorized' in _query_error(c, 'Anhaengen')
    assert 'not authorized' in _query_error(c, 'Wert', {'befehl': f"ATTACH DATABASE '{other}' AS o"})
    assert not os.path.exists(other)


def test_multi_statement_saved_query_still_runs(student, leser):
    make_db(project_dir(student))
    write_query(project_dir(student), 'Mehrere', "INSERT INTO t VALUES (3, '{n}'); SELECT name FROM t WHERE id = 3;")
    result = json.loads(run(client_for(student), 'Mehrere', {'n': "O'Neil"}).content)
    assert result == {'columns': ['name'], 'rows': [["O'Neil"]], 'error': ''}


def test_image_is_not_listed_for_editing_but_can_be_deleted(student):
    c = client_for(student)
    put(c, 'seite/index.html', INDEX)
    image = os.path.join(project_dir(student), '~website', 'seite', 'logo.png')
    with open(image, 'wb') as f:
        f.write(b'x')
    assert json.loads(c.get('/api/website/list').content)['websites'] == [{'name': 'seite', 'files': ['index.html']}]
    assert c.get('/api/website/seite/logo.png').status_code == 400
    assert c.delete('/api/website/seite/logo.png').status_code == 200
    assert not os.path.exists(image)
    assert c.delete('/api/website/seite/logo.png').status_code == 404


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
