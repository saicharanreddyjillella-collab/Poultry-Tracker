from decimal import Decimal
from django.contrib.auth.models import User
from django.db import models
from accounting.validators import known_business
from .item import Item


class StockCount(models.Model):
    """A physical count (C11): what was counted against what the books said. Each difference
    moves stock (a loss out as shrinkage, a gain in) valued at the item's average cost."""
    business = models.CharField(max_length=20, validators=[known_business])
    date = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"Stock count {self.date}"

    @property
    def difference_value(self):
        return sum((l.value for l in self.lines.all()), Decimal('0'))


class StockCountLine(models.Model):
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='count_lines')
    book_qty = models.DecimalField(max_digits=14, decimal_places=3)
    counted_qty = models.DecimalField(max_digits=14, decimal_places=3)
    avg_cost = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal('0'))
    value = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'),
                                help_text="Difference × average cost; negative = stock lost")

    @property
    def difference(self):
        return self.counted_qty - self.book_qty

    @property
    def business(self):
        return self.count.business
