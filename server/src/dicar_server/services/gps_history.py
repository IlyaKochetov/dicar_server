from collections.abc import AsyncIterator

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dicar_server.db.models import Vehicle, VehicleGpsPosition
from dicar_server.models.protocol import State, utc

GPS_SAMPLE_SECONDS = 10
GPS_QUERY_MAX_SECONDS = 26 * 3600


async def disable_gps_history(db: AsyncSession, vehicle: Vehicle) -> None:
    vehicle.gps_history_since = None
    await db.execute(delete(VehicleGpsPosition).where(VehicleGpsPosition.vehicle_id == vehicle.id))


async def archive_gps_fix(db: AsyncSession, vehicle: Vehicle, state: State) -> None:
    since = vehicle.gps_history_since
    if since is None:
        return
    if "gps_position" not in state.model_fields_set:
        await disable_gps_history(db, vehicle)
        return
    fix = state.gps_position
    if fix is None:
        return
    observed = fix.observed_at.timestamp()
    if observed < since:
        return
    last = await db.scalar(
        select(VehicleGpsPosition.observed_at)
        .where(VehicleGpsPosition.vehicle_id == vehicle.id)
        .order_by(VehicleGpsPosition.observed_at.desc())
        .limit(1)
    )
    if last is None or observed >= last + GPS_SAMPLE_SECONDS:
        db.add(
            VehicleGpsPosition(
                vehicle_id=vehicle.id,
                observed_at=observed,
                latitude_deg=fix.latitude_deg,
                longitude_deg=fix.longitude_deg,
                accuracy_m=fix.accuracy_m,
            )
        )


async def gps_positions(
    db: AsyncSession, vehicle_id: str, bounds: tuple[float, float] | None = None
) -> AsyncIterator[dict]:
    async for point in gps_fixes(db, vehicle_id, bounds):
        yield {
            "observed_at": utc(point.observed_at),
            "latitude_deg": point.latitude_deg,
            "longitude_deg": point.longitude_deg,
            "accuracy_m": point.accuracy_m,
        }


async def gps_fixes(
    db: AsyncSession, vehicle_id: str, bounds: tuple[float, float] | None = None
) -> AsyncIterator[VehicleGpsPosition]:
    query = (
        select(VehicleGpsPosition)
        .where(VehicleGpsPosition.vehicle_id == vehicle_id)
        .order_by(VehicleGpsPosition.observed_at)
        .execution_options(yield_per=1000)
    )
    if bounds is not None:
        start, end = bounds
        query = query.where(
            VehicleGpsPosition.observed_at >= start, VehicleGpsPosition.observed_at < end
        )
    points = await db.stream_scalars(query)
    try:
        async for point in points:
            yield point
    finally:
        await points.close()
