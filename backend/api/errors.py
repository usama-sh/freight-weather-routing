"""Expected failures, each with a code the frontend can act on."""

from rest_framework.exceptions import APIException, ValidationError


class NoRoute(APIException):
    status_code = 422
    default_code = "no_route"
    default_detail = "No drivable route connects these places."


class TooFarAhead(APIException):
    status_code = 422
    default_code = "beyond_forecast"
    default_detail = "This trip ends after the forecast does. Choose an earlier departure."


class PlanGone(APIException):
    status_code = 410
    default_code = "plan_expired"
    default_detail = "This forecast has expired. Plan the trip again."


class ServiceDown(APIException):
    status_code = 503
    default_code = "service_unavailable"
    default_detail = "A map service is not responding. Try again in a moment."


def error_response(exception, context):
    """Every error has the shape {code, message, fields}."""
    # Imported here because rest_framework.views loads this module through the settings.
    from rest_framework.views import exception_handler

    response = exception_handler(exception, context)
    if response is None:
        return None
    if isinstance(exception, ValidationError):
        response.data = {
            "code": "invalid_input",
            "message": "Check the highlighted fields.",
            "fields": exception.detail,
        }
    else:
        code = getattr(exception, "get_codes", lambda: "error")()
        response.data = {"code": code, "message": str(exception), "fields": {}}
    return response
