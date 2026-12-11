"""The seed command runs on every deploy, so it has to be safe to re-run."""

import pytest
from django.core.management import call_command

from governance.models import Policy, Severity


@pytest.mark.django_db
def test_seed_creates_the_four_policies():
    call_command("seed_policies", verbosity=0)

    assert Policy.objects.count() == 4
    assert set(Policy.objects.values_list("severity", flat=True)) == {
        Severity.BLOCK,
        Severity.FLAG,
        Severity.LOG,
    }


@pytest.mark.django_db
def test_seed_is_idempotent():
    """build.sh runs this on every deploy; a second run must not duplicate."""
    call_command("seed_policies", verbosity=0)
    call_command("seed_policies", verbosity=0)

    assert Policy.objects.count() == 4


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
