"""Ask Claude for a register map from datasheet pages (PDR subsystem 2).

One streamed request: the candidate pages as a PDF document plus instructions,
with the response constrained to the RegisterMap schema. Every value must come
with a verbatim quote; provenance.py checks those quotes against the PDF text,
so a value is never trusted just because the model returned it.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

import anthropic

from .ir import RegisterMap

MODEL = "claude-opus-5-5"

SYSTEM = """You extract register maps from electronic component datasheets for code generation.
The output drives hardware and firmware generators, so a wrong bit range or reset value
becomes a hardware bug. Prefer leaving a value null and explaining why in notes over guessing."""

INSTRUCTIONS = """Extract the complete register map and bus interface of the {chip} from the attached datasheet pages.

The attached PDF holds these pages of the original datasheet, in order: {pages}.
Report page numbers as original datasheet page numbers from that list.

- Include every register in the register or memory map, with its bit fields. Copy register and field names exactly as written.
- Where the datasheet describes a block of registers as one range (for example calibration or trimming data), add one entry for the first address, named as the datasheet names the range, and say so in notes.
- Reset values and addresses are hex strings like "0x0A". Bit ranges use msb/lsb indices.
- For every register, field and the bus, source.quote must be a short snippet (about 5-20 words) copied character for character from the page that states the value, such as the table row. It will be searched for in the PDF text.
- For the bus: I2C addresses (7-bit), SPI modes, maximum clocks, and the SPI command byte layout (read/write bit and its polarity, multi-byte bit, number of address bits) if the chip has SPI.
- If the datasheet is ambiguous or contradicts itself, pick the value from the register table and record the conflict in notes."""


@dataclass
class ExtractionResult:
    ir: RegisterMap
    model: str
    input_tokens: int
    output_tokens: int
    request_id: str | None


class ExtractionError(RuntimeError):
    pass


def extract_register_map(
    pdf_bytes: bytes,
    chip: str,
    page_numbers: list[int],
    client: anthropic.Anthropic | None = None,
    effort: str = "high",
) -> ExtractionResult:
    client = client or anthropic.Anthropic()
    content = [
        {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.standard_b64encode(pdf_bytes).decode("ascii"),
            },
        },
        {"type": "text", "text": INSTRUCTIONS.format(chip=chip, pages=", ".join(map(str, page_numbers)))},
    ]

    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        system=SYSTEM,
        messages=[{"role": "user", "content": content}],
        output_format=RegisterMap,
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        category = message.stop_details.category if message.stop_details else None
        raise ExtractionError(f"model declined the request (category: {category})")
    if message.stop_reason == "max_tokens":
        raise ExtractionError("output hit max_tokens before the register map was complete")
    ir = message.parsed_output
    if ir is None:
        raise ExtractionError(f"no parsable register map in the response (stop_reason={message.stop_reason})")

    return ExtractionResult(
        ir=ir,
        model=message.model,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        request_id=getattr(message, "_request_id", None),
    )
