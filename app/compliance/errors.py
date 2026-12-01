"""Provider errors. Timeout is transient — never treat as IRN success."""


class ProviderError(Exception):
    def __init__(self, code: str, message: str, transient: bool = False):
        super().__init__(message)
        self.code = code
        self.transient = transient
