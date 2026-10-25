class ExtractionError(Exception):
    """A student-facing extraction failure. `message` is shown as-is; never put
    internal detail (library exception text, file paths, stack traces) in it."""

    def __init__(self, code: str, message: str, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}
