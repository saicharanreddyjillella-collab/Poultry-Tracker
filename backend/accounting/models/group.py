from django.db import models

from ..validators import known_business


class AccountGroup(models.Model):
    """A group in the chart of accounts, as in Tally: ledgers sit under groups, groups sit inside groups.
    Nature and the two flags come from the primary group at the top and are copied down to sub-groups.
    Built-in groups are `reserved`: they can't be renamed, moved or deleted. A blank business means the
    group is shared by every business."""
    NATURE = [('ASSET', 'Asset'), ('LIABILITY', 'Liability'), ('INCOME', 'Income'), ('EXPENSE', 'Expense')]

    code = models.CharField(max_length=24, blank=True, help_text='Set for built-in groups')
    name = models.CharField(max_length=80)
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='children')
    nature = models.CharField(max_length=9, choices=NATURE)
    # Income / expense that counts above the gross-profit line (sales, purchases, direct costs).
    affects_gross_profit = models.BooleanField(default=False)
    # Charges that net to nothing for the business: shown in profit per cost centre only.
    nets_to_zero = models.BooleanField(default=False)
    business = models.CharField(max_length=20, blank=True, default='', validators=[known_business])
    reserved = models.BooleanField(default=False)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['code'], condition=~models.Q(code=''),
                                               name='one_group_per_code')]

    def __str__(self):
        return self.name

    def path(self):
        names, g = [], self
        while g is not None:
            names.append(g.name)
            g = g.parent
        return ' › '.join(reversed(names))

    def root(self):
        g = self
        while g.parent_id:
            g = g.parent
        return g

    def descendants(self):
        out, todo = [], [self]
        while todo:
            kids = list(AccountGroup.objects.filter(parent__in=todo))
            out += kids
            todo = kids
        return out
