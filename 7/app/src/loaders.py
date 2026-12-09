import json
from dataclasses import fields
from datetime import date
from pathlib import Path
from types import UnionType
from typing import get_args, get_origin

import pandas as pd

from .models import (DemandMarket, GPRObservation, Jurisdiction, LogisticsRoute, ProjectInputData,
                     RulesOfOrigin, Scenario, SupplyRecord)
from .serialization import sha256

FILES = ("jurisdictions.json", "demand_markets.csv", "inbound_supply.csv", "logistics_matrix.csv",
         "geopolitics_scenarios.json", "gpr_timeseries.csv")


def distinct_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON schema: duplicate key")
    return result


def scalar(value, spec, csv):
    if get_origin(spec) is UnionType:
        if value is None or (csv and value == ""):
            return None
        return scalar(value, get_args(spec)[0], csv)
    if get_origin(spec) is tuple:
        subtype = get_args(spec)[0]
        if get_origin(subtype) is tuple and isinstance(value, dict):
            key, number = get_args(subtype)
            return tuple(sorted((scalar(k, key, csv), scalar(v, number, csv)) for k, v in value.items()))
        if isinstance(value, list):
            return tuple(scalar(v, subtype, csv) for v in value)
        raise ValueError(f"expected array or mapping, got {value!r}")
    if value is None or value == "":
        raise ValueError("empty required value")
    if spec is str and isinstance(value, str) and value.strip():
        return value
    if spec is date and csv:
        return date.fromisoformat(value)
    if spec is bool:
        if type(value) is bool:
            return value
        if csv and value in ("True", "False"):
            return value == "True"
    if spec in (int, float) and (csv or type(value) in (int, float)):
        if spec is int and not csv and int(value) != value:
            raise ValueError("integer required")
        return spec(value)
    raise ValueError(f"expected {spec}, got {value!r}")


def record(cls, values, csv=False):
    if not isinstance(values, dict) or set(values) != {f.name for f in fields(cls)}:
        raise ValueError(f"{cls.__name__} schema: columns/keys differ from expected")
    try:
        return cls(**{f.name: scalar(values[f.name], f.type, csv) for f in fields(cls)})
    except (ValueError, TypeError, OverflowError) as error:
        raise ValueError(f"{cls.__name__} schema: {error}") from error


class InputLoader:
    def paths(self, folder=None):
        root = Path(__file__).resolve().parents[2]
        dirs = (Path(folder),) if folder is not None else (root / "data", root / "sprint_data", root / "data/sprint_data")
        complete = [d for d in dirs if all((d / f).is_file() for f in FILES)]
        if not complete:
            raise FileNotFoundError("; ".join(f"{d}: {', '.join(f for f in FILES if not (d/f).is_file())}" for d in dirs))
        chosen = complete[0].resolve()
        hashes = {f: sha256(chosen / f) for f in FILES}
        for other in complete[1:]:
            if hashes != {f: sha256(other / f) for f in FILES}:
                raise ValueError(f"Conflicting input versions {chosen} and {other}; use --data")
        return chosen, hashes

    def read(self, folder):
        folder = Path(folder)
        def js(name):
            return json.loads((folder / name).read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_pairs)

        def tab(name, cls):
            df = pd.read_csv(folder / name, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            if set(df.columns) != {f.name for f in fields(cls)}:
                raise ValueError(f"{name} schema: {list(df.columns)}")
            return tuple(record(cls, row, True) for row in df.to_dict("records"))

        scenario_file = js(FILES[4])
        if set(scenario_file) != {"scenarios", "rules_of_origin_config"}:
            raise ValueError(f"{FILES[4]} schema: keys differ from expected")
        return ProjectInputData(
            tuple(record(Jurisdiction, {**v, "code": k}) for k, v in sorted(js(FILES[0]).items())),
            tab(FILES[1], DemandMarket), tab(FILES[2], SupplyRecord), tab(FILES[3], LogisticsRoute),
            tuple(record(Scenario, {**v, "code": k}) for k, v in sorted(scenario_file["scenarios"].items())),
            record(RulesOfOrigin, scenario_file["rules_of_origin_config"]), tab(FILES[5], GPRObservation),
        )
