import argparse
from pathlib import Path

from .controller import Controller

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]


class PipelineCLI:
    def run(self):
        parser = argparse.ArgumentParser(description="ЭА №7. Стресс-тест сети фоторезистов")
        parser.add_argument("--data",type=Path,help="Каталог с шестью входными файлами")
        parser.add_argument("--template",type=Path,default=next((ROOT/"end_template").glob("*.docx"),None))
        parser.add_argument("--output",type=Path,default=APP/"output")
        parser.add_argument("--strict",action="store_true",help="Возвращать ненулевой код при PARTIAL")
        return Controller().run(parser.parse_args())
