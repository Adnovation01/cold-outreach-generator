from __future__ import annotations
import pandas as pd
from .models import Prospect, Offer
from .errors import InputValidationError

PROSPECT_REQUIRED = ["first_name", "job_title", "company_name", "industry", "company_size", "location"]
PROSPECT_OPTIONAL = ["trigger", "tools_stack", "skip"]

OFFER_REQUIRED = ["primary_problem", "solution", "outcome", "differentiator", "website_url", "social_proof"]
OFFER_OPTIONAL = ["insight_links"]


def load_excel(path: str) -> tuple[list[Prospect], Offer]:
    try:
        xl = pd.ExcelFile(path, engine="openpyxl")
    except FileNotFoundError:
        raise InputValidationError([f"File not found: {path}"])
    except Exception as e:
        raise InputValidationError([f"Cannot open Excel file: {e}"])

    issues: list[str] = []

    if "Prospects" not in xl.sheet_names:
        issues.append("Sheet 'Prospects' is missing from the workbook.")
    if "Offer" not in xl.sheet_names:
        issues.append("Sheet 'Offer' is missing from the workbook.")
    if issues:
        raise InputValidationError(issues)

    offer = _load_offer(xl, issues)
    prospects = _load_prospects(xl, issues)

    if issues:
        raise InputValidationError(issues)

    return prospects, offer


def _load_offer(xl: pd.ExcelFile, issues: list[str]) -> Offer | None:
    df = xl.parse("Offer", header=None, engine="openpyxl")
    df.columns = ["field", "value"]
    df = df.dropna(subset=["field"])
    df["field"] = df["field"].astype(str).str.strip().str.lower()
    data = dict(zip(df["field"], df["value"].astype(str).str.strip()))

    for col in OFFER_REQUIRED:
        if col not in data or not data[col] or data[col] == "nan":
            issues.append(f"Offer sheet: missing required field '{col}'")

    if any(col not in data or not data[col] or data[col] == "nan" for col in OFFER_REQUIRED):
        return None

    return Offer(
        primary_problem=data["primary_problem"],
        solution=data["solution"],
        outcome=data["outcome"],
        differentiator=data["differentiator"],
        website_url=data["website_url"],
        social_proof=data["social_proof"],
        insight_links=data.get("insight_links") if data.get("insight_links") not in (None, "nan", "") else None,
    )


def _load_prospects(xl: pd.ExcelFile, issues: list[str]) -> list[Prospect]:
    df = xl.parse("Prospects", engine="openpyxl")
    df.columns = [str(c).strip().lower() for c in df.columns]

    missing_cols = [c for c in PROSPECT_REQUIRED if c not in df.columns]
    if missing_cols:
        issues.append(f"Prospects sheet: missing columns: {', '.join(missing_cols)}")
        return []

    prospects: list[Prospect] = []
    for i, row in df.iterrows():
        row_num = i + 2  # Excel row number (1-indexed header + 1)

        # Skip rows marked as skip
        skip_val = str(row.get("skip", "")).strip().upper()
        if skip_val in ("TRUE", "YES", "1"):
            continue

        row_issues = []
        for col in PROSPECT_REQUIRED:
            val = str(row.get(col, "")).strip()
            if not val or val == "nan":
                row_issues.append(f"Row {row_num} ({row.get('first_name', '?')}): '{col}' is empty (required)")

        if row_issues:
            issues.extend(row_issues)
            continue

        def clean(col: str) -> str | None:
            v = str(row.get(col, "")).strip()
            return v if v and v != "nan" else None

        prospects.append(Prospect(
            first_name=str(row["first_name"]).strip(),
            job_title=str(row["job_title"]).strip(),
            company_name=str(row["company_name"]).strip(),
            industry=str(row["industry"]).strip(),
            company_size=str(row["company_size"]).strip(),
            location=str(row["location"]).strip(),
            trigger=clean("trigger"),
            tools_stack=clean("tools_stack"),
            row_num=row_num,
        ))

    return prospects
