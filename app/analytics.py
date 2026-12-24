"""Read only the published aggregate marts used by the dashboard."""
from decimal import Decimal

import psycopg

from app.config import get_settings


def integer(value):
    return None if value is None else int(value)


def number(value):
    return None if value is None else float(value)


def rate(positive, eligible):
    """A count-weighted rate, with no rate for an unknown or empty denominator."""
    if positive is None or eligible is None or eligible <= 0:
        return None
    return float(Decimal(positive) / Decimal(eligible))


def group_row(key, row):
    group, eligible, positive = row
    return {
        key: group, "eligible_encounters": integer(eligible),
        "early_readmission_encounters": integer(positive),
        "early_readmission_rate": rate(positive, eligible),
    }


def dashboard_data() -> dict:
    with psycopg.connect(**get_settings().api_database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            groups = {}
            # Identifiers are fixed application constants, never request inputs.
            for name, key, table in (
                ("by_age", "age_band", "mart_readmission_by_age"),
                ("by_gender", "gender", "mart_readmission_by_gender"),
                ("by_race", "race", "mart_readmission_by_race"),
                ("by_length_of_stay", "length_of_stay_days", "mart_readmission_by_length_of_stay"),
            ):
                cursor.execute(
                    f"SELECT {key}, eligible_encounters, early_readmission_encounters "
                    f"FROM analytics.{table} ORDER BY {key} NULLS LAST"
                )
                groups[name] = [group_row(key, row) for row in cursor.fetchall()]
            cursor.execute(
                "SELECT admission_type_id, discharge_disposition_id, eligible_encounters, "
                "early_readmission_encounters, average_length_of_stay_days "
                "FROM analytics.mart_readmission_kpis "
                "ORDER BY admission_type_id NULLS LAST, discharge_disposition_id NULLS LAST"
            )
            published = []
            for admission, discharge, eligible, positive, average in cursor.fetchall():
                published.append({
                    "admission_type_id": admission, "discharge_disposition_id": discharge,
                    "eligible_encounters": integer(eligible),
                    "early_readmission_encounters": integer(positive),
                    "early_readmission_rate": rate(positive, eligible),
                    "average_length_of_stay_days": number(average),
                })
            cursor.execute(
                "SELECT total_encounters, eligible_encounters, early_readmission_encounters, "
                "early_readmission_rate, average_length_of_stay_days "
                "FROM analytics.mart_readmission_overall"
            )
            overall_rows = cursor.fetchall()
            if len(overall_rows) != 1:
                raise RuntimeError("Overall dashboard mart must contain exactly one row")
            total, eligible, positive, overall_rate, average = overall_rows[0]
    return {
        **groups, "published_kpis": published,
        "overall": {
            "total_encounters": integer(total), "eligible_encounters": integer(eligible),
            "early_readmission_encounters": integer(positive),
            "early_readmission_rate": number(overall_rate),
            "average_length_of_stay_days": number(average),
        },
        "overall_availability": (
            "Total counts raw encounters. Eligibility requires a staging encounter ID and "
            "recognized outcome. Average stay uses eligible encounters with known stays."
        ),
    }
