from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings
import uuid


class User(AbstractUser):
    discord_id     = models.CharField(max_length=64, unique=True, null=True, blank=True)
    discord_username = models.CharField(max_length=100, blank=True)
    credits_left   = models.IntegerField(default=0)
    total_credits  = models.IntegerField(default=0)
    plan           = models.CharField(max_length=32, default="free",
                                      choices=[("free","Free"),("pro","Pro"),("ultra","Ultra")])
    created_at     = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Give free credits on first creation
        if not self.pk:
            self.credits_left  = settings.FREE_CREDITS
            self.total_credits = settings.FREE_CREDITS
        super().save(*args, **kwargs)

    def has_credits(self) -> bool:
        return self.credits_left > 0

    def deduct_credit(self) -> bool:
        if self.credits_left >= settings.CREDITS_PER_MSG:
            self.credits_left -= settings.CREDITS_PER_MSG
            self.save(update_fields=["credits_left"])
            return True
        return False

    def add_credits(self, amount: int):
        self.credits_left  += amount
        self.total_credits += amount
        self.save(update_fields=["credits_left", "total_credits"])

    def __str__(self):
        return self.discord_username or self.email or self.username


class Transaction(models.Model):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name="transactions")
    gateway    = models.CharField(max_length=16, choices=[("razorpay","Razorpay"),("stripe","Stripe")])
    gateway_order_id   = models.CharField(max_length=200, blank=True)
    gateway_payment_id = models.CharField(max_length=200, blank=True)
    amount_inr  = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    amount_usd  = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    credits_purchased = models.IntegerField(default=0)
    status     = models.CharField(max_length=16, default="pending",
                                  choices=[("pending","Pending"),("success","Success"),("failed","Failed")])
    plan       = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} | {self.gateway} | {self.status}"
