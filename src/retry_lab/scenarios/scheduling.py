"""Validation for a fixed-slot synthetic booking."""

import re
from datetime import UTC, datetime
from typing import cast

from ..contracts import ContractError, Envelope


# Check the offset and retain the fraction the parser may truncate.
_SLOT_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:[.,](?P<fraction>[0-9]+))?)?"
    r"(?:[Zz]|[+-][0-9]{2}(?::?[0-5][0-9])?)"
)


def validate(envelope: Envelope) -> dict[str, str]:
    """Return the canonical booking payload for persistence and identity checks."""
    if envelope.scenario != "scheduling":
        raise ContractError("expected a scheduling request")

    # The envelope already checks every field in this payload is a string.
    payload = cast(dict[str, str], dict(envelope.payload))
    slot = payload["slot_start_utc"]
    match = _SLOT_TIMESTAMP.fullmatch(slot)
    if match is None:
        raise ContractError("slot_start_utc must be a timestamp with an explicit UTC offset")
    try:
        utc = datetime.fromisoformat(slot.upper()).astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise ContractError("slot_start_utc is not a valid timestamp") from error

    fraction = match["fraction"] or ""
    if utc.minute % 30 or utc.second or fraction.strip("0"):
        raise ContractError("slot_start_utc must align with the 30-minute UTC grid")
    payload["slot_start_utc"] = utc.isoformat(timespec="seconds").replace("+00:00", "Z")
    return payload

