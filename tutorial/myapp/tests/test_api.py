"""
Unit tests for api.py view functions.
Tests all HTTP request handling for API endpoints.
"""

import pytest
import json
import os
import sys
from unittest.mock import Mock, patch, MagicMock
from django.test import RequestFactory
from django.contrib.auth.models import User
from django.http import HttpResponse, JsonResponse

# Ensure `tutorial` package is importable
tests_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(tests_dir, '..', '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from myapp.views import api


class TestApiEndpoints:
    """Tests for api_endpoints view."""
    
    def test_api_endpoints_success(self):
        """Test successful retrieval of API endpoints."""
        request = RequestFactory().get('/api/endpoints', SERVER_NAME='testserver')
        
        with patch('myapp.views.api.get_resolver') as _, \
             patch('myapp.views.api.api_utils.extract_api_endpoints') as mock_extract:
            mock_extract.return_value = [
                {'path': '/api/sql', 'name': 'api_sql'},
                {'path': '/api/run', 'name': 'api_run_sql'}
            ]
            
            response = api.api_endpoints(request)
            
            assert response.status_code == 200
            data = json.loads(response.content)
            assert 'endpoints' in data
            assert 'count' in data
            assert data['count'] == 2
    
    def test_api_endpoints_handles_exception(self):
        """Test error handling when endpoint extraction fails."""
        request = RequestFactory().get('/api/endpoints', SERVER_NAME='testserver')
        
        with patch('myapp.views.api.get_resolver') as mock_resolver:
            mock_resolver.side_effect = Exception('Resolver error')
            
            response = api.api_endpoints(request)
            
            assert response.status_code == 500
            assert b"Could not get endpoints" in response.content


class TestApiSql:
    """Tests for api_sql view (single SQL file operations)."""
    
    @pytest.fixture
    def mock_user(self):
        """Create a mock user."""
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        user.is_authenticated = True
        return user
    
    @pytest.fixture
    def authenticated_request(self, mock_user):
        """Create an authenticated request."""
        factory = RequestFactory()
        request = factory.get('/api/sql/test.sql')
        request.user = mock_user
        return request
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_sql_file')
    def test_api_sql_post_success(self, mock_save, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test POST request to save SQL file."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        
        request = RequestFactory().post(
            '/api/sql/test.sql',
            data=json.dumps({'sql': 'SELECT 1;'}),
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_sql(request, 'test.sql')
        
        assert response.status_code == 200
        assert b"File saved successfully" in response.content
        mock_save.assert_called_once_with('/tmp/testuser_admin', 'test.sql', 'SELECT 1;')
        mock_unlock.assert_called()
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_sql_file')
    def test_api_sql_get_success(self, mock_read, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test GET request to read SQL file."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.return_value = 'SELECT * FROM users;'
        
        request = RequestFactory().get('/api/sql/query.sql')
        request.user = mock_user
        
        response = api.api_sql(request, 'query.sql')
        
        assert response.status_code == 200
        assert response.content == b'SELECT * FROM users;'
        assert response['Content-Type'] == 'text/sql'
        mock_read.assert_called_once_with('/tmp/testuser_admin', 'query.sql')
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.delete_sql_file')
    def test_api_sql_delete_success(self, mock_delete, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test DELETE request to remove SQL file."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_delete.return_value = True
        
        request = RequestFactory().delete('/api/sql/old.sql')
        request.user = mock_user
        
        response = api.api_sql(request, 'old.sql')
        
        assert response.status_code == 200
        assert b"File deleted successfully" in response.content
        mock_delete.assert_called_once_with('/tmp/testuser_admin', 'old.sql')
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.delete_sql_file')
    def test_api_sql_delete_not_found(self, mock_delete, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test DELETE request for non-existent file."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_delete.return_value = False
        
        request = RequestFactory().delete('/api/sql/nonexistent.sql')
        request.user = mock_user
        
        response = api.api_sql(request, 'nonexistent.sql')
        
        assert response.status_code == 404
        assert b"File not found" in response.content
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_sql_file')
    def test_api_sql_put_success(self, mock_save, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test PUT request to save SQL file (alternative to POST)."""
        mock_get_dir.return_value = '/tmp/testuser_admin'

        request = RequestFactory().put(
            '/api/sql/test.sql',
            data=json.dumps({'sql': 'UPDATE users SET active=1;'}),
            content_type='application/json'
        )
        request.user = mock_user

        response = api.api_sql(request, 'test.sql')

        assert response.status_code == 200
        assert b"File saved successfully" in response.content
        mock_save.assert_called_once_with('/tmp/testuser_admin', 'test.sql', 'UPDATE users SET active=1;')
        mock_unlock.assert_called()

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.views.api.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_sql_file')
    def test_api_sql_handles_exception(self, mock_read, mock_get_dir, mock_unlock, mock_lock, mock_user):
        """Test error handling in api_sql."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.side_effect = Exception('Read error')
        
        request = RequestFactory().get('/api/sql/test.sql')
        request.user = mock_user
        
        response = api.api_sql(request, 'test.sql')
        
        assert response.status_code == 500
        assert b"Unknown request" in response.content
        mock_unlock.assert_called()


class TestApiSqlFiles:
    """api_sql with a real temporary folder: create (PUT), save (POST) and the file version."""

    @pytest.fixture
    def user_dir(self, tmp_path):
        return str(tmp_path)

    @pytest.fixture
    def call(self, user_dir):
        user = Mock(spec=User)
        user.username = 'testuser_admin'

        def _call(method, body=None, filename='test.sql'):
            data = json.dumps(body) if body is not None else ''
            request = getattr(RequestFactory(), method)('/api/sql/' + filename, data=data, content_type='application/json')
            request.user = user
            with patch('myapp.views.api.get_user_directory', return_value=user_dir):
                return api.api_sql(request, filename)
        return _call

    def read(self, user_dir, name='test.sql'):
        with open(os.path.join(user_dir, name), encoding='utf-8') as f:
            return f.read()

    def test_put_creates_file(self, call, user_dir):
        response = call('put', {'sql': 'SELECT 1;'})
        assert response.status_code == 200
        assert response['X-File-Version']
        assert self.read(user_dir) == 'SELECT 1;'
        assert not os.path.exists(os.path.join(user_dir, 'lockfile'))

    def test_put_non_string_sql_is_400_and_creates_no_file(self, call, user_dir):
        response = call('put', {'sql': {'isTrusted': True}})
        assert response.status_code == 400
        assert not os.path.exists(os.path.join(user_dir, 'test.sql'))
        assert not os.path.exists(os.path.join(user_dir, 'lockfile'))

    def test_put_on_existing_file_is_409_and_keeps_content(self, call, user_dir):
        call('put', {'sql': 'SELECT 1;'})
        response = call('put', {'sql': 'DROP TABLE x;'})
        assert response.status_code == 409
        assert self.read(user_dir) == 'SELECT 1;'

    def test_get_has_version_header(self, call, user_dir):
        version = call('put', {'sql': 'SELECT 1;'})['X-File-Version']
        response = call('get')
        assert response.status_code == 200
        assert response.content == b'SELECT 1;'
        assert response['X-File-Version'] == version

    def test_post_with_current_version_saves(self, call, user_dir):
        version = call('put', {'sql': 'SELECT 1;'})['X-File-Version']
        response = call('post', {'sql': 'SELECT 2;', 'version': version})
        assert response.status_code == 200
        assert response['X-File-Version']
        assert self.read(user_dir) == 'SELECT 2;'

    def test_post_with_stale_version_is_409(self, call, user_dir):
        call('put', {'sql': 'SELECT 1;'})
        response = call('post', {'sql': 'SELECT 2;', 'version': '123'})
        assert response.status_code == 409
        assert self.read(user_dir) == 'SELECT 1;'

    def test_post_with_stale_version_and_force_saves(self, call, user_dir):
        call('put', {'sql': 'SELECT 1;'})
        response = call('post', {'sql': 'SELECT 2;', 'version': '123', 'force': True})
        assert response.status_code == 200
        assert self.read(user_dir) == 'SELECT 2;'

    def test_post_without_version_saves(self, call, user_dir):
        call('put', {'sql': 'SELECT 1;'})
        assert call('post', {'sql': 'SELECT 2;'}).status_code == 200
        assert self.read(user_dir) == 'SELECT 2;'

    def test_failed_write_keeps_old_content(self, call, user_dir):
        call('put', {'sql': 'SELECT 1;'})
        with patch('myapp.utils.api_utils.os.replace', side_effect=OSError('disk full')):
            response = call('post', {'sql': 'SELECT 2;'})
        assert response.status_code == 500
        assert self.read(user_dir) == 'SELECT 1;'
        assert not os.path.exists(os.path.join(user_dir, 'test.sql.tmp'))

    def test_umlauts_roundtrip(self, call, user_dir):
        call('put', {'sql': "SELECT 'Müller';"})
        assert call('get').content.decode('utf-8') == "SELECT 'Müller';"


class TestApiSqlList:
    """Tests for api_sql_list view (list SQL files)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        return user
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.list_sql_files')
    def test_api_sql_list_success(self, mock_list, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test successful listing of SQL files."""
        mock_get_dir.return_value = '/tmp/testuser'
        mock_list.return_value = ['query1.sql', 'query2.sql', 'query3.sql']
        
        request = RequestFactory().get('/api/sql/list')
        request.user = mock_user
        
        response = api.api_sql_list(request)
        
        assert response.status_code == 200
        data = json.loads(response.content)
        assert 'files' in data
        assert len(data['files']) == 3
        assert 'query1.sql' in data['files']
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    def test_api_sql_list_method_not_allowed(self, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test POST request to list endpoint returns 405."""
        mock_get_dir.return_value = '/tmp/testuser_admin'

        request = RequestFactory().post('/api/sql/list')
        request.user = mock_user

        response = api.api_sql_list(request)

        # The @require_http_methods decorator returns 405 automatically
        assert response.status_code == 405

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.list_sql_files')
    def test_api_sql_list_handles_exception(self, mock_list, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test error handling in api_sql_list."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_list.side_effect = Exception('List error')
        
        request = RequestFactory().get('/api/sql/list')
        request.user = mock_user
        
        response = api.api_sql_list(request)
        
        assert response.status_code == 500
        assert b"Internal error while listing user's SQL files" in response.content


class TestApiRunSql:
    """Tests for api_run_sql view (execute SQL)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        return user
    
    @patch('myapp.views.api.api_utils.execute_sql_query')
    def test_api_run_sql_success(self, mock_execute, mock_user):
        """Test successful SQL execution."""
        mock_execute.return_value = {
            'columns': ['id', 'name'],
            'result': [[1, 'Alice'], [2, 'Bob']],
            'error': None
        }
        
        request = RequestFactory().post(
            '/api/run',
            data=json.dumps({'sql': 'SELECT * FROM users;'}),
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_run_sql(request)
        
        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['columns'] == ['id', 'name']
        assert len(data['result']) == 2
        assert data['error'] is None
    
    def test_api_run_sql_method_not_allowed(self, mock_user):
        """Test GET request to run endpoint returns 405."""
        request = RequestFactory().get('/api/run')
        request.user = mock_user

        response = api.api_run_sql(request)

        # The @require_http_methods decorator returns 405 automatically
        assert response.status_code == 405

    @patch('myapp.views.api.api_utils.execute_sql_query')
    def test_api_run_sql_empty_sql(self, mock_execute, mock_user):
        """Test execution with empty SQL."""
        mock_execute.return_value = {
            'columns': [],
            'result': [],
            'error': 'No SQL provided'
        }
        
        request = RequestFactory().post(
            '/api/run',
            data=json.dumps({'sql': ''}),
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_run_sql(request)
        
        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['error'] == 'No SQL provided'
    
    @patch('myapp.views.api.api_utils.execute_sql_query')
    def test_api_run_sql_syntax_error(self, mock_execute, mock_user):
        """Test execution with SQL syntax error."""
        mock_execute.return_value = {
            'columns': [],
            'result': [],
            'error': 'near "SELEC": syntax error'
        }
        
        request = RequestFactory().post(
            '/api/run',
            data=json.dumps({'sql': 'SELEC * FROM users;'}),
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_run_sql(request)
        
        assert response.status_code == 400
        data = json.loads(response.content)
        assert 'syntax error' in data['error']
    
    @patch('myapp.views.api.api_utils.execute_sql_query')
    def test_api_run_sql_handles_exception(self, mock_execute, mock_user):
        """Test error handling when execution fails."""
        mock_execute.side_effect = Exception('Database connection failed')
        
        request = RequestFactory().post(
            '/api/run',
            data=json.dumps({'sql': 'SELECT 1;'}),
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_run_sql(request)
        
        assert response.status_code == 500
        data = json.loads(response.content)
        assert 'error' in data
        assert 'Database connection failed' in data['error']


class TestApiUploadDb:
    """Tests for api_upload_db view (upload database file)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        return user
    
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_database_file')
    def test_api_upload_db_success(self, mock_save, mock_get_dir, mock_user):
        """Test successful database upload."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        
        db_data = b'\x00\x01\x02\x03\x04\x05'
        request = RequestFactory().post(
            '/api/upload/db',
            data=db_data,
            content_type='application/octet-stream'
        )
        request.user = mock_user
        
        response = api.api_upload_db(request)
        
        assert response.status_code == 201
        assert b"File saved successfully" in response.content
        mock_save.assert_called_once_with('/tmp/testuser_admin', db_data)
    
    @patch('myapp.views.api.get_user_directory')
    def test_api_upload_db_method_not_allowed(self, mock_get_dir, mock_user):
        """Test GET request to upload endpoint returns 405."""
        mock_get_dir.return_value = '/tmp/testuser_admin'

        request = RequestFactory().get('/api/upload/db')
        request.user = mock_user

        response = api.api_upload_db(request)

        # The @require_http_methods decorator returns 405 automatically
        assert response.status_code == 405

    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_database_file')
    def test_api_upload_db_handles_exception(self, mock_save, mock_get_dir, mock_user):
        """Test error handling in api_upload_db."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_save.side_effect = Exception('Save error')
        
        request = RequestFactory().post('/api/upload/db', data=b'data', content_type='application/octet-stream')
        request.user = mock_user
        
        response = api.api_upload_db(request)
        
        assert response.status_code == 500
        assert b"Internal error while uploading database" in response.content


class TestApiDbDiagramJson:
    """Tests for api_db_diagram_json view (database diagram)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        return user
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_db_diagram_json_get(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test GET request for database diagram."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.return_value = b'{"id": "diagram", "nodes": []}'
        
        request = RequestFactory().get('/api/diagram/db')
        request.user = mock_user
        
        response = api.api_db_diagram_json(request)
        
        assert response.status_code == 200
        assert response['Content-Type'] == 'application/json'
        mock_read.assert_called_once_with('/tmp/testuser_admin', 'model.json')
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_diagram_json')
    def test_api_db_diagram_json_post(self, mock_save, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test POST request to save database diagram."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        
        diagram_data = b'{"id": "diagram", "nodes": []}'
        request = RequestFactory().post(
            '/api/diagram/db',
            data=diagram_data,
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_db_diagram_json(request)
        
        assert response.status_code == 200
        mock_save.assert_called_once_with(
            '/tmp/testuser_admin', 
            'model.json', 
            diagram_data,
            process_diagram=True,
            username='testuser_admin'
        )

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    def test_api_db_diagram_json_method_not_allowed(self, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test DELETE request to diagram endpoint returns 405."""
        mock_get_dir.return_value = '/tmp/testuser_admin'

        request = RequestFactory().delete('/api/diagram/db')
        request.user = mock_user

        response = api.api_db_diagram_json(request)

        assert response.status_code == 405
        assert response.content == b""

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_db_diagram_json_handles_exception(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test error handling in api_db_diagram_json."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.side_effect = Exception('Read error')

        request = RequestFactory().get('/api/diagram/db')
        request.user = mock_user

        response = api.api_db_diagram_json(request)

        assert response.status_code == 500
        assert b"Internal error while handling database diagram JSON" in response.content

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_db_diagram_json_missing_returns_404(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test that a missing database diagram file yields 404."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.side_effect = FileNotFoundError()

        request = RequestFactory().get('/api/diagram/db')
        request.user = mock_user

        response = api.api_db_diagram_json(request)

        assert response.status_code == 404
        assert b"Kein Diagramm gespeichert" in response.content


class TestApiEditorDiagramJson:
    """Tests for api_editor_diagram_json view (editor diagram)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'testuser_admin'
        return user
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_editor_diagram_json_get(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test GET request for editor diagram."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.return_value = b'{"id": "editor", "nodes": []}'
        
        request = RequestFactory().get('/api/diagram/editor')
        request.user = mock_user
        
        response = api.api_editor_diagram_json(request)
        
        assert response.status_code == 200
        assert response['Content-Type'] == 'application/json'
        mock_read.assert_called_once_with('/tmp/testuser_admin', 'editor_model.json')
    
    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_diagram_json')
    def test_api_editor_diagram_json_post(self, mock_save, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test POST request to save editor diagram."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        
        diagram_data = b'{"id": "editor", "nodes": []}'
        request = RequestFactory().post(
            '/api/diagram/editor',
            data=diagram_data,
            content_type='application/json'
        )
        request.user = mock_user
        
        response = api.api_editor_diagram_json(request)
        
        assert response.status_code == 200
        # Editor diagram doesn't process, just saves
        mock_save.assert_called_once_with('/tmp/testuser_admin', 'editor_model.json', diagram_data)

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    def test_api_editor_diagram_json_method_not_allowed(self, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test PUT request to editor diagram endpoint returns 405."""
        mock_get_dir.return_value = '/tmp/testuser_admin'

        request = RequestFactory().put('/api/diagram/editor')
        request.user = mock_user

        response = api.api_editor_diagram_json(request)

        assert response.status_code == 405
        assert response.content == b""

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_editor_diagram_json_handles_exception(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test error handling in api_editor_diagram_json."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.side_effect = Exception('Read error')

        request = RequestFactory().get('/api/diagram/editor')
        request.user = mock_user

        response = api.api_editor_diagram_json(request)

        assert response.status_code == 500
        assert b"Internal error while handling editor diagram JSON" in response.content

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.read_diagram_json')
    def test_api_editor_diagram_json_missing_returns_404(self, mock_read, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test that a missing editor diagram file yields 404."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_read.side_effect = FileNotFoundError()

        request = RequestFactory().get('/api/diagram/editor')
        request.user = mock_user

        response = api.api_editor_diagram_json(request)

        assert response.status_code == 404
        assert b"Kein Diagramm gespeichert" in response.content

    @patch('myapp.views.api.sqllock_release')
    @patch('myapp.utils.directories.sqllock_get')
    @patch('myapp.views.api.get_user_directory')
    @patch('myapp.views.api.api_utils.save_diagram_json')
    def test_api_editor_diagram_json_post_missing_dir_returns_500(self, mock_save, mock_get_dir, mock_lock, mock_unlock, mock_user):
        """Test that a FileNotFoundError while saving stays a server error (not 404)."""
        mock_get_dir.return_value = '/tmp/testuser_admin'
        mock_save.side_effect = FileNotFoundError()

        request = RequestFactory().post('/api/diagram/editor', data=b'{}', content_type='application/json')
        request.user = mock_user

        response = api.api_editor_diagram_json(request)

        assert response.status_code == 500


class TestGetSystemData:
    """Tests for get_system_data view (system monitoring)."""
    
    @pytest.fixture
    def mock_user(self):
        user = Mock(spec=User)
        user.username = 'admin'
        return user
    
    @patch('myapp.views.api.api_utils.log_and_rotate_system_data')
    @patch('myapp.views.api.api_utils.collect_system_data')
    def test_get_system_data_success(self, mock_collect, mock_log, mock_user):
        """Test successful system data collection."""
        mock_collect.return_value = {
            'cpu_percentage': 45,
            'ram_percentage': 60,
            'fullness_percentage': 70,
            'logged_in_users': 3
        }
        
        request = RequestFactory().get('/api/system')
        request.user = mock_user
        
        response = api.get_system_data(request)
        
        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['cpu_percentage'] == 45
        assert data['ram_percentage'] == 60
        assert data['logged_in_users'] == 3
        mock_log.assert_called_once()
    
    @patch('myapp.views.api.api_utils.collect_system_data')
    def test_get_system_data_handles_exception(self, mock_collect, mock_user):
        """Test error handling in get_system_data."""
        mock_collect.side_effect = Exception('System data collection failed')
        
        request = RequestFactory().get('/api/system')
        request.user = mock_user
        
        response = api.get_system_data(request)
        
        assert response.status_code == 500
        assert b"Internal error while collecting system data" in response.content


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
