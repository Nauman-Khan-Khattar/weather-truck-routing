from django.db import models


class City(models.Model):
    """A US city with coordinates. Lets the app geocode and autocomplete offline."""

    name = models.CharField(max_length=120)  # normalised, lower case
    display = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lon = models.FloatField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "state"], name="uniq_city_state")]
        indexes = [models.Index(fields=["name"])]

    def __str__(self):
        return f"{self.display}, {self.state}"
