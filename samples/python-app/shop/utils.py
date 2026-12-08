import json
import os.path

from shop.config import settings


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def currency():
    return settings["currency"]


def data_file(name):
    return os.path.join(os.path.dirname(__file__), name)
