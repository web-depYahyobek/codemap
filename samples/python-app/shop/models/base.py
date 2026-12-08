class Model:
    """Base class for all models."""

    def __init__(self, ident):
        self.ident = ident

    def to_dict(self):
        return {"id": self.ident}

    def _private_hook(self):
        return None
