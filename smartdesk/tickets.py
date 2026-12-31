"""Ticket workflow types. External writes belong to the approval workflow."""

from enum import StrEnum

from smartdesk.state import TicketDraft

__all__ = ["TicketDecision", "TicketDraft"]


class TicketDecision(StrEnum):
    APPROVE = "approve"
    EDIT = "edit"
    CANCEL = "cancel"
