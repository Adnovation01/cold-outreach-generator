from __future__ import annotations
import csv
import re
from pathlib import Path
from .models import Sequence, ProspectError

EMAIL_COLUMNS = [
    "Email #", "Send Day", "Send Window", "Framework",
    "Subject Line", "Body", "CTA",
    "Asset Included", "Asset Type", "Opt-Out Included", "Validation Notes",
]

SUMMARY_COLUMNS = [
    "First Name", "Job Title", "Company", "Industry",
    "Company Size", "Location", "Status", "Error",
]

CSV_COLUMNS = [
    "prospect_first_name", "prospect_company", "prospect_title",
    "email_num", "send_day", "send_window", "framework",
    "subject_line", "body", "cta", "asset_included", "asset_type",
]


def _sheet_name(prospect_first: str, prospect_company: str) -> str:
    raw = f"{prospect_first}_{prospect_company}"
    safe = re.sub(r"[\\/*?:\[\]]", "", raw)
    return safe[:31]


def write_excel(
    sequences: list[Sequence],
    errors: list[ProspectError],
    output_dir: Path,
) -> Path:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "sequences_all.xlsx"
    wb = openpyxl.Workbook()
    wb.remove(wb.active)  # remove default sheet

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="2F5496")
    wrap = Alignment(wrap_text=True, vertical="top")

    for seq in sequences:
        p = seq.prospect
        ws = wb.create_sheet(title=_sheet_name(p.first_name, p.company_name))

        # Prospect info header block
        ws.append([f"Prospect: {p.first_name} {p.job_title} @ {p.company_name}"])
        ws.append([f"Industry: {p.industry} | Size: {p.company_size} | Location: {p.location}"])
        trigger_line = p.trigger or "None"
        ws.append([f"Trigger: {trigger_line}"])
        ws.append([])  # blank row

        # Column headers
        ws.append(EMAIL_COLUMNS)
        header_row = ws.max_row
        for cell in ws[header_row]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = wrap

        for email in seq.emails:
            ws.append([
                email.email_num,
                email.send_day,
                email.send_window,
                email.framework,
                email.subject_line,
                email.body,
                email.cta,
                "Yes" if email.asset_included else "No",
                email.asset_type or "None",
                "Yes" if email.opt_out_included else "No",
                email.validation_notes,
            ])
            row = ws.max_row
            for col_idx in [6, 7]:  # body and cta columns
                ws.cell(row=row, column=col_idx).alignment = wrap

        # Column widths
        col_widths = [8, 10, 16, 18, 30, 70, 35, 14, 16, 15, 30]
        for i, width in enumerate(col_widths, 1):
            ws.column_dimensions[ws.cell(row=header_row, column=i).column_letter].width = width

    # Summary sheet
    ws_sum = wb.create_sheet(title="_Summary", index=0)
    ws_sum.append(SUMMARY_COLUMNS)
    for cell in ws_sum[1]:
        cell.font = header_font
        cell.fill = header_fill

    for seq in sequences:
        p = seq.prospect
        ws_sum.append([p.first_name, p.job_title, p.company_name, p.industry,
                       p.company_size, p.location, "Success", ""])

    for pe in errors:
        p = pe.prospect
        ws_sum.append([p.first_name, p.job_title, p.company_name, p.industry,
                       p.company_size, p.location, "Error", str(pe.error)])

    wb.save(out_path)
    return out_path


def write_csv(sequences: list[Sequence], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "sequences_summary.csv"
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS)
        for seq in sequences:
            p = seq.prospect
            for email in seq.emails:
                writer.writerow([
                    p.first_name, p.company_name, p.job_title,
                    email.email_num, email.send_day, email.send_window, email.framework,
                    email.subject_line, email.body, email.cta,
                    email.asset_included, email.asset_type or "",
                ])
    return out_path


def write_markdown(sequences: list[Sequence], output_dir: Path) -> list[Path]:
    md_dir = output_dir / "markdown"
    md_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for seq in sequences:
        p = seq.prospect
        fname = re.sub(r"[^a-zA-Z0-9_-]", "_", f"{p.first_name}_{p.company_name}") + ".md"
        path = md_dir / fname
        lines = [
            f"# Cold Outreach Sequence: {p.first_name} @ {p.company_name}",
            "",
            "## Prospect",
            f"- **Title:** {p.job_title}",
            f"- **Industry:** {p.industry}",
            f"- **Size:** {p.company_size}",
            f"- **Location:** {p.location}",
            f"- **Trigger:** {p.trigger or 'None — fallback used'}",
            "",
        ]
        for email in seq.emails:
            asset_str = f"{email.asset_type}" if email.asset_included else "None"
            lines += [
                f"---",
                f"## Email {email.email_num} — Day {email.send_day} | {email.send_window} | {email.framework}",
                f"**Subject:** {email.subject_line}",
                "",
                email.body,
                "",
                f"**CTA:** {email.cta}",
                f"**Asset:** {asset_str}",
                f"**QC:** {email.validation_notes}",
                "",
            ]
        path.write_text("\n".join(lines), encoding="utf-8")
        paths.append(path)
    return paths
