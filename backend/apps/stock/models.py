"""Equipment stock for mentor project rooms. Not review venues, and not frozen with an academic year."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class ProjectRoom(models.Model):
    code = models.CharField(max_length=20, unique=True)
    active = models.BooleanField(default=True)
    retired_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class StockItem(models.Model):
    name = models.CharField(max_length=80, unique=True)
    position = models.PositiveSmallIntegerField()
    active = models.BooleanField(default=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.name


class StockWeek(models.Model):
    """One room and one week-ending date. Numbers stay editable after a signature."""

    room = models.ForeignKey(ProjectRoom, on_delete=models.PROTECT, related_name="weeks")
    ending_on = models.DateField()
    signer_name = models.CharField(max_length=200, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-ending_on", "-id"]
        constraints = [models.UniqueConstraint(fields=["room", "ending_on"], name="stock_week_one_ending")]

    def __str__(self):
        return f"{self.room.code} · {self.ending_on:%d %b %Y}"


class StockLine(models.Model):
    """Typed quantities for one item in one week. Blank is empty, not a stored zero."""

    week = models.ForeignKey(StockWeek, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="lines")
    opening = models.IntegerField(null=True, blank=True)
    received = models.IntegerField(null=True, blank=True)
    issued = models.IntegerField(null=True, blank=True)
    transfer_in = models.IntegerField(null=True, blank=True)
    transfer_out = models.IntegerField(null=True, blank=True)
    damaged = models.IntegerField(null=True, blank=True)
    closing = models.IntegerField(null=True, blank=True)
    physical_count = models.IntegerField(null=True, blank=True)
    remarks = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["item__position", "item_id"]
        constraints = [models.UniqueConstraint(fields=["week", "item"], name="stock_line_one_item")]

    def __str__(self):
        return f"{self.week} · {self.item}"


class Movement(models.Model):
    """An inter-room transfer. The quantity is also added into the weeks that cover its date."""

    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="movements")
    quantity = models.PositiveIntegerField()
    source = models.ForeignKey(ProjectRoom, on_delete=models.PROTECT, related_name="movements_out")
    destination = models.ForeignKey(ProjectRoom, on_delete=models.PROTECT, related_name="movements_in")
    moved_on = models.DateField()
    reason = models.CharField(max_length=500, blank=True)
    condition = models.CharField(max_length=200, blank=True)
    issued_by_name = models.CharField(max_length=200, blank=True)
    received_by_name = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    posted_source_week = models.ForeignKey(
        StockWeek, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    posted_destination_week = models.ForeignKey(
        StockWeek, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    posted_quantity = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-moved_on", "-id"]

    def __str__(self):
        return f"{self.quantity} {self.item} · {self.source} → {self.destination}"
