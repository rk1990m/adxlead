import pytest

from salesagent import pricing


def test_rates_match_cloudesk_site():
    # Values published in the Cloudesk Work CLAUDE.md (29 Nov 2026)
    expected = {"ai-llm-integration-developer": 75, "full-stack-developer": 60, "devops-cloud-engineer": 60,
                "backend-developer": 55, "react-native-developer": 55, "ui-ux-frontend-developer": 50,
                "webflow-developer": 45, "qa-test-automation-engineer": 40, "golang-backend-developer": 35,
                "flutter-mobile-developer": 30, "wordpress-woocommerce-developer": 25}
    assert {r: pricing.hourly_rate(r) for r in expected} == expected
    assert min(pricing.hourly_rate(r) for r in pricing.PREVIOUS_HOURLY) * 10 == 250  # "from $250/week"


def test_monthly_single_seat_gets_new_year_discount():
    q = pricing.quote([{"role": "full-stack-developer", "seats": 1}], "growth", "monthly")
    assert q["previous_total"] == 6720 and q["list_total"] == 4800
    assert [d["label"] for d in q["discounts"]] == ["20% OFF New Year Discount"]
    assert q["first_payment"] == 3840 and q["per_period_after"] == 4800
    assert q["total_saving_first_payment"] == 2880


def test_weekly_gets_no_new_year_discount():
    q = pricing.quote([{"role": "backend-developer", "seats": 1}], "starter", "weekly")
    assert q["discounts"] == [] and q["first_payment"] == 550


def test_team_discount_stacks_before_new_year_then_partner_and_extra_capped():
    q = pricing.quote([{"role": "full-stack-developer", "seats": 2}, {"role": "qa-test-automation-engineer", "seats": 1}],
                      "dedicated", "monthly", partner_code=True, extra_discount_percent=50, max_extra_discount=5)
    labels = [d["label"] for d in q["discounts"]]
    assert labels == ["Team discount (3 seats)", "20% OFF New Year Discount", "Partner code", "Special discount"]
    list_total = (60 * 160 * 2) + (40 * 160)
    assert q["list_total"] == list_total
    expected = list_total * 0.9 * 0.8 * 0.9 * 0.95  # extra capped at 5%
    assert q["first_payment"] == pytest.approx(expected, abs=0.01)
    assert q["discounts"][-1]["percent"] == 5


def test_five_seats_get_twenty_percent_team_discount():
    assert pricing.team_discount_percent(5) == 20 and pricing.team_discount_percent(4) == 10
    assert pricing.team_discount_percent(2) == 0


def test_bad_input():
    with pytest.raises(ValueError):
        pricing.quote([{"role": "nope"}])
    with pytest.raises(ValueError):
        pricing.quote([{"role": "backend-developer"}], package="huge")
