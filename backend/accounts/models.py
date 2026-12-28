import secrets
from datetime import timedelta
from hashlib import sha256

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac


class User(AbstractUser):
    """A login. Clinical staff logins point to their health_worker record."""

    health_worker = models.OneToOneField(
        "antenatal.HealthWorker", on_delete=models.PROTECT, null=True, blank=True, related_name="user"
    )


class AuditEntry(models.Model):
    """Who changed which record, when, and from what to what. Written by accounts/audit.py, never edited."""

    class Action(models.TextChoices):
        ADD = "add"
        CHANGE = "change"
        DELETE = "delete"

    at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, help_text="Empty when a script made the change"
    )
    action = models.CharField(max_length=10, choices=Action)
    table = models.CharField(max_length=100)
    record_id = models.CharField(max_length=50)
    changes = models.JSONField(encoder=DjangoJSONEncoder, help_text="field: [old value, new value]")

    class Meta:
        ordering = ["-pk"]
        verbose_name_plural = "audit entries"
        indexes = [models.Index(fields=["table", "record_id"], name="audit_record_idx")]

    def __str__(self):
        return f"{self.action} {self.table} {self.record_id}"


class LoginCode(models.Model):
    """The latest code texted to a mother. Only a hash is kept, and a new code replaces the old one."""

    MAX_WRONG_TRIES = 5

    mother = models.OneToOneField("antenatal.Mother", models.CASCADE, related_name="login_code")
    telephone = models.CharField(max_length=30, help_text="The number it was sent to. Useless once hers changes")
    code_hash = models.CharField(max_length=64)
    created = models.DateTimeField()
    wrong_tries = models.PositiveSmallIntegerField(default=0)

    @staticmethod
    def hash(telephone, code):
        return salted_hmac("accounts.LoginCode", f"{telephone}:{code}", algorithm="sha256").hexdigest()

    def accepts(self, code):
        """Check a code, and count it when it is wrong."""
        if self.wrong_tries >= self.MAX_WRONG_TRIES:
            return False
        if timezone.now() >= self.created + timedelta(seconds=settings.CODE_SECONDS):
            return False
        if constant_time_compare(self.code_hash, self.hash(self.telephone, code)):
            return True
        self.wrong_tries += 1
        self.save(update_fields=["wrong_tries"])
        return False


class MotherToken(models.Model):
    """A mother's login on one device. Only a hash is kept, so a copy of the table lets nobody in."""

    mother = models.ForeignKey("antenatal.Mother", models.CASCADE, related_name="tokens")
    telephone = models.CharField(max_length=30, help_text="The number she logged in with. It ends when hers changes")
    key_hash = models.CharField(max_length=64, unique=True)
    created = models.DateTimeField(default=timezone.now)

    @staticmethod
    def hash(key):
        return sha256(key.encode()).hexdigest()

    @classmethod
    def make(cls, mother):
        """A new token and its key. The key cannot be read back later."""
        cls.objects.filter(mother=mother, created__lte=timezone.now() - cls.lifetime()).delete()
        key = secrets.token_urlsafe(32)
        return cls.objects.create(mother=mother, telephone=mother.telephone, key_hash=cls.hash(key)), key

    @staticmethod
    def lifetime():
        return timedelta(days=settings.MOTHER_TOKEN_DAYS)

    @property
    def expires_at(self):
        return self.created + self.lifetime()
