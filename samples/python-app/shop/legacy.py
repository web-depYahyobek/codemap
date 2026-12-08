"""Old helpers nobody imports any more (intentionally unused)."""


def old_discount(price):
    return price * 0.9


class LegacyExporter:
    def export(self, rows):
        return [str(r) for r in rows]
