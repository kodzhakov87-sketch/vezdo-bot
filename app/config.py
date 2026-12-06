from __future__ import annotations

from functools import cached_property
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain import Language


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    bot_token: SecretStr
    admin_ids: str = ""
    admin_chat_id: int | None = None
    provider_channel_id: int | None = None

    database_path: Path = Path("data/vezdo.db")
    timezone: str = "Europe/Podgorica"
    default_language: Language = Language.RU

    commission_bps: int = Field(default=1000, ge=0, le=10_000)
    commission_debt_limit_cents: int = Field(default=1000, ge=0)
    unpaid_order_limit: int = Field(default=2, ge=1)
    max_client_offers: int = Field(default=3, ge=1, le=10)

    parking_paid_enabled: bool = False
    parking_service_fee_cents: int = Field(default=150, ge=0, le=10_000)
    parking_extension_fee_cents: int = Field(default=50, ge=0, le=10_000)
    parking_max_hours: int = Field(default=24, ge=1, le=168)
    parking_reminder_minutes: int = Field(default=10, ge=1, le=120)
    parking_android_url: str = (
        "https://play.google.com/store/apps/details?id=com.inovatechit.scancard.budva"
    )
    parking_ios_url: str = "https://apps.apple.com/app/parking-servis-budva/id6782967840"
    parking_payment_bank_me: str = (
        "Администратор пришлёт реквизиты черногорского счёта. Не отправляйте данные карты "
        "и коды подтверждения в Telegram."
    )
    parking_payment_russian_card: str = (
        "Администратор сообщит сумму в рублях и реквизиты для перевода. Курс фиксируется "
        "до оплаты. Не отправляйте данные карты и коды подтверждения."
    )
    parking_payment_usdt: str = (
        "Администратор пришлёт адрес сети и точную сумму. Перед переводом проверьте сеть."
    )
    parking_payment_other: str = "Администратор предложит доступный безналичный способ."

    tow_check_enabled: bool = False

    google_sheet_id: str | None = None
    google_service_account_file: Path | None = None
    payment_instructions: str = "Свяжитесь с администратором для получения реквизитов."
    support_contact: str = "@vezdo_support"
    support_enabled: bool = False
    estate_public_url: str = ""
    estate_database_path: Path = Path("data/estate.db")

    @field_validator("google_sheet_id", mode="before")
    @classmethod
    def empty_sheet_id_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @cached_property
    def admin_id_set(self) -> frozenset[int]:
        values = [item.strip() for item in self.admin_ids.split(",") if item.strip()]
        return frozenset(int(item) for item in values)

    @property
    def database_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.database_path.as_posix()}"

    def ensure_directories(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        (self.database_path.parent / "backups").mkdir(parents=True, exist_ok=True)

    def parking_fee_cents(self, *, extension: bool = False) -> int:
        if not self.parking_paid_enabled:
            return 0
        return self.parking_extension_fee_cents if extension else self.parking_service_fee_cents

    def parking_payment_text(self, method: str) -> str:
        return {
            "bank_me": self.parking_payment_bank_me,
            "russian_card": self.parking_payment_russian_card,
            "usdt": self.parking_payment_usdt,
            "other": self.parking_payment_other,
        }.get(method, self.parking_payment_other)
