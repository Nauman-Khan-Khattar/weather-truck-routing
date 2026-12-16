# Weather-Aware Truck Routing

A React + Django app that helps a truck driver pick the safest route. You enter
an origin, a destination, a departure time and the load weight. The app finds
three routes, checks the forecast along each one at the time the truck will be
there, scores the weather risk, and recommends a route.

## What it does

- **Three route options** from OSRM. When OSRM offers fewer than three
  alternatives, the rest are made by routing through a point on either side of
  the direct line (three routing calls at most).
- **Weather checkpoints** every 10, 25 or 50 miles. Each checkpoint uses the
  forecast hour closest to the truck's estimated arrival there.
- **Risk rules** exactly as given: wind, rain and snow thresholds, plus the
  load rules for strong wind.
- **Recommendation** in the order asked for: fewest Severe miles, fewest High
  miles, lowest average risk, shortest travel time. The app explains the choice.
- **Map** with all routes, checkpoints coloured by risk, ETAs and readings in
  each popup, and a summary card per route.
- **Weather heatmap** over the trip corridor with a 0 to 48 hour slider and a
  play button.

## Run it locally

Backend:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_cities
python manage.py runserver
```

Open http://127.0.0.1:8000. The built frontend is committed in
`frontend/dist`, so this is all you need to try the app.

To work on the frontend with hot reload:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, API calls go to :8000
npm run build      # refresh frontend/dist
```

To run with no network (made-up routes and a made-up storm):

```bash
FAKE_PROVIDERS=1 python manage.py runserver
```

## Tests

```bash
python manage.py test
```

18 tests: every threshold in the risk table, the three load rules, the ranking
order, and the API (checkpoint spacing, ETAs, heatmap shape, bad input,
provider failure).

## Deploy

The app is one service: Django serves the API and the built React files
(WhiteNoise). `render.yaml` describes it for Render:

1. Push this repository to GitHub.
2. On Render choose New > Blueprint and pick the repository.
3. Wait for the build. The site is at `https://<name>.onrender.com`.

Any host that runs `./build.sh` and then the `Procfile` command works the same
way. Set `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`.

### On your own server (Docker + Caddy)

```bash
git clone https://github.com/Nauman-Khan-Khattar/weather-truck-routing.git
cd weather-truck-routing
./deploy/install.sh --caddy
```

This builds the image, runs it on `127.0.0.1:8010`, adds a site to Caddy and
reloads it. With no hostname it uses `<server-ip>.sslip.io`, which needs no
DNS record and still gets HTTPS. Pass your own hostname as the first argument
to use a subdomain instead.

`vercel.json` is included as well: importing the repository on Vercel runs the
Django app as a Python function with no build step, because the built frontend
and the cities database are both committed.

## API

`POST /api/plan/`

```json
{
  "origin": "Denver, CO",
  "destination": "Kansas City, MO",
  "departure": "2026-12-17T14:00:00Z",
  "load_lbs": 42000,
  "interval_miles": 25
}
```

Returns `routes` (geometry, checkpoints, miles in each risk band, rank),
`recommendation` (route and reasons) and `heatmap` (grid points and a risk
level for each of the 49 hours).

`GET /api/cities/?q=den` returns city suggestions for the form.

## How the logic works

**Risk at a checkpoint** (`routing/services/risk.py`). Wind, rain and snow are
each classified from the table. The overall level is the worst of the three.
The load rules then raise the wind level: 45 to 54 mph with more than
30,000 lb is No Travel, and 35 to 44 mph with more than 40,000 lb is Severe.
A reading exactly on a boundary takes the higher level (25 mph is Moderate).

**Miles per risk level.** A stretch between two checkpoints takes the worse
level of its two ends. That is the cautious reading.

**Ranking** (`routing/services/planner.py`). Routes are sorted by No Travel
miles, then Severe miles, High miles, average risk and travel time. No Travel
comes first because it is worse than Severe. Average risk is the
distance-weighted mean of the levels (0 Low to 4 No Travel).

**ETA.** The router gives a total driving time. A checkpoint's ETA assumes
steady progress: departure + total time x (mile / total miles). Breaks and
rest stops are not modelled.

## Performance

- Locations are geocoded offline from a bundled cities file, so typing in the
  form and submitting need no geocoding service.
- Checkpoints and the heatmap share one weather grid. Its cell size grows with
  trip length (0.3 to 1.2 degrees), so a trip needs about 60 to 150 forecast
  locations, fetched in batches of 100 in parallel.
- Each cell's forecast is cached for 30 minutes. A second search, or the same
  trip with another departure time or load, needs few or no weather requests.
  This matters because the free weather service counts every location as one
  request and allows 600 a minute.
- The browser receives the heatmap as one short string per grid cell. Moving
  the slider only restyles the cells whose level changed, on a canvas layer.
- An identical request within 10 minutes is answered from cache.

## Assumptions and limits

- Wind uses sustained speed at 10 m. Gusts are shown in the popup but do not
  change the level.
- Rain is rain plus showers, in inches per hour. Snow is snowfall in inches
  per hour.
- If a trip runs past the end of the forecast, the last available hour is used
  and the checkpoint says so.
- Origin and destination must be US cities from the list, or `lat,lon`.
- The public OSRM server is a shared demo service. For real traffic, point
  `ROUTING_BASE_URL` at your own OSRM.

## Services used

- Routing: OSRM public server (free, no key).
- Weather: Open-Meteo forecast API (free, no key).
- Map tiles: OpenStreetMap.
- City coordinates: kelvins/US-Cities-Database (MIT licence).
