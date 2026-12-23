class BusinessError(Exception):
    def __init__(self, status: int, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.status, self.code, self.message, self.retryable = status, code, message, retryable

    def body(self):
        return {"code": self.code, "message": self.message, "retryable": self.retryable}


def not_found():
    return BusinessError(404, "NOT_FOUND", "Resource not found.")


def conflict(code, message):
    return BusinessError(409, code, message)


def forbidden():
    return BusinessError(403, "FORBIDDEN", "This operation requires a different role.")
