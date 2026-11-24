from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.records import Base


class IgnoreRuleRow(Base):
    __tablename__ = "ignore_rules"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    template_prefix: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    field_key: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    page: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    x1: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    y1: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    x2: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    y2: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    tolerance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(200), nullable=False, default="质检复核员")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
