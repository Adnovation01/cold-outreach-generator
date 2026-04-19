from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from .errors import PipelineError


@dataclass
class Prospect:
    first_name: str
    job_title: str
    company_name: str
    industry: str
    company_size: str
    location: str
    trigger: Optional[str] = None
    tools_stack: Optional[str] = None
    row_num: int = 0


@dataclass
class Offer:
    primary_problem: str
    solution: str
    outcome: str
    differentiator: str
    website_url: str
    social_proof: str
    insight_links: Optional[str] = None


@dataclass
class Email:
    email_num: int
    send_day: int
    send_window: str
    framework: str
    subject_line: str
    body: str
    cta: str
    asset_included: bool
    asset_type: Optional[str]
    opt_out_included: bool
    validation_notes: str = "PASS"


@dataclass
class Sequence:
    prospect: Prospect
    emails: list[Email] = field(default_factory=list)


@dataclass
class ProspectError:
    prospect: Prospect
    error: PipelineError
