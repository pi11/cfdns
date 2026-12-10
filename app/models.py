from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Account(TimestampMixin, Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    encrypted_token: Mapped[str] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_error: Mapped[str | None] = mapped_column(Text)

    zones: Mapped[list[Zone]] = relationship(back_populates="account", cascade="all, delete-orphan")


class OVHAccount(TimestampMixin, Base):
    __tablename__ = "ovh_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    encrypted_token: Mapped[str] = mapped_column(Text)
    endpoint: Mapped[str] = mapped_column(String(16), default="ovh-eu", server_default="ovh-eu")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_error: Mapped[str | None] = mapped_column(Text)

    services: Mapped[list[OVHService]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )


class OVHService(TimestampMixin, Base):
    __tablename__ = "ovh_services"
    __table_args__ = (
        UniqueConstraint("account_id", "ovh_id"),
        Index("ix_ovh_services_ips", "ips"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("ovh_accounts.id", ondelete="CASCADE"))
    ovh_id: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(253), index=True)
    canonical_name: Mapped[str | None] = mapped_column(String(253), index=True)
    service_type: Mapped[str] = mapped_column(String(100), default="unknown")
    status: Mapped[str | None] = mapped_column(String(64))
    region: Mapped[str | None] = mapped_column(String(100))
    ips: Mapped[str | None] = mapped_column(Text)
    price: Mapped[str | None] = mapped_column(String(100))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    auto_renew: Mapped[bool | None] = mapped_column(Boolean)
    cancellation_scheduled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    cancellation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_json: Mapped[str | None] = mapped_column(Text)

    account: Mapped[OVHAccount] = relationship(back_populates="services")
    expiration_notification_state: Mapped[OVHExpirationNotificationState | None] = relationship(
        back_populates="service", cascade="all, delete-orphan", uselist=False
    )

    @property
    def ip_list(self) -> list[str]:
        return json.loads(self.ips) if self.ips else []

    @property
    def has_zero_price(self) -> bool:
        if not self.price:
            return False
        match = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", self.price)
        if not match:
            return False
        try:
            return Decimal(match.group().replace(",", "")) == 0
        except InvalidOperation:
            return False

    @property
    def expiration_display_status(self) -> str:
        if self.cancellation_scheduled:
            return "danger"
        if self.auto_renew is True:
            return "ok"
        if self.expires_at is None or self.auto_renew is None:
            return "pending"
        expires_at = self.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        remaining = expires_at - datetime.now(UTC)
        if remaining <= timedelta(days=1):
            return "danger"
        if remaining <= timedelta(days=14):
            return "warning"
        if remaining <= timedelta(days=30):
            return "notice"
        return "ok"

    @property
    def effective_end_at(self) -> datetime | None:
        if self.cancellation_scheduled and self.cancellation_at is not None:
            return self.cancellation_at
        return self.expires_at


class OVHExpirationNotificationState(TimestampMixin, Base):
    __tablename__ = "ovh_expiration_notification_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(
        ForeignKey("ovh_services.id", ondelete="CASCADE"), unique=True, index=True
    )
    state_key: Mapped[str] = mapped_column(String(64))

    service: Mapped[OVHService] = relationship(back_populates="expiration_notification_state")


class AppSettings(TimestampMixin, Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    encrypted_telegram_token: Mapped[str | None] = mapped_column(Text)
    encrypted_telegram_proxy: Mapped[str | None] = mapped_column(Text)
    encrypted_global_proxy: Mapped[str | None] = mapped_column(Text)
    liveinternet_email: Mapped[str | None] = mapped_column(String(320))
    encrypted_liveinternet_password: Mapped[str | None] = mapped_column(Text)
    encrypted_anticaptcha_key: Mapped[str | None] = mapped_column(Text)
    telegram_bot_username: Mapped[str | None] = mapped_column(String(100))
    telegram_chat_id: Mapped[str | None] = mapped_column(String(32))
    hide_included_services: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    ssl_check_use_global_proxy: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )


class LiveInternetRegistration(TimestampMixin, Base):
    __tablename__ = "liveinternet_registrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    hostname: Mapped[str] = mapped_column(String(253), unique=True, index=True)


