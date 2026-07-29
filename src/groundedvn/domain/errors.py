"""Stable domain error taxonomy."""

from __future__ import annotations


class GroundedVNError(Exception):
    """Base error with a stable machine-readable code."""

    code: str = "groundedvn_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.message = message


class ValidationError(GroundedVNError):
    code = "validation_error"


class NotFoundError(GroundedVNError):
    code = "not_found"


class ConflictError(GroundedVNError):
    code = "conflict"


class TombstoneError(GroundedVNError):
    code = "tombstoned"


class ConfigurationError(GroundedVNError):
    code = "configuration_error"


class DatasetError(GroundedVNError):
    code = "dataset_error"


class SplitDeniedError(GroundedVNError):
    code = "split_denied"


class DiagnosticUnavailableError(GroundedVNError):
    code = "diagnostic_unavailable"
