"""Shared action policy for the website and API."""
from functools import wraps

from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers
from rest_framework.permissions import BasePermission, SAFE_METHODS


def private_responses(get_response):
    """Prevent shared workstations from caching account data and printed codes."""
    def middleware(request):
        response = get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        return response
    return middleware


def administrator(user):
    return user.is_authenticated and user.is_active and (user.is_superuser or user.user_type == "admin")


def operator(user):
    return administrator(user) or (user.is_authenticated and user.is_active and user.user_type == "staff")


def require_role(check):
    def decorator(view):
        @wraps(view)
        def guarded(request, *args, **kwargs):
            if not check(request.user):
                return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)
            return view(request, *args, **kwargs)
        return guarded
    return decorator


class BillingAccess(BasePermission):
    def has_permission(self, request, view):
        if administrator(request.user):
            return True
        if not operator(request.user):
            return False
        return request.method in SAFE_METHODS or getattr(view, "action", None) in getattr(view, "staff_writes", ())


class AdminAccess(BasePermission):
    def has_permission(self, request, view):
        return administrator(request.user)
