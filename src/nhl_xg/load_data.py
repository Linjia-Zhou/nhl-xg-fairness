"""Load raw NHL and MoneyPuck files into DuckDB and build clean tables."""

from __future__ import annotations

from pathlib import Path
import json
import os
import tempfile

import duckdb

from nhl_xg.shot_filters import filter_excluded_shots


ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = ROOT / "data" / "processed" / "nhl_xg.duckdb"
NHL_JSON_DIR = ROOT / "data" / "raw" / "nhl"
SQL_FILES = (
    ROOT / "sql" / "01_load_raw.sql",
    ROOT / "sql" / "02_create_cleaned.sql",
)
TABLES = (
    "raw.nhl_games",
    "raw.moneypuck_shots",
    "clean.nhl_shots",
    "clean.moneypuck_shots",
)
JSON_CHUNK_SIZE = 1024 * 1024


def filter_nhl_json_file(path: Path) -> int:
    decoder = json.JSONDecoder()
    removed_total = 0
    temporary_path: Path | None = None

    try:
        with path.open("r", encoding="utf-8") as source:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as output:
                temporary_path = Path(output.name)
                buffer = ""
                position = 0
                exhausted = False

                def fill_buffer() -> None:
                    nonlocal buffer, exhausted
                    chunk = source.read(JSON_CHUNK_SIZE)
                    if chunk:
                        buffer += chunk
                    else:
                        exhausted = True

                def skip_whitespace() -> None:
                    nonlocal buffer, position
                    while True:
                        while position < len(buffer) and buffer[position].isspace():
                            position += 1
                        if position < len(buffer) or exhausted:
                            return
                        buffer = ""
                        position = 0
                        fill_buffer()

                skip_whitespace()
                if position == len(buffer) or buffer[position] != "[":
                    raise ValueError(f"{path} must contain a JSON array")
                position += 1
                output.write("[\n")
                first_game = True

                while True:
                    skip_whitespace()
                    if position == len(buffer):
                        raise ValueError(f"Unexpected end of JSON array in {path}")
                    if buffer[position] == "]":
                        position += 1
                        break
                    if buffer[position] == ",":
                        position += 1
                        skip_whitespace()

                    while True:
                        try:
                            game, end = decoder.raw_decode(buffer, position)
                            break
                        except json.JSONDecodeError:
                            if exhausted:
                                raise
                            buffer = buffer[position:]
                            position = 0
                            fill_buffer()

                    removed_total += filter_excluded_shots(game)
                    if not first_game:
                        output.write(",\n")
                    serialized = json.dumps(game, ensure_ascii=False, indent=2)
                    output.write("  " + serialized.replace("\n", "\n  "))
                    first_game = False
                    position = end

                    if position >= JSON_CHUNK_SIZE:
                        buffer = buffer[position:]
                        position = 0

                skip_whitespace()
                if position < len(buffer) or not exhausted:
                    trailing = buffer[position:] + source.read()
                    if trailing.strip():
                        raise ValueError(f"Unexpected trailing data after JSON array in {path}")
                output.write("\n]\n")
                output.flush()
                os.fsync(output.fileno())

        if temporary_path is None:
            raise RuntimeError(f"Failed to create a temporary file for {path}")
        os.replace(temporary_path, path)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    return removed_total


def main() -> None:
    os.chdir(ROOT)
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    for json_path in sorted(NHL_JSON_DIR.glob("*.json")):
        removed = filter_nhl_json_file(json_path)
        print(
            f"{json_path.name}: excluded {removed:,} empty-net or penalty-shot events",
            flush=True,
        )

    connection = duckdb.connect(str(DATABASE_PATH))
    try:
        for sql_file in SQL_FILES:
            print(f"Running {sql_file.relative_to(ROOT)}", flush=True)
            connection.execute(sql_file.read_text(encoding="utf-8"))

        print(f"Database: {DATABASE_PATH.relative_to(ROOT)}")
        for table in TABLES:
            count = connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count:,} rows")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
