from datetime import datetime, timedelta

import pytest

from orders import validate_cancellation


CREATED = datetime(2026, 5, 1, 12, 0, 0)


@pytest.mark.parametrize("status, minutes", [("PAID", 30), ("PROCESSING", 15)])
@pytest.mark.parametrize("seconds", [-1, 0, 1])
def test_cancellation_deadline(status, minutes, seconds):
    order = {"status": status, "created_at": CREATED.isoformat()}
    now = CREATED + timedelta(minutes=minutes, seconds=seconds)
    if seconds > 0:
        with pytest.raises(ValueError, match="Upłynął czas"):
            validate_cancellation(order, now)
    else:
        validate_cancellation(order, now)


@pytest.mark.parametrize("date", [None, "", "2020-01-01T10:00:00", "2099-01-01T10:00:00"])
def test_new_has_no_time_limit(date):
    validate_cancellation({"status": "NEW", "created_at": date}, CREATED)


@pytest.mark.parametrize("status", ["PAID", "PROCESSING"])
@pytest.mark.parametrize("date", [None, "", "abc", "2026-02-30T12:00:00", "2026-05-01T12:00:01"])
def test_unverifiable_age_is_rejected(status, date):
    with pytest.raises(ValueError, match="utworzenia"):
        validate_cancellation({"status": status, "created_at": date}, CREATED)


@pytest.mark.parametrize(
    "status, reason",
    [
        ("SHIPPED", "do dostawy"),
        ("DELIVERED", "dostarczono"),
        ("CANCELLED", "już anulowane"),
        ("UNKNOWN", "Nieznany status"),
    ],
)
def test_blocked_status_explains_refusal(status, reason):
    with pytest.raises(ValueError, match=reason):
        validate_cancellation({"status": status}, CREATED)
