"""Tests for the class-diagram page template."""
import json
import re

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.test import RequestFactory

from myapp.context_processors import STATIC_VERSION

BUNDLE = static('apollon/apollon-sqlution.js')


def _render_apollon_page():
    request = RequestFactory().get('/apollon/', SERVER_NAME='testserver')
    request.user = AnonymousUser()
    return render_to_string('apollon.html', {}, request=request)


def test_import_map_maps_bundle_to_versioned_url():
    """The export chunks import the bundle without ?v=; the import map must point
    that URL at the versioned bundle so it is not run a second time."""
    html = _render_apollon_page()
    match = re.search(r'<script type="importmap">(.*?)</script>', html, re.DOTALL)
    assert match, 'import map missing'
    imports = json.loads(match.group(1))['imports']
    assert imports == {BUNDLE: f'{BUNDLE}?v={STATIC_VERSION}'}


def test_import_map_comes_before_first_module_script():
    html = _render_apollon_page()
    assert html.index('type="importmap"') < html.index('type="module"')
