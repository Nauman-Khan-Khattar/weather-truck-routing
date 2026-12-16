from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .services.locations import LocationError, resolve


class PlanRequestSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=120)
    destination = serializers.CharField(max_length=120)
    departure = serializers.DateTimeField()
    load_lbs = serializers.FloatField(min_value=0, max_value=200_000)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)

    def _place(self, value):
        try:
            return resolve(value)
        except LocationError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_origin(self, value):
        return self._place(value)

    def validate_destination(self, value):
        return self._place(value)

    def validate_departure(self, value):
        now = timezone.now()
        if value < now - timedelta(hours=1):
            raise serializers.ValidationError("Departure is in the past.")
        if value > now + timedelta(days=10):
            raise serializers.ValidationError("Forecasts only reach about 10 days ahead. Pick an earlier departure.")
        return value

    def validate(self, attrs):
        a, b = attrs["origin"], attrs["destination"]
        if abs(a["lat"] - b["lat"]) < 0.01 and abs(a["lon"] - b["lon"]) < 0.01:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return attrs
