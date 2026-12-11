from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.views.decorators.http import require_http_methods

from myapp.utils import frontend_files
from myapp.utils.directories import get_user_directory
from myapp.utils.roles import can_use_frontend

INDEX_FILE = 'index.html'


@require_http_methods(['GET'])
@login_required
def frontend_file(request, filename: str = INDEX_FILE) -> HttpResponse:
    """Serve a file of the own project's frontend (only accounts of this project get here)."""
    if not can_use_frontend(request.user):
        return HttpResponse("Forbidden", status=403)
    try:
        content = frontend_files.read_bytes(get_user_directory(request.user.username), filename)
    except (ValueError, FileNotFoundError, IsADirectoryError):
        return HttpResponse("Not found", status=404)
    response = HttpResponse(content, content_type=frontend_files.content_type(filename))
    response['X-Content-Type-Options'] = 'nosniff'
    return response
