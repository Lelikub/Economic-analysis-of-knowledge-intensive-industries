from datetime import date

import numpy as np

from ..models import GPR_WINDOW


def month_key(d):
    return d.year * 12 + d.month - 1


def calibrate(observations, thresholds):
    values = {month_key(o.date): o.GPR_global for o in observations}
    if not values:
        return [], []
    rows = []
    for k in range(min(values), max(values) + 1):
        year, month = divmod(k, 12)
        value = values.get(k)
        history = [values.get(j) for j in range(k - GPR_WINDOW, k)]
        row = dict(date=date(year, month+1, 1).isoformat(), gpr=value, mean=None, sigma=None,
                   z_raw=None, z=None, z_ddof1=None, z_inclusive=None, status="INCOMPLETE", outlier=False)
        if value is None:
            row["status"] = "MISSING_MONTH"
        elif None not in history:
            mean = float(np.mean(history))
            sigma = float(np.std(history))
            row.update(mean=mean, sigma=sigma, status="ZERO_VARIANCE")
            if max(history) != min(history):
                raw = (value - mean) / sigma
                row.update(z_raw=raw, z=max(0.0,raw), z_ddof1=max(0.0,(value-mean)/float(np.std(history,ddof=1))),
                           status="OK", outlier=abs(raw) > 3)
        inclusive = history[1:] + [value]
        if None not in inclusive and max(inclusive) != min(inclusive):
            row["z_inclusive"] = max(0.0, (value-float(np.mean(inclusive)))/float(np.std(inclusive)))
        rows.append(row)
    episodes = []
    for site, threshold in thresholds.items():
        active = []
        for row in [*rows, {"z": None}]:
            if row["z"] is not None and row["z"] > threshold:
                active.append(row)
            elif active:
                peak = max(active, key=lambda x:x["z"])
                episodes.append(dict(site=site, threshold=threshold, start=active[0]["date"], end=active[-1]["date"],
                                     months=len(active), max_z=peak["z"], peak_date=peak["date"]))
                active = []
    return rows, episodes
