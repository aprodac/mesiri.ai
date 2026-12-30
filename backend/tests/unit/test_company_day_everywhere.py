"""BE-55: a date made from a moment is the company's day, never the server's. ``x_at.date()`` is the UTC day: between
00:00 and 05:30 in India it says yesterday. The query gives the day instead (``project_day.local_date_sql``)."""

import re
from pathlib import Path

DOMAINS = Path(__file__).parents[2] / "src" / "mesiri" / "domains"
UTC_DAY = re.compile(r"""_at["'\])]*\.date\(\)|CAST\([a-z_.]*_at AS date\)|_at::date""")


def test_no_domain_takes_the_servers_day_of_a_moment():
    found = [f"{path.relative_to(DOMAINS)}:{n}: {line.strip()}" for path in sorted(DOMAINS.rglob("*.py"))
             for n, line in enumerate(path.read_text().splitlines(), 1) if UTC_DAY.search(line)]
    assert found == [], "Use project_day.local_date_sql in the query:\n" + "\n".join(found)
