import json
import sqlite3


def save(path, groups, matches, errors, standard):
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        for name in [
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
                "left_id,right_id",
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
