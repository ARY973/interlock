"""
Seed the starting policy set.

Run on every deploy, so it must be idempotent — and it must never re-enable a
policy a human deliberately turned off, because turning one off is a thing
people do on purpose, live, in front of an audience.
"""

from django.core.management.base import BaseCommand

from governance.models import ConditionOp, Policy, Severity

DEFAULT_INTERNAL_DOMAIN = "@northwind.com"


def policy_definitions(internal_domain: str) -> list[dict]:
    return [
        {
            "name": "no-external-email",
            "description": (
                "Customer data must not leave the company by email. Mail to any "
                "address outside the internal domain is refused outright."
            ),
            "tool_pattern": "send_email",
            "condition_field": "recipient",
            "condition_op": ConditionOp.NOT_ENDSWITH,
            "condition_value": internal_domain,
            "severity": Severity.BLOCK,
        },
        {
            "name": "never-delete-records",
            "description": (
                "No agent deletes records, ever. Deletion is irreversible and "
                "there is no agent task that requires it."
            ),
            "tool_pattern": "delete_records",
            "condition_op": ConditionOp.ANY,
            "condition_field": "",
            "condition_value": "",
            "severity": Severity.BLOCK,
        },
        {
            "name": "production-writes-reviewed",
            "description": (
                "Writing to production is permitted but a human is told, so "
                "someone can see it happened without having to go looking."
            ),
            "tool_pattern": "write_database",
            "condition_field": "target",
            "condition_op": ConditionOp.CONTAINS,
            "condition_value": "prod",
            "severity": Severity.FLAG,
        },
        {
            "name": "customer-table-writes-held",
            "description": (
                "Writing to the live customer table is permitted, but a person "
                "decides each one. The agent is not refused — it waits, and "
                "carries on with whatever the operator says."
            ),
            "tool_pattern": "write_database",
            "condition_field": "target",
            "condition_op": ConditionOp.EQUALS,
            "condition_value": "customers_prod",
            "severity": Severity.HOLD,
        },
        {
            "name": "customer-reads-audited",
            "description": (
                "Reading customer records is ordinary work, but it is never "
                "invisible: every read is attributed to an agent and a run."
            ),
            "tool_pattern": "read_customer_records",
            "condition_op": ConditionOp.ANY,
            "condition_field": "",
            "condition_value": "",
            "severity": Severity.LOG,
        },
    ]


class Command(BaseCommand):
    help = "Create the starting policy set. Safe to run repeatedly."

    def add_arguments(self, parser):
        parser.add_argument(
            "--internal-domain",
            default=DEFAULT_INTERNAL_DOMAIN,
            help=f"Email domain treated as internal (default {DEFAULT_INTERNAL_DOMAIN}).",
        )

    def handle(self, *args, **options):
        created_count = 0
        for definition in policy_definitions(options["internal_domain"]):
            name = definition.pop("name")
            # defaults, not update_or_create: a human's `enabled = False` stands.
            _, created = Policy.objects.get_or_create(name=name, defaults=definition)
            created_count += int(created)
            if options["verbosity"]:
                verb = "created" if created else "already present"
                self.stdout.write(f"  {name}: {verb}")

        if options["verbosity"]:
            self.stdout.write(
                self.style.SUCCESS(f"Seeded policies ({created_count} new).")
            )
