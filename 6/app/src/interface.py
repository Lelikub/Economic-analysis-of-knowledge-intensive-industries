import argparse
from dataclasses import dataclass
from pathlib import Path

from .controller import Controller


@dataclass(frozen=True, slots=True)
class PipelineOptions:
    data: Path
    output: Path
    template: Path
    seed: int | None
    strict: bool


class PipelineCLI:
    def run(self, argv=None):
        app = Path(__file__).resolve().parents[1]
        parser = argparse.ArgumentParser(description="ЭА №6 · Экономика рециклинга и Monte-Carlo")
        parser.add_argument("--data", type=Path, default=app.parent / "data")
        parser.add_argument("--output", type=Path, default=app / "output")
        parser.add_argument("--template", type=Path,
                            default=app.parents[1] / "end_template/Шаблон_отчета_ЭА_краткий_v2.docx")
        parser.add_argument("--seed", type=int, help="Seed OU, по умолчанию из market_parameters.json (42)")
        parser.add_argument("--strict", action="store_true", help="Ненулевой код при PARTIAL")
        args = parser.parse_args(argv)
        target = args.output.resolve()
        protected = tuple(app / name for name in ("src", "tests", "docs", "logs", "tools"))
        if target == app or not target.is_relative_to(app) or any(target.is_relative_to(p) for p in protected):
            parser.error("--output должен находиться в отдельной папке внутри 6/app")
        if args.seed is not None and args.seed < 0:
            parser.error("--seed должен быть неотрицательным")
        for path in (args.data.resolve(), args.template.resolve()):
            if path.is_relative_to(target) or target.is_relative_to(path):
                parser.error("Входные и выходные пути должны находиться в разных папках")
        return Controller().run(PipelineOptions(args.data.resolve(), target, args.template.resolve(),
                                                args.seed, args.strict))
