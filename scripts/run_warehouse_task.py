"""Run a warehouse subprocess with only its own file-backed database credential."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

SECRET_DIR = Path("/run/secrets")


def task_environment(kind, environ=None, secret_dir=SECRET_DIR):
    source = os.environ if environ is None else environ
    # Do not forward Airflow metadata credentials, DATABASE_URL or other secrets.
    env = {key: source[key] for key in ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH")
           if key in source}
    name = "healthcare_loader" if kind == "loader" else "healthcare_dbt"
    password = (secret_dir / (name + "_password")).read_text(encoding="utf-8").rstrip("\r\n")
    if not password or "\n" in password or "\r" in password:
        raise ValueError("Warehouse credential file is empty or malformed")
    env["DATABASE_URL"] = ""
    if kind == "loader":
        env.update(DB_HOST="postgres", DB_PORT="5432", DB_NAME="healthcare",
                   DB_USER=name, DB_PASSWORD=password)
    elif kind == "dbt":
        env.update(DBT_HOST="postgres", DBT_PORT="5432", DBT_DBNAME="healthcare",
                   DBT_USER=name, DBT_SCHEMA="analytics", DBT_ENV_SECRET_PASSWORD=password,
                   DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    else:
        raise ValueError("Unknown warehouse task")
    return env, password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["loader", "dbt"])
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        env, password = task_environment(args.kind)
    except (OSError, ValueError):
        print("Warehouse credential unavailable or invalid; check the mounted secret.", file=sys.stderr)
        return 1
    if args.kind == "loader":
        command = [sys.executable, "scripts/load_raw_to_postgres.py", *args.arguments]
    else:
        command = [str(Path(sys.executable).with_name("dbt")), *args.arguments]
    # Redact child output before it reaches Airflow task logs.
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as process:
        for line in process.stdout:
            print(line.replace(password, "***"), end="", flush=True)
        return process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
