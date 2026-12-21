"""Full MySQL dump (CREATE + INSERT) using credentials from artifacts/api-python/.env."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pymysql
from pymysql.converters import escape_item
from pymysql.constants import FIELD_TYPE

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / "artifacts" / "api-python" / ".env"
OUT_DIR = ROOT / "backups"


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def sql_literal(value, charset: str = "utf8mb4") -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (bytes, bytearray)):
        return "0x" + value.hex()
    if isinstance(value, memoryview):
        return "0x" + value.tobytes().hex()
    # pymysql escape_item covers str/int/float/decimal/date/datetime/timedelta
    return escape_item(value, charset)


def main() -> None:
    cfg = load_env(ENV_PATH)
    host = cfg["DB_HOST"]
    port = int(cfg.get("DB_PORT") or "3306")
    user = cfg["DB_USER"]
    password = cfg["DB_PASSWORD"]
    database = cfg["DB_NAME"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUT_DIR / f"{database}_full_backup_{stamp}.sql"

    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.Cursor,
        connect_timeout=30,
        read_timeout=120,
        write_timeout=120,
    )

    lines: list[str] = [
        f"-- CarWebs Motors full database backup",
        f"-- Source: {host}:{port}/{database}",
        f"-- Generated: {dt.datetime.now(dt.timezone.utc).isoformat()}",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS=0;",
        "SET UNIQUE_CHECKS=0;",
        "SET SQL_MODE='NO_AUTO_VALUE_ON_ZERO';",
        f"CREATE DATABASE IF NOT EXISTS `{database}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;",
        f"USE `{database}`;",
        "",
    ]

    try:
        with conn.cursor() as cur:
            cur.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")
            tables = [row[0] for row in cur.fetchall()]

            for table in tables:
                print(f"Dumping table: {table}")
                cur.execute(f"SHOW CREATE TABLE `{table}`")
                create_sql = cur.fetchone()[1]
                lines.append(f"-- ----------------------------")
                lines.append(f"-- Table structure for `{table}`")
                lines.append(f"-- ----------------------------")
                lines.append(f"DROP TABLE IF EXISTS `{table}`;")
                lines.append(f"{create_sql};")
                lines.append("")

                cur.execute(f"SELECT * FROM `{table}`")
                rows = cur.fetchall()
                col_names = [desc[0] for desc in cur.description]
                col_types = [desc[1] for desc in cur.description]

                lines.append(f"-- ----------------------------")
                lines.append(f"-- Records of `{table}` ({len(rows)} rows)")
                lines.append(f"-- ----------------------------")

                if not rows:
                    lines.append(f"-- (no rows)")
                    lines.append("")
                    continue

                cols_sql = ", ".join(f"`{c}`" for c in col_names)
                batch_size = 50
                for start in range(0, len(rows), batch_size):
                    chunk = rows[start : start + batch_size]
                    values_sql = []
                    for row in chunk:
                        rendered = []
                        for value, field_type in zip(row, col_types):
                            if value is None:
                                rendered.append("NULL")
                            elif field_type in {
                                FIELD_TYPE.TINY,
                                FIELD_TYPE.SHORT,
                                FIELD_TYPE.LONG,
                                FIELD_TYPE.LONGLONG,
                                FIELD_TYPE.INT24,
                                FIELD_TYPE.YEAR,
                            }:
                                rendered.append(str(int(value)))
                            elif field_type in {
                                FIELD_TYPE.FLOAT,
                                FIELD_TYPE.DOUBLE,
                                FIELD_TYPE.DECIMAL,
                                FIELD_TYPE.NEWDECIMAL,
                            }:
                                rendered.append(str(value))
                            elif field_type in {FIELD_TYPE.BIT}:
                                rendered.append(sql_literal(value))
                            else:
                                rendered.append(sql_literal(value))
                        values_sql.append("(" + ", ".join(rendered) + ")")
                    lines.append(
                        f"INSERT INTO `{table}` ({cols_sql}) VALUES\n"
                        + ",\n".join(values_sql)
                        + ";"
                    )
                lines.append("")

            # Views
            cur.execute("SHOW FULL TABLES WHERE Table_type = 'VIEW'")
            views = [row[0] for row in cur.fetchall()]
            for view in views:
                print(f"Dumping view: {view}")
                cur.execute(f"SHOW CREATE VIEW `{view}`")
                create_view = cur.fetchone()[1]
                lines.append(f"-- ----------------------------")
                lines.append(f"-- View structure for `{view}`")
                lines.append(f"-- ----------------------------")
                lines.append(f"DROP VIEW IF EXISTS `{view}`;")
                lines.append(f"{create_view};")
                lines.append("")

            # Routines
            cur.execute(
                """
                SELECT ROUTINE_NAME, ROUTINE_TYPE
                FROM information_schema.ROUTINES
                WHERE ROUTINE_SCHEMA = %s
                """,
                (database,),
            )
            for name, rtype in cur.fetchall():
                print(f"Dumping {rtype.lower()}: {name}")
                if rtype == "PROCEDURE":
                    cur.execute(f"SHOW CREATE PROCEDURE `{name}`")
                    create_body = cur.fetchone()[2]
                    drop = f"DROP PROCEDURE IF EXISTS `{name}`;"
                else:
                    cur.execute(f"SHOW CREATE FUNCTION `{name}`")
                    create_body = cur.fetchone()[2]
                    drop = f"DROP FUNCTION IF EXISTS `{name}`;"
                lines.append(f"-- ----------------------------")
                lines.append(f"-- {rtype} `{name}`")
                lines.append(f"-- ----------------------------")
                lines.append("DELIMITER ;;")
                lines.append(drop)
                # SHOW CREATE often already includes CREATE ... ; keep as-is
                body = create_body.rstrip()
                if not body.endswith(";"):
                    body += ";"
                lines.append(body + ";;")
                lines.append("DELIMITER ;")
                lines.append("")

            # Triggers
            cur.execute(f"SHOW TRIGGERS FROM `{database}`")
            triggers = cur.fetchall()
            # columns: Trigger, Event, Table, Statement, Timing, Created, sql_mode, Definer, character_set_client, collations...
            for trig in triggers:
                trig_name = trig[0]
                print(f"Dumping trigger: {trig_name}")
                cur.execute(f"SHOW CREATE TRIGGER `{trig_name}`")
                create_trig = cur.fetchone()[2]
                lines.append(f"-- ----------------------------")
                lines.append(f"-- Trigger `{trig_name}`")
                lines.append(f"-- ----------------------------")
                lines.append("DELIMITER ;;")
                lines.append(f"DROP TRIGGER IF EXISTS `{trig_name}`;")
                body = create_trig.rstrip()
                if not body.endswith(";"):
                    body += ";"
                lines.append(body + ";;")
                lines.append("DELIMITER ;")
                lines.append("")

        lines.append("SET FOREIGN_KEY_CHECKS=1;")
        lines.append("SET UNIQUE_CHECKS=1;")
        lines.append("-- Backup complete")

        text = "\n".join(lines) + "\n"
        # Normalize Windows newlines for SQL tooling
        text = re.sub(r"\r\n?", "\n", text)
        out_path.write_text(text, encoding="utf-8")
        print(f"Wrote {out_path} ({out_path.stat().st_size} bytes)")
        print(f"Tables: {len(tables)}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
