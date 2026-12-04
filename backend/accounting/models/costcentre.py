from django.db import models
from ..validators import known_business


class CostCentre(models.Model):
    """Something money is tracked against beyond the chart of accounts — a flock, a shed, a batch,
    a vehicle (C12). Any voucher line may carry one; the cost-centre report gives profit per centre.
    An app links its own record through source_module/source_ref (e.g. 'layer.flock', '12')."""
    KIND = [('FLOCK', 'Flock'), ('SHED', 'Shed'), ('BATCH', 'Batch'), ('VEHICLE', 'Vehicle'), ('OTHER', 'Other')]

    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=8, choices=KIND, default='OTHER')
    business = models.CharField(max_length=20, validators=[known_business])
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='children')
    source_module = models.CharField(max_length=40, blank=True)
    source_ref = models.CharField(max_length=40, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['business', 'name']
        constraints = [models.UniqueConstraint(fields=['source_module', 'source_ref'],
                                               condition=~models.Q(source_module=''), name='one_centre_per_record')]

    def __str__(self):
        return self.name

    @classmethod
    def for_record(cls, *, source_module, source_ref, name, kind, business):
        """The centre an app record has, made the first time it's asked for (name kept current)."""
        known_business(business)
        c, made = cls.objects.get_or_create(source_module=source_module, source_ref=str(source_ref),
                                            defaults={'name': name, 'kind': kind, 'business': business})
        if not made and c.name != name:
            c.name = name
            c.save(update_fields=['name'])
        return c
