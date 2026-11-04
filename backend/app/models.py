from datetime import datetime, time
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

TZ = TIMESTAMP(timezone=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("glucose_unit IN ('mmol/L', 'mg/dL')", name="glucose_unit"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    glucose_unit: Mapped[str] = mapped_column(String(10), server_default="mmol/L")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())

    ratio_periods: Mapped[list["RatioPeriod"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", order_by="RatioPeriod.start_time"
    )
    meals: Mapped[list["Meal"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class RatioPeriod(Base):
    """A time-of-day block of insulin settings.
    A user with one ratio all day has a single row starting at 00:00."""

    __tablename__ = "ratio_periods"
    __table_args__ = (
        UniqueConstraint("user_id", "start_time"),
        CheckConstraint("carb_ratio > 0", name="carb_ratio_positive"),
        CheckConstraint("correction_factor > 0", name="correction_factor_positive"),
        CheckConstraint("target_glucose > 0", name="target_glucose_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    start_time: Mapped[time] = mapped_column(Time)
    carb_ratio: Mapped[Decimal] = mapped_column(Numeric(5, 2))         # grams of carbs per 1 unit
    correction_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # glucose drop per 1 unit
    target_glucose: Mapped[Decimal] = mapped_column(Numeric(5, 1))

    user: Mapped["User"] = relationship(back_populates="ratio_periods")


class Food(Base):
    """Local cache of Open Food Facts lookups (plus manually entered foods)."""

    __tablename__ = "foods"
    __table_args__ = (
        CheckConstraint("carbs_per_100g >= 0 AND carbs_per_100g <= 100", name="carbs_range"),
        CheckConstraint("source IN ('openfoodfacts', 'manual')", name="source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    brand: Mapped[Optional[str]] = mapped_column(String(255))
    carbs_per_100g: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    source: Mapped[str] = mapped_column(String(20), server_default="openfoodfacts")
    fetched_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Meal(Base):
    __tablename__ = "meals"
    __table_args__ = (
        CheckConstraint("source IN ('barcode', 'photo', 'manual')", name="source"),
        CheckConstraint("total_carbs_g >= 0", name="total_carbs_non_negative"),
        Index("ix_meals_user_eaten", "user_id", "eaten_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    eaten_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    source: Mapped[str] = mapped_column(String(10))
    total_carbs_g: Mapped[Decimal] = mapped_column(Numeric(6, 1))

    user: Mapped["User"] = relationship(back_populates="meals")
    items: Mapped[list["MealItem"]] = relationship(back_populates="meal", cascade="all, delete-orphan")


class MealItem(Base):
    """One food on a plate. A photo meal can produce several items."""

    __tablename__ = "meal_items"
    __table_args__ = (
        CheckConstraint("carbs_g >= 0", name="carbs_non_negative"),
        CheckConstraint(
            "ai_confidence IS NULL OR (ai_confidence >= 0 AND ai_confidence <= 1)",
            name="ai_confidence_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    meal_id: Mapped[int] = mapped_column(ForeignKey("meals.id", ondelete="CASCADE"), index=True)
    food_id: Mapped[Optional[int]] = mapped_column(ForeignKey("foods.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(255))
    portion_g: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 1))
    carbs_g: Mapped[Decimal] = mapped_column(Numeric(6, 1))
    ai_confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 3))

    meal: Mapped["Meal"] = relationship(back_populates="items")
    food: Mapped[Optional["Food"]] = relationship()


class BolusCalculation(Base):
    """What the app suggested, with a snapshot of the settings used,
    so history stays accurate even if the user changes their ratios later."""

    __tablename__ = "bolus_calculations"
    __table_args__ = (
        CheckConstraint("carbs_g >= 0", name="carbs_non_negative"),
        CheckConstraint("carb_dose >= 0", name="carb_dose_non_negative"),
        CheckConstraint("suggested_dose >= 0", name="suggested_dose_non_negative"),
        CheckConstraint("dose_taken IS NULL OR dose_taken >= 0", name="dose_taken_non_negative"),
        Index("ix_bolus_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    meal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meals.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())

    carbs_g: Mapped[Decimal] = mapped_column(Numeric(6, 1))
    current_glucose: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 1))

    # Snapshot of the settings in force at calculation time
    carb_ratio_used: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    correction_factor_used: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    target_glucose_used: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 1))

    carb_dose: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # Can be negative when glucose is below target (reduces the total dose)
    correction_dose: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="0")
    suggested_dose: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    dose_taken: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))  # what the user actually injected
