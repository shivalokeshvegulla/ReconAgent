"""Build a Word summary of one reconciliation run.

Usage: make_doc.py <config.yaml> <result.json> <findings.json> <out.docx>

Every number comes from result.json (recon.py output). The narrative (summary,
findings, causes, recommendations) comes from findings.json, written by the agent.
"""
import datetime, json, sys
from decimal import Decimal, InvalidOperation
import yaml
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

CATEGORIES = {
    "missing_value": "NULL on one side only",
    "rounding": "Numbers differ by no more than the tolerance",
    "decimal_shift": "One value is 10x or 100x the other (units or scale)",
    "same_day_different_time": "Same date, different time (often processing lag, usually not a defect)",
    "unreadable_date": "Could not be read as a date on one side",
    "case_or_spaces": "Text differs only in upper/lower case or spaces",
    "different": "Any other difference (on a date column: another day)",
}
LABELS = {"Confirmed": "2E7D32", "Likely": "B26A00", "Unknown": "616161"}
LABEL_MEANING = {"Confirmed": "proven by evidence in code, history or data",
                 "Likely": "fits the evidence, not proven",
                 "Unknown": "no evidence either way; said rather than guessed"}


def num(v):
    """Format a count or a decimal string with thousands separators."""
    if v is None:
        return "-"
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return str(v)
    if d == d.to_integral():
        return f"{int(d):,}"
    places = max(2, -d.normalize().as_tuple().exponent)  # keep cents, drop padding zeros
    return f"{d:,.{places}f}"


def diff(a, b):
    try:
        d = Decimal(str(b)) - Decimal(str(a))
    except (InvalidOperation, TypeError):
        return ""
    return "0" if d == 0 else ("+" if d > 0 else "") + num(d)


def shade(cell, hex_color):
    props = cell._tc.get_or_add_tcPr()
    fill = OxmlElement("w:shd")
    fill.set(qn("w:val"), "clear")
    fill.set(qn("w:fill"), hex_color)
    props.append(fill)


def table(doc, header, rows):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for cell, text in zip(t.rows[0].cells, header):
        cell.text = ""
        cell.paragraphs[0].add_run(str(text)).bold = True
        shade(cell, "E8EEF7")
    for row in rows:
        cells = t.add_row().cells
        for cell, text in zip(cells, row):
            cell.text = str(text)
    doc.add_paragraph()
    return t


