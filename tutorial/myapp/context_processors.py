import os
import time

from myapp.utils import frontend_files
from myapp.utils.roles import can_manage_accounts, can_manage_db_users, is_db_admin, is_global_admin

# Appended to our own static files (?v=...) so browsers fetch new files after a deploy.
STATIC_VERSION = os.environ.get('BUILD_VERSION') or str(int(time.time()))


def static_version(request):
    """Version string for the ?v= query of our own JS/CSS (cache busting)."""
    return {'static_version': STATIC_VERSION}


def _my_websites(user):
    try:
        return frontend_files.user_websites(user)
    except OSError:
        return []


def account_roles(request):
    """Role flags for the navigation (and the review banner)."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'is_db_admin': False, 'can_manage_accounts': False, 'can_manage_db_users': False,
                'is_global_admin': False, 'review': None, 'my_websites': []}
    review = None
    if getattr(user, 'in_review', False):
        review = request.session.get('review')
    return {
        'is_db_admin': is_db_admin(user),
        'can_manage_accounts': can_manage_accounts(user),
        'can_manage_db_users': can_manage_db_users(user),
        'is_global_admin': is_global_admin(user),
        'review': review,
        'my_websites': _my_websites(user),
    }
