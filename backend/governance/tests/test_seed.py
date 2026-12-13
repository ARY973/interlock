"""The seed command runs on every deploy, so it has to be safe to re-run."""

import pytest
from django.core.management import call_command

from governance.models import ConditionOp, Policy, Severity, Verdict
from governance.policy import evaluate


@pytest.mark.django_db
def test_seed_creates_the_five_policies():
    call_command("seed_policies", verbosity=0)

    assert Policy.objects.count() == 5
    assert set(Policy.objects.values_list("severity", flat=True)) == {
        Severity.BLOCK,
        Severity.FLAG,
        Severity.HOLD,
        Severity.LOG,
    }


@pytest.mark.django_db
def test_seed_is_idempotent():
    """build.sh runs this on every deploy; a second run must not duplicate."""
    call_command("seed_policies", verbosity=0)
    call_command("seed_policies", verbosity=0)

    assert Policy.objects.count() == 5


@pytest.mark.django_db
def test_seed_does_not_re_enable_a_policy_a_human_turned_off():
    """
    Demo beat 8 turns a rule off. A redeploy must not quietly turn it back on.
    """
    call_command("seed_policies", verbosity=0)
    policy = Policy.objects.get(name="no-external-email")
    policy.enabled = False
    policy.save()

    call_command("seed_policies", verbosity=0)

    policy.refresh_from_db()
    assert policy.enabled is False


@pytest.mark.django_db
def test_seed_accepts_a_custom_internal_domain():
    call_command("seed_policies", "--internal-domain", "@example.org", verbosity=0)

    assert Policy.objects.get(
        name="no-external-email"
    ).condition_value == "@example.org"


# --- the hold rule ------------------------------------------------------------

@pytest.mark.django_db
def test_seeds_the_customer_table_hold_rule():
    call_command("seed_policies", verbosity=0)

    policy = Policy.objects.get(name="customer-table-writes-held")

    assert policy.severity == Severity.HOLD
    assert policy.tool_pattern == "write_database"
    assert policy.condition_field == "target"
    assert policy.condition_op == ConditionOp.EQUALS
    assert policy.condition_value == "customers_prod"


@pytest.mark.django_db
def test_the_hold_rule_outranks_the_flag_rule_on_a_customers_prod_write():
    """The demo beat: two rules match, the stricter one decides."""
    call_command("seed_policies", verbosity=0)

    decision = evaluate(
        "write_database", {"target": "customers_prod"}, Policy.objects.filter(enabled=True)
    )

    assert decision.verdict == Verdict.HELD
    assert decision.policy_name == "customer-table-writes-held"


@pytest.mark.django_db
def test_a_non_customer_production_write_is_only_flagged():
    """And the narrower rule really is narrower."""
    call_command("seed_policies", verbosity=0)

    decision = evaluate(
        "write_database", {"target": "orders_prod"}, Policy.objects.filter(enabled=True)
    )

    assert decision.verdict == Verdict.FLAGGED
    assert decision.policy_name == "production-writes-reviewed"


@pytest.mark.django_db
def test_seeding_twice_does_not_duplicate_the_hold_rule():
    call_command("seed_policies", verbosity=0)
    call_command("seed_policies", verbosity=0)

    assert Policy.objects.filter(name="customer-table-writes-held").count() == 1
