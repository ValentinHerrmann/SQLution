import os
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from myapp.utils import frontend_files
from myapp.utils.directories import get_user_directory
from myapp.utils.roles import can_view_website

FORBIDDEN = "Forbidden"
NOT_FOUND = "Not found"
REVIEW_CSP = "script-src 'none'; object-src 'none'"
HELPER_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'staticfiles', 'js', 'sqlution-website.js')


def website_url(name: str) -> str:
    return f'/website/{quote(name)}/'


@require_http_methods(['GET'])
@login_required
def websites(request) -> HttpResponse:
    """The websites of the own project that the account may open."""
    if not can_view_website(request.user):
        return HttpResponse(FORBIDDEN, status=403)
    sites = [{'name': name, 'url': website_url(name)} for name in frontend_files.user_websites(request.user)]
    return render(request, 'websites.html', {'sites': sites})


@require_http_methods(['GET'])
@login_required
def website_helper_js(request) -> HttpResponse:
    """The helper script of the websites (login, CSRF, query API) at '/website/~sqlution.js'."""
    with open(HELPER_JS, 'rb') as f:
        content = f.read()
    response = HttpResponse(content, content_type=frontend_files.TEXT_TYPES['.js'])
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@require_http_methods(['GET'])
@login_required
def website_redirect(request, site: str) -> HttpResponse:
    """'/website/<name>' -> '/website/<name>/' (relative links in the pages need the slash)."""
    try:
        frontend_files.check_website_name(site)
    except ValueError:
        return HttpResponse(NOT_FOUND, status=404)
    return redirect(reverse('frontend', kwargs={'site': site}))


def _denied(user, directory: str, site: str):
    """None if `user` may open the website, else the response: 403, or 404 if there is no such website."""
    if site in frontend_files.user_websites(user):
        return None
    if can_view_website(user) and site not in frontend_files.list_websites(directory):
        return HttpResponse(NOT_FOUND, status=404)
    return HttpResponse(FORBIDDEN, status=403)


@require_http_methods(['GET'])
@login_required
def frontend_file(request, site: str, filename: str = frontend_files.INDEX_FILE) -> HttpResponse:
    """Serve a file of a website of the own project (only accounts of this project get here)."""
    directory = get_user_directory(request.user.username)
    denied = _denied(request.user, directory, site)
    if denied:
        return denied
    path = f'{site}/{filename}'
    try:
        content = frontend_files.read_bytes(directory, path)
    except (ValueError, OSError):
        return HttpResponse(NOT_FOUND, status=404)
    response = HttpResponse(content, content_type=frontend_files.content_type(path))
    response['X-Content-Type-Options'] = 'nosniff'
    if getattr(request.user, 'review_as_db_user', ''):
        # Reviewing a student's project: their scripts must not run with the reviewer's session (HTML, CSS, images stay)
        response['Content-Security-Policy'] = REVIEW_CSP
    return response
