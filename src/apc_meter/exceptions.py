class UpsError(Exception):
    """Base error for UPS monitor failures."""


class UpsNotFound(UpsError):
    """No UPS is visible to the reader."""


class UpsReadError(UpsError):
    """The UPS exists but a read failed."""


class UpsProtocolError(UpsError):
    """The upstream protocol sent an invalid or unexpected payload."""


class UpsCommandNotAllowed(UpsError):
    """The requested instant command is forbidden or unavailable."""
