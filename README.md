# Clear Haul: weather-aware truck routing

Enter a trip, a departure time and a load weight. The app compares three routes, checks the
forecast at the time the truck will reach each checkpoint, and recommends the safest route.

- **Backend:** Django and Django REST Framework (`backend/`)
- **Frontend:** React, TypeScript and MapLibre (`frontend/`)
- **Data:** Valhalla and OSRM (routes), Open-Meteo (weather), Photon (place search),
  OpenFreeMap (map tiles). None of them needs an API key.

**Tip:** weather is often calm. Tick **Use a sample storm** to see the risk rules change the
recommendation. The app labels that weather as invented.

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and Node 22.

```bash
cd backend
uv sync
DJANGO_DEBUG=1 uv run python manage.py runserver
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

### Checks

```bash
cd backend && uv run pytest && uv run ruff check . && uv run mypy
cd frontend && npm test && npm run lint && npm run build
```

## How it works

```text
trip → 3 routes → checkpoints and ETAs → weather snapshot → risk → ranking
                                               └→ 48-hour heatmap
```

| Folder | Job |
|---|---|
| `backend/domain/` | Risk, checkpoint and ranking rules. Pure Python, with no Django or network code. |
| `backend/providers/` | One adapter per outside service. |
| `backend/api/` | Views, validation and caching. |
| `frontend/src/heatmap.ts` | Draws the heatmap. |
| `frontend/src/components/` | The form, results and map. |

The heatmap extends the forecast snapshot that ranked the routes. It is drawn from a coarser grid
(up to 150 points, wider apart on longer trips), so it shows the overall picture and the checkpoints
give the exact values. All 49 hours load once, so the slider needs no network calls.

There is no database. Everything stored is a short-lived cache that can be fetched again.

## Decisions where the brief was open

- **No Travel miles rank first**, ahead of Severe miles. If every route has some, the app says
  "Do not depart" instead of recommending one.
- **Shared limits take the riskier band.** Rain of 0.25 in/hr is High. Exactly 1.00 stays Severe,
  because the brief defines No Travel as more than 1.00.
- **Wind means sustained wind.** The brief does not mention gusts. Between two forecast hours, the
  higher wind counts.
- **Nearly equal average risks are a tie, and the faster route wins.** Nearly equal means within
  0.05 on the 0 to 4 scale. Otherwise a long detour could win only because its extra calm miles
  dilute the average.
- **Load rules apply once.** 44 mph with 45,000 lb becomes Severe, not No Travel.
- **Missing weather is Unknown, never Low.** A route with Unknown miles is not recommended.
- **Each checkpoint stands for the road halfway to its neighbors.** That is how miles per risk
  level are counted.

## How it finds three routes

Routing services often return only one or two. The app then adds detour points on major roads to
either side of the trip, removes any out-and-back stretch, and drops a candidate if over 70% of it
follows a route already chosen, or if it takes over 1.5 times as long as the fastest. If three distinct routes still cannot be
found, the app says so.

## Known limits

- The app uses car routes when truck routing cannot offer three routes and car routing can. This
  always happens over about 930 miles in a straight line, which the free truck router refuses. The
  app says when it does.
- ETAs leave out rest stops and hours-of-service breaks.
- Truck routing uses Valhalla's default truck size. Load weight affects risk, not road choice.
- Open-Meteo's free tier allows 600 locations a minute and is for non-commercial use. To fit, very
  long trips with close checkpoints share forecasts between checkpoints up to about 20 miles apart.
  Several new trips in one minute can still leave gaps, which the app shows as Unknown and offers
  to reload.
- The free API server sleeps when idle, so the first request can take about a minute.

## Deploy

1. **API (Render):** New → Blueprint, and choose this repository. Set
   `CORS_ALLOWED_ORIGINS` to the Vercel address.
2. **Frontend (Vercel):** import the repository, set the root directory to `frontend`, and set
   `VITE_API_URL` to the Render address. Leave trailing slashes off both addresses.
