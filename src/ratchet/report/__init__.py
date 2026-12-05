"""Reports: self-contained HTML, Markdown and JSON for evals, chaos runs and proposals."""

from ratchet.report.builders import SCRIPTED_NOTE, ReportFormat, chaos_document, eval_document, proposal_document, write_report
from ratchet.report.document import Bullets, Code, Document, Heading, Para, Table

__all__ = [
    "SCRIPTED_NOTE",
    "Bullets",
    "Code",
    "Document",
    "Heading",
    "Para",
    "ReportFormat",
    "Table",
    "chaos_document",
    "eval_document",
    "proposal_document",
    "write_report",
]
