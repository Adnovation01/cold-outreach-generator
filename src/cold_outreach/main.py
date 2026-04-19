from __future__ import annotations
import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from rich.table import Table

console = Console(highlight=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate 7-email cold outreach sequences from an Excel prospect list.",
    )
    parser.add_argument("--input", required=True, help="Path to the prospects Excel file")
    parser.add_argument("--output-dir", default="output", help="Output directory (default: output/)")
    parser.add_argument("--dry-run", action="store_true", help="Validate Excel only, no API calls")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output_dir)

    # ── 1. Load & validate Excel ──────────────────────────────────────────
    console.print("\n[bold]Cold Outreach Generator[/bold]")
    console.print(f"Input: [cyan]{input_path}[/cyan]")

    from .errors import InputValidationError
    from .excel_reader import load_excel

    try:
        prospects, offer = load_excel(str(input_path))
    except InputValidationError as e:
        console.print("\n[bold red]Excel validation failed:[/bold red]")
        for issue in e.issues:
            console.print(f"  [red]X[/red] {issue}")
        sys.exit(1)

    console.print(f"[green]OK[/green] Loaded {len(prospects)} prospect(s) from [cyan]{input_path.name}[/cyan]")
    console.print(f"[green]OK[/green] Offer: [italic]{offer.solution[:70]}[/italic]")

    if not prospects:
        console.print("[yellow]No prospects to process.[/yellow]")
        sys.exit(0)

    if args.dry_run:
        console.print("\n[bold yellow]Dry run complete - no API calls made.[/bold yellow]")
        _print_prospect_table(prospects)
        sys.exit(0)

    # ── 2. Init pipeline ──────────────────────────────────────────────────
    from . import config
    from .pipeline import SequencePipeline, generate_sequences

    client = config.make_client()
    pipeline = SequencePipeline(client=client, offer=offer)

    # ── 3. Generate sequences ─────────────────────────────────────────────
    sequences = []
    errors = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Generating sequences...", total=len(prospects))

        def on_progress(current: int, total: int, label: str) -> None:
            progress.update(task, description=f"[cyan]{label}[/cyan]", advance=1)

        sequences, errors = generate_sequences(pipeline, prospects, on_progress=on_progress)

    # ── 4. Write output ───────────────────────────────────────────────────
    if sequences:
        from .output_writer import write_excel, write_csv, write_markdown
        excel_path = write_excel(sequences, errors, output_dir)
        csv_path = write_csv(sequences, output_dir)
        md_paths = write_markdown(sequences, output_dir)
        console.print("\n[bold green]Output written:[/bold green]")
        console.print(f"  Excel:    [cyan]{excel_path}[/cyan]")
        console.print(f"  CSV:      [cyan]{csv_path}[/cyan]")
        console.print(f"  Markdown: [cyan]{output_dir / 'markdown'}[/cyan] ({len(md_paths)} file(s))")

    # ── 5. Final summary ──────────────────────────────────────────────────
    console.print(f"\n[bold]Run complete:[/bold] {len(sequences)} sequence(s) generated, {len(errors)} failed")

    if errors:
        console.print("\n[bold red]Failures:[/bold red]")
        for pe in errors:
            console.print(f"  FAIL: {pe.prospect.first_name} @ {pe.prospect.company_name} "
                          f"(row {pe.prospect.row_num}): {pe.error}")

    if not sequences and errors:
        sys.exit(1)


def _print_prospect_table(prospects) -> None:
    table = Table(title="Prospects loaded", show_header=True)
    table.add_column("Name", style="cyan")
    table.add_column("Title")
    table.add_column("Company")
    table.add_column("Location")
    table.add_column("Trigger", style="green")
    for p in prospects:
        table.add_row(
            p.first_name,
            p.job_title,
            p.company_name,
            p.location,
            p.trigger or "[dim]fallback[/dim]",
        )
    console.print(table)


if __name__ == "__main__":
    main()
