class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code = code
        self.status = status
        super().__init__(message)


class Duplicate(DomainError):
    def __init__(self):
        super().__init__("duplicate", "A record with this ID already exists.")


class Conflict(DomainError):
    def __init__(self):
        super().__init__("conflict", "Record changed. Refresh and retry.")
