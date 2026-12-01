"""The test runner: the test database also gets the log's monthly sections for the dates the tests freeze the clock on.

The migrations make the sections from the month the test database is built in. The tests freeze the clock on dates in
2026 (January to November), so from 2026-12-01 a test that opened a patient file on a frozen date found no section
for its month and failed. The live site is not touched by this: it keeps its sections 6 months ahead (core.partitions).
"""

import datetime as dt

from django.test.runner import DiscoverRunner

# The first month a test freezes the clock in, and how many months after it to cover.
FROZEN_FROM = dt.date(2026, 1, 1)
FROZEN_MONTHS = 12


class Runner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        config = super().setup_databases(**kwargs)
        from core.partitions import ensure_all

        ensure_all(today=FROZEN_FROM, months_ahead=FROZEN_MONTHS)
        return config
