"""Tests for the in-app website guide and its link in the SQL IDE tutorial."""
import pytest
from django.test import Client

import myapp.views.help  # noqa: F401  (imported early, see test_frontend.py)

from test_access_management import student  # noqa: F401
from test_account_management import (  # noqa: F401  (fixtures are used by name)
    client_for,
    isolated,
    teacher,
    test_database,
)

pytestmark = pytest.mark.no_auth_bypass

GUIDE_URL = '/hilfe/website/'


def test_guide_for_logged_in_user(student):
    response = client_for(student).get(GUIDE_URL)
    assert response.status_code == 200
    page = response.content.decode()
    assert 'SQLution.runQuery' in page
    for lang in ('javascript', 'html', 'css'):
        assert f'data-lang="{lang}"' in page
    assert 'ext-static_highlight.js' in page


def test_guide_requires_login():
    response = Client().get(GUIDE_URL)
    assert response.status_code == 302
    assert 'login' in response['Location']


def test_sql_ide_has_website_tutorial(student):
    page = client_for(student).get('/sql_ide/').content.decode()
    assert 'topic-website' in page
    assert GUIDE_URL in page
