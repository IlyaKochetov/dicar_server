import re
from datetime import datetime
from fractions import Fraction
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)

from dicar_server.models.vehicle_catalog import MODELS_BY_ID, VehicleModel


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Number = Annotated[float, Field(strict=True)]
Percent = Annotated[float, Field(strict=True, ge=0, le=100)]
Boolean = Annotated[bool, Field(strict=True)]
Quality = Literal["measured", "derived", "unknown"]
EXTENDED_FIELDS = frozenset(
    {"altitude_m", "trip_distance_km", "trip_electric_kwh_per_100km", "trip_fuel_l_per_100km"}
)
HEAD_UNIT_FIELDS = frozenset({"gps_position", "hardware_info"})
LEGACY_FIELDS = {
    "range_km": "electric_range_km",
    "cabin_temp_c": "inside_temp_c",
    "climate_target_c": "driver_target_c",
    "connector_status": "charge_connector_connected",
}


class Wheels(Model):
    fl: Number | None = None
    fr: Number | None = None
    rl: Number | None = None
    rr: Number | None = None


class Windows(Model):
    fl: Percent | None = None
    fr: Percent | None = None
    rl: Percent | None = None
    rr: Percent | None = None


class Doors(Model):
    fl: Boolean | None = None
    fr: Boolean | None = None
    rl: Boolean | None = None
    rr: Boolean | None = None
    hood: Boolean | None = None
    trunk: Boolean | None = None


RadarLevel = Annotated[int, Field(strict=True)]


class Radar(Model):
    front_left: RadarLevel | None = None
    front_left_mid: RadarLevel | None = None
    front_right_mid: RadarLevel | None = None
    front_right: RadarLevel | None = None
    rear_left: RadarLevel | None = None
    rear_mid: RadarLevel | None = None
    rear_right: RadarLevel | None = None
    left: RadarLevel | None = None
    right: RadarLevel | None = None
    reverse_switch_on: Boolean | None = None

    @model_validator(mode="after")
    def validate_levels(self):
        for name in type(self).model_fields:
            value = getattr(self, name)
            if name != "reverse_switch_on" and value is not None and value not in (*range(7), 14):
                raise ValueError("Radar level must be 0–6 or 14; distance is not defined")
        return self


SeatLevel = Annotated[int, Field(strict=True, ge=0, le=3)]
NonnegativeInteger = Annotated[int, Field(strict=True, ge=0)]
ModelName = Annotated[str, Field(strict=True, max_length=128)]


class HeadUnitObservation(Model):
    observed_at: AwareDatetime

    @field_validator("observed_at", mode="before")
    @classmethod
    def require_utc_timestamp(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt]"
            r"[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:[Zz]|\+00:00)",
            value,
        ):
            raise ValueError("Observation timestamp must be UTC RFC 3339")
        return value


class GpsPosition(HeadUnitObservation):
    latitude_deg: Number = Field(ge=-90, le=90)
    longitude_deg: Number = Field(ge=-180, le=180)
    accuracy_m: Number | None = Field(default=None, ge=0)


class HardwareInfo(HeadUnitObservation):
    device_model: ModelName | None = None
    cpu_model: ModelName | None = None
    cpu_usage_percent: Percent | None = None
    ram_total_bytes: NonnegativeInteger | None = None
    ram_available_bytes: NonnegativeInteger | None = None
    max_temperature_c: Number | None = None
    uptime_s: NonnegativeInteger | None = None


