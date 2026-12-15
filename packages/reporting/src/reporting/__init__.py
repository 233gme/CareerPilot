"""Daily jobs reports: Jobs/YYYY-MM-DD.md (append across runs), Pass only."""

from .summary import build_run_summary
from .writer import ReportJob, write_run_report

__all__ = ["ReportJob", "write_run_report", "build_run_summary"]