from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.records import Base


class RoadmapEntryRow(Base):
    __tablename__ = "roadmap_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    entry_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="feature", index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="done", index=True)
    module: Mapped[str] = mapped_column(String(120), nullable=False, default="比对工作台")
    highlights_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    affected_paths_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    author: Mapped[str] = mapped_column(String(200), nullable=False, default="研发团队")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