class SSLNotificationState(TimestampMixin, Base):
    __tablename__ = "ssl_notification_states"
    __table_args__ = (UniqueConstraint("record_id", "ip_address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), index=True
    )
    ip_address: Mapped[str] = mapped_column(String(45))
    state_key: Mapped[str] = mapped_column(String(64))


class PingNotificationState(TimestampMixin, Base):
    __tablename__ = "ping_notification_states"
    __table_args__ = (UniqueConstraint("record_id", "ip_address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), index=True
    )
    ip_address: Mapped[str] = mapped_column(String(45))
    state_key: Mapped[str] = mapped_column(String(64))


class HTTPNotificationState(TimestampMixin, Base):
    __tablename__ = "http_notification_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), unique=True, index=True
    )
    state_key: Mapped[str] = mapped_column(String(64))


class HTTPDirectNotificationState(TimestampMixin, Base):
    __tablename__ = "http_direct_notification_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), unique=True, index=True
    )
    state_key: Mapped[str] = mapped_column(String(64))


class ATWAccount(TimestampMixin, Base):
    __tablename__ = "atw_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    username: Mapped[str] = mapped_column(String(253))
    encrypted_token: Mapped[str] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_error: Mapped[str | None] = mapped_column(Text)
    services: Mapped[list[ATWService]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )


