import functools

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.response import Response


def err(e):
    """Turn a ValidationError into a clean 400 body."""
    msg = e.message_dict if hasattr(e, 'message_dict') else (
        e.messages[0] if hasattr(e, 'messages') else str(e))
    return Response({'error': msg}, status=400)


def today_or(d):
    # The farm's day (IST), not the server's clock (UTC) — BUG-032.
    if not d:
        return timezone.localdate()
    if isinstance(d, str):
        try:
            day = parse_date(d)
        except ValueError:
            day = None
        if day is None:
            raise ValidationError('Enter the date as YYYY-MM-DD.')
        return day
    return d


def clean_errors(view):
    """Wrap a transaction view so bad input is a plain 400, never a 500: a number like "1,000" or
    "abc" (ArithmeticError / ValueError / InvalidOperation), a missing field, an id that isn't there,
    or a validation error from the services. Used by every Layer transaction view."""
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except ValidationError as e:
            return err(e)
        except (ArithmeticError, ValueError, TypeError):
            return Response({'error': 'Check the numbers entered.'}, status=400)
        except KeyError as k:
            return Response({'error': f'{k.args[0]} is required.'}, status=400)
        except ObjectDoesNotExist:
            return Response({'error': 'Party, item, flock or record not found.'}, status=400)
    return wrapped
