from django.core.cache import cache
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .serializers import PlanRequestSerializer
from .services import locations
from .services.planner import plan
from .services.providers import ProviderError


@api_view(["POST"])
def plan_trip(request):
    """Three routes with weather risk at each checkpoint, a recommendation and a heatmap."""
    serializer = PlanRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    v = serializer.validated_data

    # The forecast changes hourly, so an identical request within 10 minutes is reused.
    key = "plan:{:.3f},{:.3f}:{:.3f},{:.3f}:{}:{:.0f}:{}".format(
        v["origin"]["lat"], v["origin"]["lon"], v["destination"]["lat"], v["destination"]["lon"],
        v["departure"].strftime("%Y%m%d%H%M"), v["load_lbs"], v["interval_miles"],
    )
    result = cache.get(key)
    if result is None:
        try:
            result = plan(v["origin"], v["destination"], v["departure"], v["load_lbs"], int(v["interval_miles"]))
        except ProviderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        cache.set(key, result, timeout=600)
    return Response(result)


@api_view(["GET"])
def cities(request):
    """Autocomplete for the origin and destination boxes."""
    return Response({"results": locations.search(request.query_params.get("q", ""))})
