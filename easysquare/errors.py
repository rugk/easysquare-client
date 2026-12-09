"""Exceptions raised by the Easysquare client."""


class EasysquareError(Exception):
    """Base error for Easysquare client failures."""


class AuthenticationError(EasysquareError):
    """Raised when the portal rejects or fails to establish a login."""


class ResponseParseError(EasysquareError):
    """Raised when the portal response cannot be parsed."""
