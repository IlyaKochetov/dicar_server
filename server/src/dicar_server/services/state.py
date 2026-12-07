import time

from dicar_server.db.models import Vehicle, VehicleState
from dicar_server.models.protocol import EXTENDED_FIELDS, HEAD_UNIT_FIELDS, State, utc


def shared_state(state: State, extended: bool, *, include_head_unit_telemetry: bool = True) -> dict:
    data = state.model_dump(
        mode="json", exclude=None if include_head_unit_telemetry else set(HEAD_UNIT_FIELDS)
    )
    if not extended:
        for name in EXTENDED_FIELDS:
            data.pop(name, None)
        data["quality"] = {k: v for k, v in data["quality"].items() if k not in EXTENDED_FIELDS}
    return data


async def snapshot(app, db, vehicle_id: str, *, include_head_unit_telemetry: bool = False) -> dict:
    record = await db.get(VehicleState, vehicle_id)
    vehicle = await db.get(Vehicle, vehicle_id)
    car = app.state.registry.cars.get(vehicle_id)
    online = app.state.registry.online(vehicle_id)
    stale = (
        not record
        or not car
        or record.received_at < car.connected_at
        or time.time() - min(record.observed_at, record.received_at)
        > app.state.settings.status_ttl_seconds
    )
    return {
        "vehicle_id": vehicle_id,
        "online": online,
        "stale": stale,
        "connection": "offline"
        if not online
        else ("online_with_stale_state" if stale else "online_with_fresh_state"),
        "observed_at": utc(record.observed_at) if record else None,
        "received_at": utc(record.received_at) if record else None,
        "state": shared_state(
            State.model_validate(record.snapshot),
            bool(vehicle and vehicle.extended_sharing_enabled),
            include_head_unit_telemetry=include_head_unit_telemetry,
        )
        if record
        else None,
    }
