"""Validation for an inventory reservation request."""

from ..contracts import ContractError, Envelope


def validate(envelope: Envelope) -> None:
    if envelope.scenario != "inventory":
        raise ContractError("expected an inventory request")
    quantity = envelope.payload["quantity"]
    if type(quantity) is not int or quantity <= 0:
        raise ContractError("inventory quantity must be a positive integer")
