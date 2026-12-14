import json
import sqlite3


def save(path, groups, matches, errors, standard):
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        for name in [
            "allocations",
            "unapplied",
            "matches",
            "exceptions",
            "standard",
            "sap",
            "tally",
            "bank",
            "parties",
            "raw",
        ]:
            db.execute("DROP TABLE IF EXISTS " + name)
        db.execute("CREATE TABLE parties(id TEXT PRIMARY KEY,name TEXT)")
        db.executemany(
            "INSERT INTO parties VALUES (?,?)",
            {i.party: i.name for i in groups[0]}.items(),
        )
        db.execute(
            "CREATE TABLE raw(source TEXT,id TEXT,payload TEXT,PRIMARY KEY(source,id))"
        )
        for name, rows in zip(["sap", "tally", "bank"], groups):
            db.execute(
                f"CREATE TABLE {name}(id TEXT PRIMARY KEY,txn_date DATE,party TEXT REFERENCES parties(id),signed_paise INTEGER,description TEXT,net_paise INTEGER,due_paise INTEGER)"
            )
            db.execute(
                f"CREATE INDEX {name}_lookup ON {name}(party,txn_date,signed_paise)"
            )
            db.executemany(
                "INSERT INTO raw VALUES(?,?,?)",
                [(name, x.id, json.dumps(x.raw)) for x in rows],
            )
            db.executemany(
                f"INSERT INTO {name} VALUES(?,?,?,?,?,?,?)",
                [
                    (x.id, x.date, x.party or None, x.amount, x.text, x.net, x.due)
                    for x in rows
                ],
            )
        for name, columns, rows, key in [
            (
                "matches",
                "match_id left_source left_id right_source right_id match_type confidence reason",
                matches,
                "left_source,left_id,right_source,right_id",
            ),
            (
                "exceptions",
                "source record_id exception_type note",
                errors,
                "source,record_id",
            ),
            (
                "standard",
                "source source_id txn_date party_id direction amount category reference flags",
                standard,
                "source,source_id",
            ),
        ]:
            fields = columns.split()
            db.execute(f"CREATE TABLE {name} ({','.join(fields)}, PRIMARY KEY({key}))")
            db.executemany(
                f"INSERT INTO {name} VALUES({','.join('?' for _ in fields)})", rows
            )


def archive(
    path, groups, settled, run, opening, meta, decisions, summary, plan, matches, errors
):
    import zlib

    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        db.execute(
            "CREATE TABLE IF NOT EXISTS history(seq INTEGER PRIMARY KEY, run TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, metadata TEXT, snapshot BLOB)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS reviews(seq INTEGER REFERENCES history(seq), source TEXT, record_id TEXT, status TEXT, note TEXT, target TEXT, PRIMARY KEY(seq,source,record_id))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS policies(version TEXT PRIMARY KEY, document TEXT)"
        )
        # Protect audit rows from accidental SQL edits across rebuilds.
        for table in ("history", "reviews", "policies"):
            for action in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS lock_{table}_{action}
                    BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'Append-only audit table'); END""")
        db.execute(
            "CREATE TABLE allocations(invoice TEXT REFERENCES sap(id),voucher TEXT REFERENCES tally(id),paise INTEGER CHECK(paise>0),PRIMARY KEY(invoice,voucher))"
        )
        db.executemany(
            "INSERT INTO allocations VALUES (?,?,?)",
            [(i.id, v.id, a) for (i, v), a in settled.allocations.items()],
        )
        db.execute(
            "CREATE TABLE unapplied(voucher TEXT PRIMARY KEY REFERENCES tally(id),paise INTEGER CHECK(paise>0))"
        )
        db.executemany(
            "INSERT INTO unapplied VALUES (?,?)",
            [(v.id, a) for v, a in settled.unapplied.items()],
        )
        for table, key, limit in [
            ("sap", "invoice", "due_paise"),
            ("tally", "voucher", "abs(signed_paise)"),
        ]:
            if db.execute(
                f"SELECT 1 FROM allocations JOIN {table} ON id={key} GROUP BY id HAVING SUM(paise)>{limit}"
            ).fetchone():
                raise ValueError("Double allocation")
        for side in ("left", "right"):
            if db.execute(
                f"SELECT 1 FROM matches m LEFT JOIN raw r ON r.id=m.{side}_id AND r.source=m.{side}_source WHERE r.id IS NULL"
            ).fetchone():
                raise ValueError("Orphan link")
        if plan:
            db.execute(
                "INSERT OR IGNORE INTO policies VALUES (?,?)",
                (meta["policy"], json.dumps(plan)),
            )
        snapshot = {
            "raw": [[x.raw for x in g] for g in groups],
            "opening": opening,
            "summary": summary,
            "matches": matches,
            "exceptions": errors,
        }
        seq = db.execute(
            "INSERT INTO history(run,metadata,snapshot) VALUES(?,?,?)",
            (run, json.dumps(meta), zlib.compress(json.dumps(snapshot).encode())),
        ).lastrowid
        db.executemany(
            "INSERT INTO reviews VALUES(?,?,?,?,?,?)", [(seq, *r) for r in decisions]
        )
        return [
            [seq, ts, json.loads(m)]
            for seq, ts, m in db.execute(
                "SELECT seq,created,metadata FROM history ORDER BY seq DESC LIMIT 25"
            )
        ]