class State(Model):
    observed_at: AwareDatetime
    source: Literal["byd_auto", "di_plus", "mock"] | None = None
    quality: dict[str, Quality] = Field(default_factory=dict)
    speed_kmh: Number | None = Field(default=None, ge=0)
    engine_rpm: Number | None = None
    motor_rpm_front: Number | None = None
    motor_rpm_rear: Number | None = None
    power_kw: Number | None = None
    motor_power_kw: Number | None = None
    engine_power_kw: Number | None = None
    accelerator_percent: Percent | None = None
    brake_percent: Percent | None = None
    gear: Literal["P", "R", "N", "D", "S"] | None = None
    work_mode: Literal["ev", "hev", "forced_ev"] | None = None
    drive_mode: Literal["eco", "normal", "sport"] | None = None
    soc_percent: Percent | None = None
    battery_temp_max_c: Number | None = None
    battery_temp_min_c: Number | None = None
    battery_temp_avg_c: Number | None = None
    battery_voltage_v: Number | None = None
    cell_voltage_max_v: Number | None = None
    cell_voltage_min_v: Number | None = None
    battery_current_a: Number | None = None
    battery_power_kw: Number | None = None
    charge_connector_connected: Boolean | None = None
    charging_status: Literal["not_charging", "charging", "complete"] | None = None
    electric_range_km: Number | None = Field(default=None, ge=0)
    fuel_range_km: Number | None = Field(default=None, ge=0)
    fuel_percent: Percent | None = None
    voltage_12v: Number | None = None
    instant_electric_kwh_per_100km: Number | None = None
    instant_fuel_l_per_100km: Number | None = None
    trip_electric_kwh_per_100km: Number | None = None
    trip_fuel_l_per_100km: Number | None = None
    climate_on: Boolean | None = None
    climate_auto: Boolean | None = None
    driver_target_c: Number | None = None
    passenger_target_c: Number | None = None
    fan_level: Annotated[int, Field(strict=True, ge=0, le=7)] | None = None
    wind_mode: Literal["face", "face_feet", "feet", "feet_defrost", "defrost"] | None = None
    cycle_mode: Literal["inner", "outer"] | None = None
    inside_temp_c: Number | None = None
    outside_temp_c: Number | None = None
    driver_heat_level: SeatLevel | None = None
    passenger_heat_level: SeatLevel | None = None
    driver_vent_level: SeatLevel | None = None
    passenger_vent_level: SeatLevel | None = None
    driver_belt_fastened: Boolean | None = None
    passenger_belt_fastened: Boolean | None = None
    passenger_present: Boolean | None = None
    doors: Doors | None = None
    windows_percent: Windows | None = None
    sunroof_percent: Percent | None = None
    sunshade_percent: Percent | None = None
    window_anti_pinch: Boolean | None = None
    tire_pressure_kpa: Wheels | None = None
    tire_temp_c: Wheels | None = None
    steering_angle_deg: Number | None = None
    turn_left: Boolean | None = None
    turn_right: Boolean | None = None
    radar: Radar | None = None
    odometer_km: Number | None = Field(default=None, ge=0)
    trip_distance_km: Number | None = Field(default=None, ge=0)
    altitude_m: Number | None = None
    slope_deg: Number | None = None
    pm25_ug_m3: Number | None = None
    gps_position: GpsPosition | None = None
    hardware_info: HardwareInfo | None = None

    @model_validator(mode="before")
    @classmethod
    def legacy_snapshot(cls, value):
        if not isinstance(value, dict):
            return value
        data = dict(value)
        for old, new in LEGACY_FIELDS.items():
            if old not in data:
                continue
            if new in data:
                raise ValueError("Do not combine legacy and canonical field names")
            old_value = data.pop(old)
            if old == "connector_status":
                if old_value not in ("connected", "disconnected", "unknown", None):
                    raise ValueError("Invalid legacy connector state")
                old_value = {"connected": True, "disconnected": False}.get(old_value)
            data[new] = old_value
        if data.get("source") == "vehicle_repository":
            data["source"] = None  # The original backend did not record the physical source.
        if isinstance(data.get("quality"), str) and data["quality"] in {
            "valid",
            "partial",
            "unavailable",
        }:
            data["quality"] = {}  # Legacy snapshot-wide quality does not prove field provenance.
        if data.get("charging_status") in ("paused", "fault", "unknown"):
            data["charging_status"] = None
        if data.get("gear") == "unknown":
            data["gear"] = None
        return data

    @model_validator(mode="after")
    def quality_fields(self):
        fields = type(self).model_fields.keys() - (HEAD_UNIT_FIELDS | {"observed_at", "source", "quality"})
        if self.quality.keys() - fields:
            raise ValueError("Quality keys must reference allowlisted observations")
        return self

    @model_serializer(mode="wrap")
    def serialize_state(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        for name in (EXTENDED_FIELDS | HEAD_UNIT_FIELDS) - self.model_fields_set:
            data.pop(name, None)
        return data


class Sharing(Model):
    extended_sharing_enabled: Boolean


class GpsHistorySetting(Model):
    enabled: Boolean


class GpsHistory(GpsHistorySetting):
    points: list[GpsPosition]


class GpsHotspot(Model):
    latitude_deg: Number
    longitude_deg: Number
    seconds: Annotated[int, Field(gt=0)]


class Capabilities(Model):
    actions: list[Literal["climate.power", "climate.auto", "climate.temperature"]] = Field(
        default_factory=list, max_length=3
    )
    temperature_min_c: float | None = Field(default=None, ge=0, le=50, strict=True)
    temperature_max_c: float | None = Field(default=None, ge=0, le=50, strict=True)
    temperature_step_c: float | None = Field(default=None, gt=0, strict=True)
    remote_enabled: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_range(self):
        if "climate.temperature" in self.actions and (
            self.temperature_min_c is None
            or self.temperature_max_c is None
            or self.temperature_step_c is None
            or self.temperature_min_c > self.temperature_max_c
        ):
            raise ValueError("Temperature capability requires an ordered range and positive step")
        return self

    def supports_temperature(self, celsius: float) -> bool:
        if (
            self.temperature_min_c is None
            or self.temperature_max_c is None
            or self.temperature_step_c is None
        ):
            return False
        lower, upper, step, value = (
            Fraction(str(number))
            for number in (
                self.temperature_min_c,
                self.temperature_max_c,
                self.temperature_step_c,
                celsius,
            )
        )
        return lower <= value <= upper and (value - lower) % step == 0


class Power(Model):
    enabled: bool = Field(strict=True)


class Temperature(Model):
    zone: Literal["driver", "passenger"]
    celsius: float = Field(
        strict=True, ge=0, le=50, validation_alias=AliasChoices("celsius", "temperature_c")
    )


class PowerCommand(Model):
    action: Literal["climate.power", "climate.auto"]
    parameters: Power


class TemperatureCommand(Model):
    action: Literal["climate.temperature"]
    parameters: Temperature


CommandRequest = Annotated[PowerCommand | TemperatureCommand, Field(discriminator="action")]


class Result(Model):
    command_id: UUID
    status: Literal["confirmed", "sent_unconfirmed", "rejected", "unsupported", "failed", "expired"]
    detail_code: (
        Literal["moving", "stale", "disabled", "unsupported", "readback_timeout", "execution_error"]
        | None
    ) = None


class Envelope(Model):
    version: Literal[1]
    type: Literal[
        "vehicle.state", "vehicle.capabilities", "command.result", "heartbeat", "vehicle.subscribe"
    ]
    message_id: UUID
    timestamp: AwareDatetime
    payload: dict = Field(default_factory=dict)


class Subscription(Model):
    vehicle_id: UUID


class Credentials(Model):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=1024)


