# Fleet command centre and tracking

## Screens

* **Fleet Command** (`/fleet-map`): map, vehicle list with status filter and search, vehicle
  panel with current trip and the last 24 hours of positions. Refreshes every 30 seconds.
* **Vehicle profile** (`/fleet/:id`): vehicle details, documents, driver assignments and
  location history.

## Map statuses

Available, Loading, In transit, Maintenance and Out of service come from the truck record.
**Idle** means in transit with a fix from the last 30 minutes showing under 2 km/h. A fix
older than 30 minutes is shown as out of date.

## Where positions come from

| Source | How | Shown as |
|--------|-----|----------|
| `gps` | A registered device posts to the ingestion API | GPS device |
| `manual` | Operations or fleet staff record a reported location | Entered manually |
| `simulated` | `load-sample` or `python -m app.cli simulate-positions` | Simulated (dashed marker) |

A real fix always takes precedence over a simulated one. The simulator only runs on a
database marked as sample data, and moves trucks in straight lines between sites (not roads).

## Connecting GPS hardware or a telematics provider

1. A fleet manager registers the device under **Tracking devices** and copies its key
   (shown once; only a hash is stored).
2. The device, or a small adapter for your provider, posts up to 500 fixes at a time:

```bash
curl -X POST https://<host>/api/telematics/positions \
  -H "X-Device-Key: <key>" -H "Content-Type: application/json" \
  -d '{"positions":[{"latitude":-1.2921,"longitude":36.8219,"recorded_at":"2027-01-01T09:00:00+03:00","speed_kmh":42,"heading":310}]}'
```

Timestamps need a time zone and cannot be in the future. Resending a batch is safe.

**Still to do for a production feed:** serve over HTTPS, rate-limit the endpoint at the
proxy, decide how long to keep positions (nothing is deleted today), and write an adapter
if your tracker cannot send this format.

## Basemap and place search

By default the map shows streets and places from [OpenFreeMap](https://openfreemap.org)
(free, no key) and searches places with [Photon](https://photon.komoot.io), both built on
OpenStreetMap data. Click a named place to see what it is. Photon's public server is a shared
fair-use service; host your own for heavy use. The browser sends the map area being viewed
and search text to these services. If the street map cannot be loaded, country outlines are shown.

Settings for `frontend/.env.local` (restart or rebuild afterwards):

* `VITE_MAP_STYLE_URL` another vector style, or `none` for outlines only.
* `VITE_MAP_SEARCH_URL` your own Photon server, or `none` to turn search off.
* `VITE_MAP_PMTILES_URL=/maps/kenya.pmtiles` for offline street maps: a Protomaps-schema
  extract served from `frontend/public/maps/` (ignored by git). Extracts can be cut with the
  [`pmtiles` CLI](https://docs.protomaps.com/pmtiles/cli). **Not yet tested with a real extract.**
* `VITE_MAP_TILE_URL=https://.../{z}/{x}/{y}.png` for an online raster provider. Check the
  provider's usage terms. The public OpenStreetMap servers do not allow bulk or offline use.

Set `VITE_MAP_ATTRIBUTION` to whatever your PMTiles or raster provider requires.

## Upgrading an existing database

`uv run alembic upgrade head`. The migration stops with a message if a truck has
overlapping open loading bookings; cancel or finish one and run it again. After the upgrade
a truck needs an active driver with an unexpired licence before it can be dispatched.

## Permissions

| Action | Roles (administrators always) |
|--------|-------------------------------|
| See the map and current positions | any signed-in logistics user |
| Position history | operations, fleet manager, compliance |
| Record a position, edit site coordinates | operations, fleet manager |
| Register and disable devices | fleet manager |
| See drivers' phone and licence details | operations, fleet manager, compliance |

## Delivery orders, order board and trips

The board stage of an order is derived, never stored:

| Stage | Means |
|-------|-------|
| Pending | No loading booking (or the booking was cancelled) |
| Assigned | Truck and bay booked |
| Loading | Truck arrived, loading, or loaded and waiting to leave |
| Dispatched | Truck left the site; not yet confirmed under way |
| In transit | A GPS or manual position after departure, or a manual confirmation |
| Delivered | Arrival recorded (the board shows the last 48 hours) |

"Dispatched" and "In transit" are both `in_transit` dispatches elsewhere in the system, so
existing reports are unchanged. Truck suggestion is a fixed rule: the smallest truck that
fits the weight, has valid documents and a licensed driver, and has no overlapping booking.
Orders travel on one truck; split loads are not supported. Loads booked directly on the
Loading Bays page have no order and are only counted on the board.

## Drivers and delivery monitoring

- A dispatch records who drove at departure; changing a truck's driver later does not
  rewrite history. Older trips were attributed from the assignment history.
- A driver who is off duty, on leave or inactive blocks assignment and dispatch.
- Performance counts delivered trips. "On time" means arrival within the delay grace period.
  Late arrivals have many causes, so the figure is not a judgement of the driver by itself.
- Distance uses odometer readings when both exist, otherwise the route distance.
- Viewers see driver names only: no contacts, licences, incidents or performance.
- The Delivery Monitor refreshes every 30 seconds. "At risk" is a rule: deadline passed,
  expected arrival after the deadline, overdue with the deadline close, not enough travel
  time left, or unassigned within 24 hours of the deadline.
- No messages are sent to drivers or customers; that needs an SMS or email provider.

## Vehicle maintenance

- A truck joins the maintenance register (as `VEH-<registration>`) when its first fault is
  reported. The fault becomes a breakdown and repair work order in Maintenance Operations,
  where technicians work it, issue parts and restore the vehicle.
- While maintenance holds the vehicle it cannot be assigned or dispatched.
- Service plans are due by distance, time, or whichever comes first. "Due soon" is within
  14 days, or within 500 km or 10% of the interval. Distance uses the truck's odometer,
  which updates from deliveries, services and fuel records.
- Cost is recorded service costs plus the cost of spare parts issued to the truck's work
  orders. Downtime, MTBF and MTTR use the Maintenance Operations definitions.
- These are fixed rules on recorded data. The system does not predict failures.

## Fuel

- Consumption is measured between full-tank fills, including any part fills in between.
- A result at least 25% below the truck's median (after three measurements) is marked
  unusual. It is a prompt to check, not proof of misuse.
- Fills are entered by hand; no fuel card or tank sensor is connected.

## Fleet analytics

Compares a period with the one of equal length just before it. Completed deliveries are
counted by arrival date. Utilisation is truck-days with a departure divided by trucks x days.
"Right now" figures ignore the dates. Viewers do not see costs and cannot export.

## Phone and email notifications

Alerts are sent by the background worker (`uv run python -m app.worker`).

1. Phone/browser: run `uv run python -m app.cli generate-push-keys`, add the two lines to
   `.env`, set `LOGITRACK_VAPID_CONTACT=mailto:you@yourdomain`, and restart the API and
   worker. The site must be served over HTTPS (localhost also works). On each phone, sign in,
   open Notifications and choose "Enable on this device". On iPhone, add LogiTrack to the
   Home Screen first.
2. Email: set `LOGITRACK_SMTP_HOST`, `LOGITRACK_SMTP_PORT` (default 587, STARTTLS),
   `LOGITRACK_SMTP_USERNAME`, `LOGITRACK_SMTP_PASSWORD` and `LOGITRACK_SMTP_FROM`.

The worker needs outbound HTTPS to the browser push services and access to the mail server.
A failed send is logged and not retried; the alert stays visible in the app. Alerts that
existed before the upgrade are not sent. Viewers are not sent fault, service or fuel alerts.
SMS is not supported.
