# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""SQLAlchemy models owned by the heatmap extension."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column, DateTime, Float, ForeignKey, Index, Integer, String

from system.db.models.base_model import Base


class HeatmapSnapshot(Base):
    """Saved heatmap snapshot stored in the main CVCounter database."""

    __tablename__ = "ext_heatmap_snapshots"
    __table_args__ = (
        Index("ix_ext_heatmap_snapshots_cam_counter", "camera_id", "counter_id"),
        Index("ix_ext_heatmap_snapshots_cam_created", "camera_id", "created_at"),
        {"extend_existing": True},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_id = Column(String(255), nullable=False, index=True)
    counter_id = Column(
        Integer,
        ForeignKey("cvcounter.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    trigger = Column(String(32), nullable=False, default="manual")
    colormap = Column(String(32), nullable=False, default="inferno")
    image_filename = Column(String(255), nullable=False)
    bg_filename = Column(String(255), nullable=True)
    grid_width = Column(Integer, nullable=False, default=160)
    grid_height = Column(Integer, nullable=False, default=90)
    frames_processed = Column(Integer, nullable=False, default=0)
    active_frames = Column(Integer, nullable=False, default=0)
    motion_ratio = Column(Float, nullable=False, default=0.0)
    peak_value = Column(Float, nullable=False, default=0.0)
    period_start = Column(DateTime, nullable=True)
    period_end = Column(DateTime, nullable=False, default=datetime.now)
    created_at = Column(DateTime, nullable=False, default=datetime.now, index=True)


def register_models(base: Any = None) -> list[Any]:
    """
    Return extension-owned SQLAlchemy models for table creation.

    Args:
        base: Base model.

    Returns:
        List of extension-owned SQLAlchemy models for table creation.
    """
    return [HeatmapSnapshot]
