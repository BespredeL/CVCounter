# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""SQLAlchemy models owned by the barcode_qr extension."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text

from system.db.models.base_model import Base


class BarcodeScan(Base):
    """Single barcode/QR scan stored in the main CVCounter database."""

    __tablename__ = "ext_barcode_qr_scans"
    __table_args__ = (
        Index("ix_ext_barcode_qr_scans_cam_counter", "camera_id", "counter_id"),
        Index("ix_ext_barcode_qr_scans_cam_scanned", "camera_id", "scanned_at"),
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
    code = Column(String(512), nullable=False, index=True)
    symbology = Column(String(64), nullable=False, default="UNKNOWN")
    source_camera_id = Column(String(255), nullable=True)
    bbox = Column(Text, nullable=True)
    scanned_at = Column(DateTime, nullable=False, default=datetime.now, index=True)


def register_models(base: Any = None) -> list[Any]:
    """
    Return extension-owned SQLAlchemy models for table creation.

    Args:
        base: Base model.

    Returns:
        List of extension-owned SQLAlchemy models for table creation.
    """
    return [BarcodeScan]
