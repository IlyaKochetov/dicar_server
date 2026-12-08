from collections import defaultdict
from dataclasses import dataclass
from heapq import nlargest
from itertools import product
from math import cos, dist, floor, radians, sin

from sqlalchemy.ext.asyncio import AsyncSession

from dicar_server.db.models import VehicleGpsPosition
from dicar_server.models.protocol import GpsHotspot
from dicar_server.services.gps_history import gps_fixes

GPS_GAP_SECONDS = 120
HOTSPOT_RADIUS_METERS = 75
EARTH_RADIUS_METERS = 6_371_000
NEARBY_CELLS = tuple(product((-1, 0, 1), repeat=3))
Coordinates = tuple[float, float, float]
GridCell = tuple[int, int, int]


@dataclass(slots=True)
class Stop:
    fix: VehicleGpsPosition
    coordinates: Coordinates
    seconds: float = 0


def earth_coordinates(fix: VehicleGpsPosition) -> Coordinates:
    latitude, longitude = radians(fix.latitude_deg), radians(fix.longitude_deg)
    horizontal = EARTH_RADIUS_METERS * cos(latitude)
    return (
        horizontal * cos(longitude),
        horizontal * sin(longitude),
        EARTH_RADIUS_METERS * sin(latitude),
    )


def dwell_seconds(previous: Stop, current: Stop) -> float:
    elapsed = current.fix.observed_at - previous.fix.observed_at
    if not 0 < elapsed <= GPS_GAP_SECONDS:
        return 0
    if dist(previous.coordinates, current.coordinates) > min(30, elapsed * 1.5):
        return 0
    return elapsed


def record_stop(stops: dict[GridCell, list[Stop]], current: Stop, seconds: float) -> None:
    x, y, z = (floor(axis / HOTSPOT_RADIUS_METERS) for axis in current.coordinates)
    candidates = (
        stop for dx, dy, dz in NEARBY_CELLS for stop in stops.get((x + dx, y + dy, z + dz), ())
    )
    nearest = min(
        candidates, key=lambda stop: dist(stop.coordinates, current.coordinates), default=None
    )
    if nearest is None or dist(nearest.coordinates, current.coordinates) > HOTSPOT_RADIUS_METERS:
        nearest = Stop(current.fix, current.coordinates)
        stops[(x, y, z)].append(nearest)
    nearest.seconds += seconds


async def gps_hotspots(
    db: AsyncSession, vehicle_id: str, bounds: tuple[float, float]
) -> list[GpsHotspot]:
    stops: dict[GridCell, list[Stop]] = defaultdict(list)
    previous = None
    async for fix in gps_fixes(db, vehicle_id, bounds):
        if fix.accuracy_m is not None and fix.accuracy_m > HOTSPOT_RADIUS_METERS:
            previous = None
            continue
        current = Stop(fix, earth_coordinates(fix))
        if previous is not None and (seconds := dwell_seconds(previous, current)):
            record_stop(stops, previous, seconds)
        previous = current
    return ranked_hotspots(stops)


def ranked_hotspots(stops: dict[GridCell, list[Stop]]) -> list[GpsHotspot]:
    ranked = nlargest(
        5,
        (stop for cell in stops.values() for stop in cell if stop.seconds >= 120),
        key=lambda stop: stop.seconds,
    )
    return [
        GpsHotspot(
            latitude_deg=stop.fix.latitude_deg,
            longitude_deg=stop.fix.longitude_deg,
            seconds=int(stop.seconds),
        )
        for stop in ranked
    ]
