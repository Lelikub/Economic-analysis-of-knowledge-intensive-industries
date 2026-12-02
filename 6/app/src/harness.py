import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIELDS = (
    "run_id", "timestamp", "stage", "test_id", "metric", "calculated", "reference",
    "abs_delta", "rel_delta_pct", "tolerance", "unit", "source", "status", "severity",
    "error", "traceback_path", "probable_cause", "corrective_action", "retest_status",
)
MOSCOW = timezone(timedelta(hours=3))


def timestamp():
    return datetime.now(MOSCOW).isoformat(timespec="milliseconds")


class Harness:
    def __init__(self, directory: Path, run_id: str):
        self.directory = directory
        self.run_id = run_id
        self.rows = []
        directory.mkdir(parents=True, exist_ok=True)

    def record(self, stage, test_id, metric="", calculated=None, reference=None, **metadata):
        row = dict.fromkeys(FIELDS, "")
        row.update(run_id=self.run_id, timestamp=timestamp(), stage=stage, test_id=test_id,
                   metric=metric, calculated=calculated, reference=reference, status="PASS", severity="INFO")
        row.update(metadata)
        if isinstance(calculated, (float, int)) and isinstance(reference, (float, int)):
            delta = abs(calculated - reference)
            row["abs_delta"] = delta
            row["rel_delta_pct"] = 100 * delta / abs(reference) if reference else "N/A"
        csv_path = self.directory / "HARNESS_LOG.csv"
        header = not csv_path.exists()
        with csv_path.open("a", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, FIELDS)
            if header:
                writer.writeheader()
            writer.writerow(row)
        with (self.directory / "HARNESS_LOG.md").open("a", encoding="utf-8") as file:
            if header:
                file.write("# Harness Log\n\nИстория запусков и разработки.\n")
            details = " · ".join(str(row[key]).replace("\n", " ") for key in (
                "metric", "source", "error", "traceback_path", "corrective_action", "retest_status"
            ) if row[key])
            values = f" | {calculated} / {reference} {row['unit']}" if calculated is not None else ""
            file.write(f"\n- {row['timestamp']} · {self.run_id} · {stage}/{test_id} · **{row['status']}**{values} {details}")
        self.rows.append(row)
