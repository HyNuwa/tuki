"""Portable mirror of the existing literal classes; builder checks schema equality.

Definitions are copied verbatim from qwen-text/run.py and literal.py, not a new
monetary normalization contract. No inference, repair or semantic enrichment.
"""
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LiteralItem(StrictModel):
    descripcion: str = Field(description="Product description copied from OCR, excluding quantity/prices.")
    cantidad_raw: str | None = Field(description="Printed purchased quantity, copied exactly, or null.")
    precio_unitario_raw: str | None = Field(description="Printed unit price, copied exactly, or null.")
    importe_raw: str | None = Field(description="Printed line amount, copied exactly, or null.")
    line_ids: list[str]


class LiteralReceipt(StrictModel):
    items: list[LiteralItem] = Field(min_length=1)
    descuentos_raw: str | None = Field(description="Explicit general discount amount, or null.")
    total_raw: str | None = Field(description="Explicit receipt total, or null if unreadable/absent.")
