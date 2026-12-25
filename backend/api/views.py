from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api import errors, presenters, services
from api.serializers import GeocodeRequest, PlanRequest
from domain.planning import Trip
from providers.http import ProviderUnavailable, RequestRefused
from providers.routing import NoRouteFound


class HealthView(APIView):
    def get(self, request):
        return Response({"status": "ok"})


class GeocodeView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "geocode"

    def get(self, request):
        query = GeocodeRequest(data=request.query_params)
        query.is_valid(raise_exception=True)
        try:
            places = services.search_places(query.validated_data["q"])
        except (ProviderUnavailable, RequestRefused) as error:
            raise errors.ServiceDown from error
        return Response({"places": [presenters.place_json(place) for place in places]})


class PlanView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "plans"

    def post(self, request):
        body = PlanRequest(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        trip = Trip(data["departure"], data["load_lb"], data["spacing_miles"])
        try:
            planned = services.plan(
                data["origin"], data["destination"], trip, sample_storm=data["sample_storm"]
            )
        except NoRouteFound as error:
            raise errors.NoRoute from error
        except services.BeyondForecast as error:
            raise errors.TooFarAhead from error
        except ProviderUnavailable as error:
            raise errors.ServiceDown from error
        return Response(presenters.plan_json(planned))


class HeatmapView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "plans"

    def get(self, request, snapshot_id):
        try:
            heatmap = services.heatmap(snapshot_id)
        except services.PlanExpired as error:
            raise errors.PlanGone from error
        return Response(presenters.heatmap_json(heatmap))