def build(cfg, res, fnd, out):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)
    status = res.get("status", "UNKNOWN")
    counts = res.get("counts", {})
    src, tgt = counts.get("source", {}), counts.get("target", {})
    mism = res.get("mismatches", {})
    run_at = res.get("run_at") or datetime.date.today().isoformat()

    doc.add_heading(f"Reconciliation report: {res['source']} → {res['target']}", 0)
    p = doc.add_paragraph()
    r = p.add_run(f"  VERDICT: {status}  ")
    r.bold, r.font.size = True, Pt(16)
    r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    r.font.highlight_color = 4 if status == "PASS" else 6  # green or red
    doc.add_paragraph(f"Run: {run_at}    Mode: {fnd.get('mode', 'Databricks')}    "
                      f"Config: {fnd.get('config', '')}")

    doc.add_heading("1. Summary", 1)
    for para in fnd.get("summary", []):
        doc.add_paragraph(para)
    if "reason" in res:
        doc.add_paragraph(f"The run stopped early: {res['reason']}")
    else:
        lag = sum(col.get("same_day_different_time", 0) for col in mism.values())
        values = sum(n for col in mism.values() for n in col.values()) - lag
        table(doc, ["Key number", "Value"], [
            ["Rows in source / target", f"{num(src.get('rows'))} / {num(tgt.get('rows'))}"],
            ["Missing in target", num(res.get("missing_in_target"))],
            ["Extra in target", num(res.get("extra_in_target"))],
            ["Duplicate keys source / target",
             f"{num(src.get('duplicate_keys'))} / {num(tgt.get('duplicate_keys'))}"],
            ["Rows value-checked", num(res.get("rows_compared"))],
            ["Keys skipped (duplicates, not value-checked)", num(res.get("keys_skipped_as_duplicate"))],
            ["Columns with differences", f"{len(mism)} of {len(cfg.get('columns', {}))}"],
            ["Value differences found", num(values)],
            ["Same day, different time (usually lag, not counted above)", num(lag)],
        ])

    doc.add_heading("2. What was compared", 1)
    table(doc, ["Item", "Value"], [
        ["Source table", res["source"]], ["Target table", res["target"]],
        ["Key", ", ".join(cfg.get("keys", []))], ["Filter", res.get("filter", "1=1")],
        ["Number tolerance", cfg.get("tolerance", 0.01)],
        ["Columns checked", ", ".join(f"{c} ({k})" for c, k in cfg.get("columns", {}).items())],
    ])

    if "counts" in res:
        doc.add_heading("3. Counts side by side", 1)
        rows = [["Rows", num(src["rows"]), num(tgt["rows"]), diff(src["rows"], tgt["rows"])],
                ["Duplicate keys", num(src["duplicate_keys"]), num(tgt["duplicate_keys"]),
                 diff(src["duplicate_keys"], tgt["duplicate_keys"])]]
        for c in src["columns"]:
            s, t = src["columns"][c], tgt["columns"][c]
            for stat in ("distinct", "nulls", "sum"):
                if stat in s or stat in t:
                    rows.append([f"{c}: {stat}", num(s.get(stat)), num(t.get(stat)),
                                 diff(s.get(stat), t.get(stat))])
        table(doc, ["Measure", "Source", "Target", "Difference"], rows)

    schema = res.get("schema", {})
    doc.add_heading("4. Schema differences", 1)
    srows = [[c, "only in source", ""] for c in schema.get("only_in_source", [])]
    srows += [[c, "only in target", ""] for c in schema.get("only_in_target", [])]
    srows += [[c, "type changed", f"{a} → {b}"] for c, (a, b) in schema.get("type_changes", {}).items()]
    if srows:
        table(doc, ["Column", "Difference", "Types"], srows)
    else:
        doc.add_paragraph("None: both sides have the same columns and types.")

    doc.add_heading("5. Value mismatches per column", 1)
    compared = res.get("rows_compared") or 0
    mrows = [[c, k, num(n), f"{100 * n / compared:.2f}%" if compared else "-", CATEGORIES.get(k, "")]
             for c, kinds in mism.items() for k, n in sorted(kinds.items(), key=lambda x: -x[1])]
    if mrows:
        table(doc, ["Column", "Category", "Rows", "% of compared", "Meaning"], mrows)
    else:
        doc.add_paragraph("No value differences in the compared rows.")
    if res.get("keys_skipped_as_duplicate"):
        doc.add_paragraph(f"Note: {num(res['keys_skipped_as_duplicate'])} keys appear more than once, "
                          "so their rows were not value-checked.")

    doc.add_heading("6. Findings and likely causes", 1)
    findings = fnd.get("findings", [])
    if findings:
        t = table(doc, ["#", "Finding", "Likely cause", "Label", "Evidence"],
                  [[i, f["finding"], f["cause"], f["label"], f["evidence"]]
                   for i, f in enumerate(findings, 1)])
        for row, f in zip(t.rows[1:], findings):
            first = f["label"].split()[0] if f["label"] else ""
            shade(row.cells[3], {"Confirmed": "DCEFDC", "Likely": "FCEBD0"}.get(first, "EEEEEE"))
    else:
        doc.add_paragraph("No findings.")

    doc.add_heading("7. Recommendations", 1)
    for rec in fnd.get("recommendations", []) or ["None."]:
        doc.add_paragraph(rec, style="List Number")

    doc.add_heading("8. Investigation evidence", 1)
    for ev in fnd.get("evidence", []) or ["None recorded."]:
        doc.add_paragraph(ev, style="List Bullet")

    sql = [(i, f["proof_sql"]) for i, f in enumerate(findings, 1) if f.get("proof_sql")]
    if sql:
        doc.add_heading("9. SQL to prove each cause (run by a person, not the agent)", 1)
        for i, q in sql:
            doc.add_paragraph(f"Finding {i}", style="Heading 3")
            code = doc.add_paragraph().add_run(q)
            code.font.name, code.font.size = "Consolas", Pt(9)

    doc.add_heading("How to read this report", 1)
    for label, meaning in LABEL_MEANING.items():
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(label)
        r.bold, r.font.color.rgb = True, RGBColor.from_string(LABELS[label])
        p.add_run(f": {meaning}.")
    doc.add_paragraph("Every number in sections 1 to 5 was produced by scripts/recon.py with read-only "
                      "queries. Categories are rule-based hints, not proof. Rows with duplicate keys "
                      "are counted but not value-checked.")
    foot = doc.sections[0].footer.paragraphs[0]
    foot.text = f"Recon Agent · {res['source']} → {res['target']} · {run_at}"
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.save(out)


if __name__ == "__main__":
    config_path, result_path, findings_path, out_path = sys.argv[1:5]
    with open(config_path) as f:
        config = yaml.safe_load(f)
    with open(result_path) as f:
        result = json.load(f)
    with open(findings_path) as f:
        found = json.load(f)
    build(config, result, found, out_path)
    print(out_path)
