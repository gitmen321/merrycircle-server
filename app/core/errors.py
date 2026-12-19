class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, details=None):
        self.code, self.message, self.status, self.details = code, message, status, details or {}
        super().__init__(code)


def require(condition, code="RESOURCE_NOT_FOUND", message="This resource is unavailable.", status=None):
    if not condition:
        raise DomainError(code, message, status or (404 if code == "RESOURCE_NOT_FOUND" else 409))
