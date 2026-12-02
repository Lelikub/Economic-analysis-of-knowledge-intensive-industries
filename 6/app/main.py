import sys

sys.dont_write_bytecode = True

from src.interface import PipelineCLI

if __name__ == "__main__":
    raise SystemExit(PipelineCLI().run())
