"""Cron run reports: Jobs/YYYY-MM-DD/HH-MM.md with passed vacancies only."""

from .writer import ReportJob, render_report, write_run_report

__all__ = ["ReportJob", "render_report", "write_run_report"]