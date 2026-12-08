import time
import uuid

from sqlalchemy import JSON, Float, ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def identifier() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(default="active")
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[float] = mapped_column(Float)
    revoked_at: Mapped[float | None] = mapped_column(Float)


class Vehicle(Base):
    __tablename__ = "vehicles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(80), default="My vehicle")
    color: Mapped[str | None] = mapped_column(String(7))
    paint_id: Mapped[str | None] = mapped_column(String(64))
    model_id: Mapped[str | None] = mapped_column(String(64))
    model_year: Mapped[int | None]
    extended_sharing_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    gps_history_since: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    last_seen_at: Mapped[float | None] = mapped_column(Float)
    revoked_at: Mapped[float | None] = mapped_column(Float)


class VehicleCredential(Base):
    __tablename__ = "vehicle_credentials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.id"), index=True)
    credential_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    last_used_at: Mapped[float | None] = mapped_column(Float)
    revoked_at: Mapped[float | None] = mapped_column(Float)


class Pairing(Base):
    __tablename__ = "pairings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    qr_hash: Mapped[str] = mapped_column(String(64))
    car_hash: Mapped[str] = mapped_column(String(64))
    claimed_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[float] = mapped_column(Float, index=True)
    state: Mapped[str] = mapped_column(default="pending")
    consumed_at: Mapped[float | None] = mapped_column(Float)


class VehicleState(Base):
    __tablename__ = "vehicle_state"
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.id"), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    observed_at: Mapped[float] = mapped_column(Float)
    received_at: Mapped[float] = mapped_column(Float)


class VehicleGpsPosition(Base):
    __tablename__ = "vehicle_gps_positions"
    vehicle_id: Mapped[str] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), primary_key=True
    )
    observed_at: Mapped[float] = mapped_column(Float, primary_key=True)
    latitude_deg: Mapped[float] = mapped_column(Float)
    longitude_deg: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float)


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (UniqueConstraint("vehicle_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    parameters: Mapped[dict] = mapped_column(JSON)
    idempotency_key: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(default="accepted")
    detail_code: Mapped[str | None]
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    expires_at: Mapped[float] = mapped_column(Float, index=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    actor_type: Mapped[str]
    actor_id: Mapped[str | None]
    vehicle_id: Mapped[str | None]
    event_type: Mapped[str]
    timestamp: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    redacted_metadata: Mapped[dict] = mapped_column(JSON, default=dict)


Index("ix_commands_vehicle_created", Command.vehicle_id, Command.created_at)
