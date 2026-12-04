import pathlib, sys
import duckdb
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "scripts"))
from recon import reconcile


def check(db, columns, **extra):
    cfg = {"source": "src", "target": "tgt", "keys": ["id"], "columns": columns, **extra}
    return reconcile(cfg, lambda q: db.execute(q).fetchall())


def test_finds_each_kind_of_defect():
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt VARCHAR, dt VARCHAR, name VARCHAR)")
    db.execute("CREATE TABLE tgt(id INT, amt DECIMAL(12,3), dt TIMESTAMP, name VARCHAR)")
    db.execute("""INSERT INTO src VALUES
        (1,'10.50','2026-01-01','a'), (2,'20.004','2026-01-02','b '), (3,'30','2026-01-03','c'),
        (4,'40','2026-01-04','d'),    (5,'9.99','2026-01-05','e'),    (6,'60','2026-01-06','f')""")
    db.execute("""INSERT INTO tgt VALUES
        (1,10.5,'2026-01-01','a'),     (2,20.0,'2026-01-02','b'),      (3,31,'2026-01-03 05:00','C'),
        (5,99.9,'2026-01-05',NULL),    (6,60,'2026-01-06','f'),        (7,70,'2026-01-07','g'),
        (7,70,'2026-01-07','g')""")
    r = check(db, {"amt": "number", "dt": "date", "name": "string"})
    assert r["status"] == "FAIL"
    assert (r["missing_in_target"], r["extra_in_target"]) == (1, 2)   # id 4 gone, id 7 twice
    assert r["counts"]["target"]["duplicate_keys"] == 1
    assert r["rows_compared"] == 5 and r["keys_skipped_as_duplicate"] == 1
    assert r["mismatches"]["amt"] == {"rounding": 1, "different": 1, "decimal_shift": 1}
    assert r["mismatches"]["dt"] == {"same_day_different_time": 1}
    assert r["mismatches"]["name"] == {"case_or_spaces": 2, "missing_value": 1}


def test_large_amounts_are_not_hidden():
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt DECIMAL(20,2))")
    db.execute("CREATE TABLE tgt(id INT, amt DECIMAL(20,2))")
    db.execute("INSERT INTO src VALUES (1, 12345678901234567.01)")
    db.execute("INSERT INTO tgt VALUES (1, 12345678901234567.99)")
    assert check(db, {"amt": "number"})["mismatches"]["amt"] == {"different": 1}


def test_identical_tables_pass():
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt DECIMAL(10,2))")
    db.execute("CREATE TABLE tgt(id INT, amt DECIMAL(10,2))")
    db.execute("INSERT INTO src VALUES (1, 5.00), (2, 7.25)")
    db.execute("INSERT INTO tgt VALUES (1, 5.00), (2, 7.25)")
    r = check(db, {"amt": "number"})
    assert r["status"] == "PASS" and r["mismatches"] == {}


def test_missing_column_stops_early():
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt DECIMAL(10,2))")
    db.execute("CREATE TABLE tgt(id INT)")
    r = check(db, {"amt": "number"})
    assert r["status"] == "FAIL" and "amt" in r["reason"]


def test_only_read_queries_are_sent():
    from recon import read_only
    import pytest
    for q in ["SELECT 1", "with x as (select 1) select * from x", "DESCRIBE t"]:
        assert read_only(q) == q
    for q in ["DROP TABLE t", "INSERT INTO t VALUES (1)", "SELECT 1; DROP TABLE t", "CREATE TABLE t AS SELECT 1"]:
        with pytest.raises(ValueError):
            read_only(q)
    db = duckdb.connect()
    db.execute("CREATE TABLE src(id INT, amt INT)")
    db.execute("CREATE TABLE tgt(id INT, amt INT)")
    with pytest.raises(ValueError):  # a hostile filter in a config is refused before it runs
        check(db, {"amt": "number"}, filter="1=1; DROP TABLE src")
