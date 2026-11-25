"""Единственная точка запуска полного последовательного расчёта."""
import sys
sys.dont_write_bytecode=True
from src.interface import main

if __name__=='__main__': raise SystemExit(main())
