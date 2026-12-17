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
SHARED_LISTS = ('/api/inventory/units/', '/api/accounting/accounts/', '/api/accounting/groups/')
# What a 'staff' user may reach outside their apps.
STAFF_ALSO = ('/api/auth/', '/api/settings/rules/', '/api/client-errors/', '/api/token/', '/api/change-requests/')

# Actions inside an app that only its admin (the owner) may take.
APP_ADMIN_ONLY = {
    'layer': (
        re.compile(r'^/api/layer/reverse/'),            # undoing a posted transaction
        re.compile(r'^/api/layer/opening/'),            # opening balances
        re.compile(r'^/api/layer/overhead'),            # sharing overheads across flocks (rules, month-end run)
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


def _businesses_named(request):
    """(query business, body business) — either may be None.

    Views read the BODY's business on create/update but the QUERY's on lists, so the gate must look
    at both; checking only the query let a caller name their own business there and write into
    another one through the body."""
    query = request.GET.get('business') or None
    body = None
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        data = getattr(request, 'data', None)
        try:
            if isinstance(data, dict):
                body = data.get('business') or None
            elif request.content_type == 'application/json' and request.body:
                import json
                parsed = json.loads(request.body)
                body = parsed.get('business') if isinstance(parsed, dict) else None
        except Exception:      # unreadable body: the view itself will answer 400
            body = None
    # A business must be a plain string; anything else (a list, a number) can never be allowed.
    if body is not None and not isinstance(body, str):
        body = '__invalid__'
    return query, body


def _business_of_request(request):
    """The one business this request acts on: for writes the body's (that is what views use), else
    the query's. None when none is named. (A query/body mismatch is refused in _named_ok.)"""
    query, body = _businesses_named(request)
    return body or query


def _named_ok(request, allowed):
    """False when a business named in the query or the body is not one the user may use, or when a
    write names two different businesses (query says mine, body says theirs)."""
    query, body = _businesses_named(request)
    if query and body and query != body:
        return False
    return all(b in allowed for b in (query, body) if b)


_DETAIL = re.compile(r'^/api/(accounting/parties|accounting/reports/party|inventory/items|inventory/stock-groups|invoicing/invoices)/(\d+)/')


def _object_business(path):
    m = _DETAIL.match(path)
    if not m:
        return None
    kind, pk = m.groups()
    if kind in ('accounting/parties', 'accounting/reports/party'):    # a party statement is the party's ledger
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
            # Units and the chart of accounts are shared by every business, so a manager of one app
            # must not retype an account or change a unit's factor for the others: read only.
            if request.method not in ('GET', 'HEAD', 'OPTIONS'):
                return 'app_admin'
            # The account list carries balances; a business named there must be the user's own.
            return None if _named_ok(request, allowed) else 'business'
        obj_biz = _object_business(path)
        if obj_biz is not None and obj_biz not in allowed:
            return 'business'
        if not _named_ok(request, allowed):
            return 'business'
        if obj_biz is None and not _business_of_request(request):
            return 'business'
        return None
    p = _profile(user)
    if p is not None and p.role == 'staff' and not path.startswith(STAFF_ALSO):
        return 'staff'
    return None
