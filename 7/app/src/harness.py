import csv
import logging
from datetime import datetime
from pathlib import Path
import traceback
from xml.etree import ElementTree

FIELDS = ("run_id timestamp stage test_id metric calculated reference abs_delta rel_delta_pct tolerance unit source "
          "status severity error traceback_path probable_cause corrective_action retest_status").split()


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def junit(path):
    if not path.is_file():
        return dict(passed=0, failed=0, skipped=0, error="JUnit absent")
    tests = list(ElementTree.parse(path).iter("testcase"))
    return dict(passed=sum(not list(t) for t in tests),
                failed=sum(t.find("failure") is not None or t.find("error") is not None for t in tests),
                skipped=sum(t.find("skipped") is not None for t in tests))


class Harness:
    def __init__(self, path, run_id):
        self.path = Path(path)
        self.path.mkdir(exist_ok=True, parents=True)
        self.run_id = run_id
        self.log = logging.getLogger("ea7." + run_id)
        self.log.setLevel(logging.INFO)
        handler = logging.FileHandler(self.path / "execution.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.log.addHandler(handler)

    def event(self, stage, module, message, level="INFO"):
        self.log.log(getattr(logging,level), "%s | %s | %s | %s | %s | %s",
                     stamp(),self.run_id,stage,module,level,message)

    def append(self, stage, test_id, status, **items):
        r = dict(run_id=self.run_id,timestamp=stamp(),stage=stage,test_id=test_id,status=status,**items)
        path = self.path / "HARNESS_LOG.csv"
        header = not path.exists()
        with path.open("a",encoding="utf-8",newline="") as f:
            writer = csv.DictWriter(f,FIELDS)
            if header:
                writer.writeheader()
            writer.writerow(r)
        md = self.path / "HARNESS_LOG.md"
        with md.open("a",encoding="utf-8") as f:
            if header:
                f.write("# История проверок ЭА № 7\n\n| Запуск | Стадия | Проверка | Статус | Подробности |\n|---|---|---|---|---|\n")
            msg = str(items.get("error") or items.get("metric") or "").replace("|","/").replace("\n"," ")
            f.write(f"| {self.run_id} | {stage} | {test_id} | {status} | {msg} |\n")

    def failure(self, stage, module, error):
        filename = f"{self.run_id}_{stage}.traceback.txt"
        (self.path / filename).write_text(traceback.format_exc(),encoding="utf-8")
        self.event(stage,module,str(error),"ERROR")
        self.append(stage,module,"FAIL",error=str(error),traceback_path=filename,severity="critical")

    def tests(self, stage, xml):
        for case in ElementTree.parse(xml).iter("testcase") if xml.is_file() else ():
            problems = list(case)
            status = "PASS" if not problems else "SKIPPED" if problems[0].tag == "skipped" else "FAIL"
            self.append(stage,case.get("name"),status,source=xml.name,
                        error="" if not problems else problems[0].get("message",""),
                        traceback_path=xml.name if status == "FAIL" else "")
