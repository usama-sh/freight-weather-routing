from datetime import timedelta
from typing import Any

from django.utils import timezone
from rest_framework import serializers

from domain.planning import ALLOWED_SPACING_MILES
from domain.routes import Point, haversine_miles

MAX_LOAD_LB = 200_000


class PointField(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)

    def to_internal_value(self, data: Any) -> Point:
        values = super().to_internal_value(data)
        return Point(values["lat"], values["lon"])


class PlanRequest(serializers.Serializer):
    origin = PointField()
    destination = PointField()
    departure = serializers.DateTimeField()
    load_lb = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LB)
    spacing_miles = serializers.ChoiceField(choices=ALLOWED_SPACING_MILES, default=25)
    sample_storm = serializers.BooleanField(default=False)

    def validate_departure(self, value):
        if value < timezone.now() - timedelta(hours=1):
            raise serializers.ValidationError("Departure cannot be in the past.")
        return value

    def validate(self, attrs):
        if haversine_miles(attrs["origin"], attrs["destination"]) < 1:
            raise serializers.ValidationError(
                {"destination": "Choose a destination at least 1 mile from the origin."}
            )
        return attrs


class GeocodeRequest(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=120)
