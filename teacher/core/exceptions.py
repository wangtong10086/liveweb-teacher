"""Project-local exceptions."""


class TeacherError(Exception):
    """Base error for liveweb-teacher."""


class BridgeError(TeacherError):
    """Raised when the read-only arena bridge fails."""


class PlannerError(TeacherError):
    """Raised when a composite plan cannot be built."""


class RuntimeAdapterError(TeacherError):
    """Raised when environment execution fails."""


class ValidationBridgeError(TeacherError):
    """Raised when validation bridge logic fails."""