class ATWService(TimestampMixin, Base):
    __tablename__ = "atw_services"
    __table_args__ = (
        UniqueConstraint("account_id", "atw_id"),
        Index("ix_atw_services_ips", "ips"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("atw_accounts.id", ondelete="CASCADE"))
    atw_id: Mapped[str] = mapped_column(String(160))
    customer_id: Mapped[str] = mapped_column(String(64))
    customer_name: Mapped[str | None] = mapped_column(String(253))
    name: Mapped[str] = mapped_column(String(253), index=True)
    service_type: Mapped[str] = mapped_column(String(100), default="unknown")
    status: Mapped[str | None] = mapped_column(String(64))
    region: Mapped[str | None] = mapped_column(String(100))
    ips: Mapped[str | None] = mapped_column(Text)
    price: Mapped[str | None] = mapped_column(String(100))
    raw_json: Mapped[str | None] = mapped_column(Text)
    account: Mapped[ATWAccount] = relationship(back_populates="services")

    @property
    def ip_list(self) -> list[str]:
        return json.loads(self.ips) if self.ips else []


class Zone(TimestampMixin, Base):
    __tablename__ = "zones"
    __table_args__ = (UniqueConstraint("account_id", "cloudflare_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    cloudflare_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(253), index=True)
    status: Mapped[str] = mapped_column(String(32), default="unknown")

    account: Mapped[Account] = relationship(back_populates="zones")
    records: Mapped[list[DNSRecord]] = relationship(
        back_populates="zone", cascade="all, delete-orphan"
    )


class DNSRecord(TimestampMixin, Base):
    __tablename__ = "dns_records"
    __table_args__ = (
        UniqueConstraint("zone_id", "cloudflare_id"),
        Index("ix_dns_records_search", "name", "content", "cloudflare_comment"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"))
    cloudflare_id: Mapped[str] = mapped_column(String(64))
    record_type: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(253), index=True)
    content: Mapped[str] = mapped_column(Text, index=True)
    ttl: Mapped[int] = mapped_column(Integer, default=1)
    proxied: Mapped[bool | None] = mapped_column(Boolean)
    proxiable: Mapped[bool] = mapped_column(Boolean, default=False)
    cloudflare_comment: Mapped[str | None] = mapped_column(Text)
    local_comment: Mapped[str | None] = mapped_column(Text)
    data_json: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int | None] = mapped_column(Integer)
    ssl_check_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    ping_check_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    http_check_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    http_check_direct_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    http_check_scheme: Mapped[str] = mapped_column(
        String(5), default="https", server_default="https"
    )
    http_check_path: Mapped[str] = mapped_column(String(2048), default="/", server_default="/")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    zone: Mapped[Zone] = relationship(back_populates="records")
    ssl_results: Mapped[list[SSLCheckResult]] = relationship(
        back_populates="record", cascade="all, delete-orphan"
    )
    ping_results: Mapped[list[PingCheckResult]] = relationship(
        back_populates="record", cascade="all, delete-orphan"
    )
    http_result: Mapped[HTTPCheckResult | None] = relationship(
        back_populates="record", cascade="all, delete-orphan", uselist=False
    )
    http_direct_result: Mapped[HTTPDirectCheckResult | None] = relationship(
        back_populates="record", cascade="all, delete-orphan", uselist=False
    )

    @property
    def http_check_url(self) -> str:
        return f"{self.http_check_scheme}://{self.name}{self.http_check_path}"

    @property
    def http_display_status(self) -> str:
        if self.http_result is None:
            return "pending"
        return "ok" if self.http_result.status == "healthy" else "danger"

    @property
    def http_direct_display_status(self) -> str:
        if self.http_direct_result is None:
            return "pending"
        return "ok" if self.http_direct_result.status == "healthy" else "danger"

    @property
    def ping_display_status(self) -> str:
        if not self.ping_results:
            return "pending"
        all_reachable = all(result.status == "reachable" for result in self.ping_results)
        return "ok" if all_reachable else "danger"

    @property
    def ping_average_latency_ms(self) -> float | None:
        latencies = [
            result.latency_ms
            for result in self.ping_results
            if result.status == "reachable" and result.latency_ms is not None
        ]
        return sum(latencies) / len(latencies) if latencies else None

    @property
    def ssl_earliest_expiry(self) -> datetime | None:
        expirations = [
            result.certificate_expires_at
            for result in self.ssl_results
            if result.certificate_expires_at is not None
        ]
        return min(expirations) if expirations else None

    @property
    def ssl_display_status(self) -> str:
        if not self.ssl_results:
            return "pending"
        if any(result.status != "valid" for result in self.ssl_results):
            return "danger"
        earliest = self.ssl_earliest_expiry
        if earliest is None:
            return "danger"
        if earliest.tzinfo is None:
            earliest = earliest.replace(tzinfo=UTC)
        remaining = earliest - datetime.now(UTC)
        if remaining <= timedelta(days=14):
            return "danger" if remaining.total_seconds() <= 0 else "warning"
        if remaining <= timedelta(days=30):
            return "notice"
        return "ok"


class SSLCheckResult(Base):
    __tablename__ = "ssl_check_results"
    __table_args__ = (UniqueConstraint("record_id", "ip_address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), index=True
    )
    ip_address: Mapped[str] = mapped_column(String(45))
    certificate_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), index=True)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    record: Mapped[DNSRecord] = relationship(back_populates="ssl_results")


class PingCheckResult(Base):
    __tablename__ = "ping_check_results"
    __table_args__ = (UniqueConstraint("record_id", "ip_address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), index=True
    )
    ip_address: Mapped[str] = mapped_column(String(45))
    status: Mapped[str] = mapped_column(String(32), index=True)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    record: Mapped[DNSRecord] = relationship(back_populates="ping_results")


class HTTPCheckResult(Base):
    __tablename__ = "http_check_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), unique=True, index=True
    )
    url: Mapped[str] = mapped_column(String(2400))
    final_url: Mapped[str | None] = mapped_column(String(2400))
    status: Mapped[str] = mapped_column(String(32), index=True)
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    record: Mapped[DNSRecord] = relationship(back_populates="http_result")


class HTTPDirectCheckResult(Base):
    __tablename__ = "http_direct_check_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("dns_records.id", ondelete="CASCADE"), unique=True, index=True
    )
    url: Mapped[str] = mapped_column(String(2400))
    final_url: Mapped[str | None] = mapped_column(String(2400))
    origin: Mapped[str] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(32), index=True)
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    record: Mapped[DNSRecord] = relationship(back_populates="http_direct_result")


class CheckLog(Base):
    """Append-only history of every SSL, ping, and GET check result."""

    __tablename__ = "check_logs"
    __table_args__ = (Index("ix_check_logs_record_checked", "record_id", "checked_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    check_type: Mapped[str] = mapped_column(String(8), index=True)
    # Logs outlive the record so its history stays readable after deletion.
    record_id: Mapped[int | None] = mapped_column(
        ForeignKey("dns_records.id", ondelete="SET NULL")
    )
    record_name: Mapped[str] = mapped_column(String(253))
    target: Mapped[str] = mapped_column(String(2400))
    status: Mapped[str] = mapped_column(String(32), index=True)
    success: Mapped[bool] = mapped_column(Boolean, index=True)
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    certificate_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