class Refresh(Model):
    refresh_token: str = Field(min_length=32, max_length=256)


class Claim(Model):
    qr_secret: str = Field(min_length=20, max_length=128)


class Confirm(Model):
    display_name: str = Field(default="My vehicle", min_length=1, max_length=80)


class TokenPair(Model):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"]
    expires_in: int


class Account(Model):
    id: UUID
    email: str
    registration_mode: Literal["disabled"]


class PairingStarted(Model):
    pairing_id: UUID
    qr_secret: str
    car_secret: str
    expires_at: AwareDatetime
    qr_uri: str


class PairingStatus(Model):
    state: Literal["pending", "claimed"]
    claiming_identity: str | None
    expires_at: AwareDatetime


class PairingClaimed(Model):
    state: Literal["claimed"]


class PairingCancelled(Model):
    state: Literal["cancelled"]


class DeviceCredential(Model):
    device_credential: str


class PairedVehicle(DeviceCredential):
    vehicle_id: UUID


def utc(value: float | None) -> str | None:
    if value is None:
        return None
    from datetime import UTC

    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


class Snapshot(Model):
    vehicle_id: UUID
    online: bool
    stale: bool
    connection: Literal["offline", "online_with_stale_state", "online_with_fresh_state"]
    observed_at: AwareDatetime | None
    received_at: AwareDatetime | None
    state: State | None


class VehicleProfile(Model):
    display_name: str
    color: str | None = None
    paint_id: str | None = None
    model_id: str | None = None
    model_year: int | None = None
    model: VehicleModel | None = None


class VehicleProfileUpdate(Model):
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ] | None = None
    color: Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$", to_lower=True)] | None = None
    paint_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    model_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    model_year: Annotated[int, Field(strict=True, ge=1900, le=2100)] | None = None

    @field_validator("display_name")
    @classmethod
    def require_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Vehicle name cannot be cleared")
        return value

    @field_validator("model_id")
    @classmethod
    def known_model(cls, value: str | None) -> str | None:
        if value is not None and value not in MODELS_BY_ID:
            raise ValueError("Unknown vehicle model")
        return value


class VehicleSummary(Snapshot, VehicleProfile):
    id: UUID


class VehicleDetail(VehicleSummary):
    last_seen_at: AwareDatetime | None
    protocol_version: Literal[1]
    capabilities: Capabilities | None
    extended_sharing_enabled: bool
    gps_history_enabled: bool


class CommandResponse(Model):
    command_id: UUID
    action: Literal["climate.power", "climate.auto", "climate.temperature"]
    parameters: Power | Temperature
    status: Literal[
        "accepted",
        "delivered",
        "confirmed",
        "sent_unconfirmed",
        "rejected",
        "unsupported",
        "failed",
        "expired",
    ]
    detail_code: str | None
    created_at: AwareDatetime
    expires_at: AwareDatetime
