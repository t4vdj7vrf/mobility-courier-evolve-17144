"""Typed domain errors and their wire representation.

The facade never raises for a domain outcome. Unknown vans, capacity
conflicts, and unreachable destinations are values with a stable error
code, an HTTP status, and the identifiers a caller needs to reconcile
a retry. Keeping the mapping in one module means the HTTP layer, the
in-process facade, and the audit tooling all describe the same failure
in the same words.
"""


class DomainError(Exception):
    """Base class carrying a stable code and an HTTP status."""

    code = "domain_error"
    status = 400

    def __init__(self, message=None, **context):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.context = dict(context)

    def to_body(self):
        body = {"error": self.code}
        body.update(self.context)
        return body

    def to_pair(self):
        return self.status, self.to_body()


class UnknownVan(DomainError):
    code = "unknown_van"
    status = 404


class ThermalCapExceeded(DomainError):
    code = "thermal_cap_exceeded"
    status = 409


class ParcelConflict(DomainError):
    code = "parcel_conflict"
    status = 409


class NoRoute(DomainError):
    code = "no_route"
    status = 422


class InvalidParcel(DomainError):
    code = "invalid_parcel"
    status = 400


class InvalidRequest(DomainError):
    code = "invalid_request"
    status = 400


def error_pair(error):
    """Convert any DomainError into the facade (status, body) pair."""
    if isinstance(error, DomainError):
        return error.to_pair()
    return 500, {"error": "internal_error", "detail": str(error)}


def unknown_van_pair(van_id):
    return UnknownVan(van_id=van_id).to_pair()


def known_codes():
    """List every stable error code, for documentation and audits."""
    classes = [
        DomainError,
        UnknownVan,
        ThermalCapExceeded,
        ParcelConflict,
        NoRoute,
        InvalidParcel,
        InvalidRequest,
    ]
    return sorted({cls.code for cls in classes})
