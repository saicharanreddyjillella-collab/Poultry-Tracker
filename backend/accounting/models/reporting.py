from django.db import models

from ..validators import known_business


class ReportLine(models.Model):
    """One line of a business's cost-centre statement ("Feed", "Labour", "Other income"), in the order shown.

    `role` marks the lines the statement itself needs: the catch-all on each side, the line for shared
    costs split onto a centre, and the main income line (what break-even is worked out against)."""
    COST, INCOME = 'COST', 'INCOME'
    SIDES = [(COST, 'Cost'), (INCOME, 'Income')]
    OTHER, SHARED, MAIN = 'other', 'shared', 'main'
    ROLES = [('', '—'), (OTHER, 'Everything else'), (SHARED, 'Shared costs'), (MAIN, 'Main income')]

    business = models.CharField(max_length=20, validators=[known_business])
    key = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    side = models.CharField(max_length=6, choices=SIDES)
    sort = models.PositiveIntegerField(default=0)
    role = models.CharField(max_length=6, choices=ROLES, blank=True, default='')

    class Meta:
        ordering = ['business', 'side', 'sort', 'id']
        constraints = [
            models.UniqueConstraint(fields=['business', 'key'], name='one_report_line_per_key'),
            models.UniqueConstraint(fields=['business', 'side', 'role'], condition=~models.Q(role=''),
                                    name='one_report_line_per_role'),
        ]

    def __str__(self):
        return f"{self.business}: {self.name}"


class ReportLineAssignment(models.Model):
    """Puts a ledger, or a whole group of ledgers, on a report line. Kept per business: a shared ledger
    (electricity) can sit on different lines in different businesses."""
    business = models.CharField(max_length=20, validators=[known_business])
    line = models.ForeignKey(ReportLine, on_delete=models.CASCADE, related_name='assignments')
    account = models.ForeignKey('accounting.Account', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    group = models.ForeignKey('accounting.AccountGroup', on_delete=models.CASCADE, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=models.Q(account__isnull=False, group__isnull=True)
                                   | models.Q(account__isnull=True, group__isnull=False), name='report_line_ledger_or_group'),
            models.UniqueConstraint(fields=['business', 'account'], condition=models.Q(account__isnull=False),
                                    name='one_report_line_per_ledger'),
            models.UniqueConstraint(fields=['business', 'group'], condition=models.Q(group__isnull=False),
                                    name='one_report_line_per_group'),
        ]

    def __str__(self):
        return f"{self.account or self.group} → {self.line.name}"
