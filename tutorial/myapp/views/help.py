import os

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from myapp.utils import frontend_files

STARTER_FILES = ('index.html', 'css/style.css', 'js/app.js')
LANGUAGES = {'.html': 'html', '.css': 'css', '.js': 'javascript'}  # for the syntax highlighting


def read_starter_file(path: str) -> str:
    """Content of a starter file, so the guide always shows what '+ new website' really creates."""
    try:
        with open(f'{frontend_files.STARTER_DIR}/{path}', encoding='utf-8') as file:
            return file.read()
    except OSError:
        return ''


@require_http_methods(['GET'])
@login_required
def website_guide(request):
    """Guide for building an own website (HTML/CSS/JS) on top of the saved queries."""
    files = [{'name': path, 'content': read_starter_file(path),
              'lang': LANGUAGES[os.path.splitext(path)[1]]} for path in STARTER_FILES]
    return render(request, 'website_guide.html', {'starter_files': files})
