import pytest

from contract_risk.extractors import (
    duration_in_months,
    extract_entities,
    parse_number,
    payment_days,
)


@pytest.mark.parametrize("token,expected", [
    ("90", 90), ("ninety", 90), ("three (3)", 3), ("one hundred and twenty", 120),
    ("twenty-one", 21), ("banana", None),
])
def test_parse_number(token, expected):
    assert parse_number(token) == expected


def test_payment_days_takes_longest_window():
    assert payment_days("Pay within 15 days, or net 45 for annual plans.") == 45
    assert payment_days("No numbers here") is None


def test_duration_in_months():
    assert duration_in_months("for a period of three (3) years thereafter") == 36
    assert duration_in_months("for six (6) months") == 6


def test_extract_entities():
    text = ('This Agreement is made on 1 March 2026 between Acme Pvt. Ltd. ("Client") and '
            'Jane Doe ("Contractor").\n1. FEES\nClient shall pay INR 50,000 within 30 days.\n'
            '2. LAW\nThis Agreement is governed by the laws of India.')
    e = extract_entities(text)
    assert e.parties == ["Acme Pvt. Ltd.", "Jane Doe"]
    assert e.effective_date == "1 March 2026"
    assert e.amounts == ["INR 50,000"]
    assert e.payment_days == 30
    assert e.governing_law == "India"
