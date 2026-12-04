"""JWT authentication + temporary-password enforcement.

A user whose password was set by an admin (UserProfile.must_change_password)
can only reach the endpoints needed to change it until they do.
"""
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

ALLOWED_WHILE_TEMPORARY = (
    '/api/auth/me/',
    '/api/auth/change-password/',
    '/api/auth/logout/',
    '/api/client-errors/',
)


# The other businesses (Chicken Center, Layer Farm) and their shared accounting /
# inventory books: the admin, plus people given a role in that app (core/app_access.py).
# Feeds supervisors and the feed mill must not read or change another business's
# sales, payments or P&L.
# '/api/invoicing/' is here too: without it any signed-in Feeds user could list or create invoices
# of any business, because the gate in app_access never ran for that prefix.
ADMIN_ONLY_PREFIXES = ('/api/chicken/', '/api/layer/', '/api/accounting/', '/api/inventory/', '/api/invoicing/')


# Company feed prices: admin and the feed mill only — not supervisors.
COMPANY_PRICE_PREFIXES = ('/api/feed-rates/',)


class CompanyPricesHidden(PermissionDenied):
    default_detail = 'Feed prices are visible to the admin only.'
    default_code = 'company_prices_hidden'


class OtherBusinessAdminOnly(PermissionDenied):
    default_detail = 'You do not have access to this business.'
    default_code = 'business_admin_only'


class AppAdminOnly(PermissionDenied):
    default_detail = 'Only the owner (admin) can do this.'
    default_code = 'app_admin_only'


class PasswordChangeRequired(PermissionDenied):
    default_detail = 'You must set your own password before continuing.'
    default_code = 'password_change_required'


class JWTAuthenticationWithPasswordCheck(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        profile = getattr(user, 'profile', None)
        if profile is not None and profile.must_change_password and request.path not in ALLOWED_WHILE_TEMPORARY:
            raise PasswordChangeRequired()
        if request.path.startswith(ADMIN_ONLY_PREFIXES) or (profile is not None and profile.role == 'staff'):
            from .app_access import denial
            why = denial(request, user)
            if why == 'app_admin':
                raise AppAdminOnly()
            if why:
                raise OtherBusinessAdminOnly()
        if request.path.startswith(COMPANY_PRICE_PREFIXES) and profile is not None and profile.role == 'supervisor':
            raise CompanyPricesHidden()
        return user, token
