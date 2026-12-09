import csv
import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import date
from pathlib import Path

import numpy as np


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def plain(value):
    if is_dataclass(value):
        return {f.name: plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {k: plain(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [plain(x) for x in value]
    if isinstance(value, np.generic):
        return plain(value.item())
    if isinstance(value, (Path,date)):
        return str(value)
    if isinstance(value,float) and math.isinf(value):
        return {"value": None, "status": "INFINITE"}
    return value


def write_json(path, value):
    path.write_text(json.dumps(plain(value), ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows, header=None):
    rows = iter(rows)
    first = next(rows, None)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, header or tuple(first or ()))
        writer.writeheader()
        if first is not None:
            writer.writerow(first)
        writer.writerows(rows)
