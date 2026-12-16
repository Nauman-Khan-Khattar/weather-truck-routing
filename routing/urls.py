from django.urls import path

from . import views

urlpatterns = [
    path("plan/", views.plan_trip, name="plan"),
    path("cities/", views.cities, name="cities"),
]
