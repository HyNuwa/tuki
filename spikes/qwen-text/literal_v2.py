"""Additive simplified receipt schema (v2) for zero-shot Qwen 0.8B diagnostics.

Removes line_ids, descuentos_raw and total_raw from the LLM generation contract
so those fields can be handled deterministically outside the model. Does not
modify or replace the frozen v1 LiteralReceipt contract in literal.py.
"""
import hashlib
import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field


HERE = Path(__file__).resolve().parent
PROMPT_V2_PATH = HERE / "literal-v2-prompt.txt"


class StrictModelV2(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SimplifiedLiteralItem(StrictModelV2):
    descripcion: str = Field(
        description="Product description copied verbatim from OCR, excluding quantity and prices."
    )
    cantidad_raw: str | None = Field(
        description="Printed purchased quantity copied verbatim, or null."
    )
    precio_unitario_raw: str | None = Field(
        description="Printed unit price copied verbatim, or null."
    )
    importe_raw: str | None = Field(
        description="Printed line amount copied verbatim, or null."
    )


class SimplifiedLiteralReceipt(StrictModelV2):
    items: list[SimplifiedLiteralItem] = Field(min_length=1)


def load_v2_prompt() -> str:
    return PROMPT_V2_PATH.read_text(encoding="utf-8").strip()


def schema_v2_sha256() -> str:
    payload = json.dumps(SimplifiedLiteralReceipt.model_json_schema(), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
