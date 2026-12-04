"""Who may use which app (shared core — every app built on the platform uses this).

- The company admin (UserProfile.role 'admin', or a superuser) owns every app: role 'admin'.
- Anyone else gets an app only through an AppRole row (today: 'manager').
- An app's own API lives under its prefix; the shared books (accounting, inventory) are open to
  a user only for the business of an app they hold a role in.
- 'staff' users have no Feeds access: outside their apps they reach only sign-in and settings reads.
"""
import re

APPS = {
    # app: (API prefix, business name used by the shared books)
    'layer': ('/api/layer/', 'layer'),
    'chicken': ('/api/chicken/', 'chicken_center'),
}
SHARED_BOOKS = ('/api/accounting/', '/api/inventory/', '/api/invoicing/')
# Lists that hold no business's figures (units of measure; the chart of accounts' names).
SHARED_LISTS = ('/api/inventory/units/', '/api/accounting/accounts/')
# What a 'staff' user may reach outside their apps.
STAFF_ALSO = ('/api/auth/', '/api/settings/rules/', '/api/client-errors/', '/api/token/', '/api/change-requests/')

# Actions inside an app that only its admin (the owner) may take.
APP_ADMIN_ONLY = {
    'layer': (
        re.compile(r'^/api/layer/reverse/'),            # undoing a posted transaction
        re.compile(r'^/api/layer/opening/'),            # opening balances
        re.compile(r'^/api/layer/sheds/'),              # shed set-up (reads are open below)
        re.compile(r'^/api/layer/egg-grades/'),         # egg grade set-up (reads are open)
        re.compile(r'^/api/layer/flocks/\d+/(close|reopen)/'),   # closing a flock out is the owner's call
    ),
}


# Set-up lists everyone in the app may read (only the owner changes them).
READ_OPEN = ('/api/layer/sheds/', '/api/layer/egg-grades/')


def _profile(user):
    return getattr(user, 'profile', None)


def is_owner(user):
    p = _profile(user)
    return bool((p is not None and p.is_admin) or (p is None and user.is_superuser))


def app_role(user, app):
    """'admin' for the owner, the AppRole role for others, None when the user has no access."""
    if not user or not user.is_authenticated:
        return None
    if is_owner(user):
        return 'admin'
    row = user.app_roles.filter(app=app).values_list('role', flat=True).first()
    return row


def roles(user):
    """{app: role} for every app the user can open."""
    if is_owner(user):
        return {app: 'admin' for app in APPS}
    return dict(user.app_roles.values_list('app', 'role'))


def app_of_path(path):
    for app, (prefix, _) in APPS.items():
        if path.startswith(prefix):
            return app
    return None


def _business_of_request(request):
    biz = request.GET.get('business')
    if biz:
        return biz
    data = getattr(request, 'data', None)
    if isinstance(data, dict) and data.get('business'):
        return data.get('business')
    try:
        import json
        if request.content_type == 'application/json' and request.body:
            body = json.loads(request.body)
            if isinstance(body, dict):
                return body.get('business')
    except Exception:          # unreadable body → treated as no business named
        return None
    return None


_DETAIL = re.compile(r'^/api/(accounting/parties|inventory/items|inventory/stock-groups|invoicing/invoices)/(\d+)/')


def _object_business(path):
    m = _DETAIL.match(path)
    if not m:
        return None
    kind, pk = m.groups()
    if kind == 'accounting/parties':
        from accounting.models import Party as Model
    elif kind == 'inventory/items':
        from inventory.models import Item as Model
    elif kind == 'invoicing/invoices':
        from invoicing.models import Invoice as Model
    else:
        from inventory.models import StockGroup as Model
    return Model.objects.filter(id=pk).values_list('business', flat=True).first() or '__missing__'


def denial(request, user):
    """None when the request may go ahead, else a short reason (for a 403)."""
    if is_owner(user):
        return None
    path = request.path
    mine = roles(user)
    app = app_of_path(path)
    if app:
        if app not in mine:
            return 'app'
        if any(rx.match(path) for rx in APP_ADMIN_ONLY.get(app, ())) and not (
                request.method in ('GET', 'HEAD', 'OPTIONS') and path.startswith(READ_OPEN)):
            return 'app_admin'
        return None
    if path.startswith(SHARED_BOOKS):
        allowed = {APPS[a][1] for a in mine}
        if not allowed:
            return 'app'
        if path.startswith(SHARED_LISTS):
            return None
        obj_biz = _object_business(path)
        if obj_biz is not None and obj_biz not in allowed:
            return 'business'
        biz = _business_of_request(request)
        if obj_biz is None and biz not in allowed:
            return 'business'
        return None
    p = _profile(user)
    if p is not None and p.role == 'staff' and not path.startswith(STAFF_ALSO):
        return 'staff'
    return None
