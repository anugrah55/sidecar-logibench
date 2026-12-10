"""Load the pg_dump COPY blocks of the LogiBench history into a local SQLite file for analysis."""
import gzip, sqlite3, sys, re

src, out = sys.argv[1], sys.argv[2]

def unescape(field):
    if field == r"\N":
        return None
    # pg COPY text format escapes
    return re.sub(r"\\(.)", lambda m: {"t": "\t", "n": "\n", "r": "\r", "\\": "\\", "b": "\b", "f": "\f", "v": "\v"}.get(m.group(1), m.group(1)), field)

db = sqlite3.connect(out)
table = cols = None
counts = {}
with gzip.open(src, "rt", encoding="utf-8") as fh:
    for line in fh:
        line = line.rstrip("\n")
        if table is None:
            m = re.match(r"COPY public\.(\w+) \((.*)\) FROM stdin;", line)
            if m:
                table = m.group(1)
                cols = [c.strip().strip('"') for c in m.group(2).split(",")]
                qcols = ", ".join(f'"{c}"' for c in cols)
                db.execute(f'DROP TABLE IF EXISTS "{table}"')
                db.execute(f'CREATE TABLE "{table}" ({qcols})')
            continue
        if line == r"\.":
            table = None
            continue
        vals = [unescape(v) for v in line.split("\t")]
        if len(vals) != len(cols):
            print("bad row", table, len(vals), len(cols), file=sys.stderr)
            continue
        db.execute(f'INSERT INTO "{table}" VALUES ({",".join("?" * len(cols))})', vals)
        counts[table] = counts.get(table, 0) + 1
db.commit()
print(counts)
