import argparse
from pathlib import Path
from .controller import Controller

def main(argv=None):
    app=Path(__file__).resolve().parents[1]; root=app.parents[1]
    parser=argparse.ArgumentParser(description='Практическая 5: Digital Twin / PdM / TCO / Recall')
    parser.add_argument('--data',type=Path,default=root/'5/data')
    parser.add_argument('--output',type=Path,default=app/'output')
    parser.add_argument('--template',type=Path,default=root/'end_template/Шаблон_отчета_ЭА_краткий_v2.docx')
    parser.add_argument('--seed',type=int,default=2,help='Recorded for reproducibility; deterministic calculations')
    parser.add_argument('--strict',action='store_true',help='Return nonzero for PARTIAL as well as FAIL')
    parser.add_argument('--no-pdf',action='store_true')
    return Controller().execute(parser.parse_args(argv))
