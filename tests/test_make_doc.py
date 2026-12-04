import pathlib, sys
import duckdb
from docx import Document
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "scripts"))
from recon import reconcile
from make_doc import build


def doc_text(path):
    d = Document(path)
    parts = [p.text for p in d.paragraphs]
    parts += [c.text for t in d.tables for row in t.rows for c in row.cells]
    return "\n".join(parts)


def test_document_carries_the_run_numbers_and_findings(tmp_path):
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt DECIMAL(10,2))")
    db.execute("CREATE TABLE tgt(id INT, amt DECIMAL(10,2))")
    db.execute("INSERT INTO src VALUES (1, 9.99), (2, 5.00), (3, 1234.50)")
    db.execute("INSERT INTO tgt VALUES (1, 99.90), (2, 5.00)")
    cfg = {"source": "src", "target": "tgt", "keys": ["id"], "columns": {"amt": "number"}}
    res = reconcile(cfg, lambda q: db.execute(q).fetchall())
    findings = {"summary": ["One row is missing and one amount moved a decimal place."],
                "findings": [{"finding": "1 row missing", "cause": "partial load", "label": "Unknown",
                              "evidence": "count only", "proof_sql": "SELECT 1"}],
                "recommendations": ["Reload the missing row."], "evidence": ["No git history."]}
    out = tmp_path / "r.docx"
    build(cfg, res, findings, out)
    text = doc_text(out)
    assert "VERDICT: FAIL" in text
    assert "decimal_shift" in text and "1,249.49" in text        # sum of source amounts, from recon.py
    assert "One row is missing" in text and "Reload the missing row." in text
    assert "partial load" in text and "Unknown" in text


def test_passing_run_makes_a_short_document(tmp_path):
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt INT)")
    db.execute("CREATE TABLE tgt(id INT, amt INT)")
    db.execute("INSERT INTO src VALUES (1, 5)")
    db.execute("INSERT INTO tgt VALUES (1, 5)")
    cfg = {"source": "src", "target": "tgt", "keys": ["id"], "columns": {"amt": "number"}}
    res = reconcile(cfg, lambda q: db.execute(q).fetchall())
    build(cfg, res, {"summary": ["Source and target match."]}, tmp_path / "p.docx")
    text = doc_text(tmp_path / "p.docx")
    assert "VERDICT: PASS" in text and "No value differences" in text and "No findings." in text
