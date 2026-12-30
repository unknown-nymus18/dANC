import secrets
from datetime import timedelta
from hashlib import sha256

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from antenatal.phones import is_phone, standard_phone


class User(AbstractUser):
    """A login. Clinical staff logins point to their health_worker record."""

    health_worker = models.OneToOneField(
        "antenatal.HealthWorker", on_delete=models.PROTECT, null=True, blank=True, related_name="user"
    )
    telephone = models.CharField(
        max_length=30, unique=True, null=True, blank=True, help_text="They can log in with it in place of the username"
    )

    class Meta(AbstractUser.Meta):
        permissions = [("manage_staff", "Can add and remove staff")]

    def __str__(self):
        return self.first_name if self.health_worker_id and self.first_name else self.username

    def clean(self):
        super().clean()
        self.telephone = standard_phone(self.telephone or "") or None
        if self.telephone and not is_phone(self.telephone):
            raise ValidationError({"telephone": "Give a phone number, such as 0200111222."})


class AuditEntry(models.Model):
    """Who changed which record, when, and from what to what. Written by accounts/audit.py, never edited."""

    class Action(models.TextChoices):
        ADD = "add"
        CHANGE = "change"
        DELETE = "delete"
        CONFIRM = "confirm", "saved in spite of a caution"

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


class AccessEntry(models.Model):
    """Who on the staff saw whose record, and when. Written by accounts/access.py, never edited."""

    class How(models.TextChoices):
        LIST = "list", "seen in a list"
        OPEN = "open", "opened"
        REASON = "reason", "opened from another facility"

    at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    # Not enforced by the database, so that the entry stays when a mother is deleted
    mother = models.ForeignKey("antenatal.Mother", models.DO_NOTHING, null=True, db_constraint=False, related_name="+")
    how = models.CharField(max_length=10, choices=How)
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-pk"]
        verbose_name_plural = "access entries"
        indexes = [models.Index(fields=["user", "mother", "at"], name="access_user_mother_idx")]

    def __str__(self):
        return f"{self.user} {self.get_how_display()}: mother {self.mother_id}"


class TextedCode(models.Model):
    """The latest code texted to someone. Only a hash is kept, and a new code replaces the old one. Not a table."""

    MAX_WRONG_TRIES = 5
    NEXT_AFTER = timedelta(minutes=1)

    telephone = models.CharField(max_length=30, help_text="The number it was sent to. Useless once theirs changes")
    code_hash = models.CharField(max_length=64)
    created = models.DateTimeField()
    wrong_tries = models.PositiveSmallIntegerField(default=0)

    class Meta:
        abstract = True

    @staticmethod
    def seconds():
        return settings.CODE_SECONDS

    @classmethod
    def hash(cls, telephone, code):
        return salted_hmac(f"accounts.{cls.__name__}", f"{telephone}:{code}", algorithm="sha256").hexdigest()

    @classmethod
    def new_for(cls, telephone, **owner):
        """A new code for someone, or None when theirs was texted just now. Then a second text would only cost money,
        and let a stranger spoil the code that its owner is typing."""
        last = cls.objects.filter(telephone=telephone, **owner).first()
        if last and last.wrong_tries < cls.MAX_WRONG_TRIES and timezone.now() < last.created + cls.NEXT_AFTER:
            return None
        code = f"{secrets.randbelow(1_000_000):06}"
        new = {"telephone": telephone, "code_hash": cls.hash(telephone, code), "created": timezone.now(), "wrong_tries": 0}
        cls.objects.update_or_create(**owner, defaults=new)
        return code

    def accepts(self, code):
        """Check a code, and count it when it is wrong."""
        if self.wrong_tries >= self.MAX_WRONG_TRIES:
            return False
        if timezone.now() >= self.created + timedelta(seconds=self.seconds()):
            return False
        if constant_time_compare(self.code_hash, self.hash(self.telephone, code)):
            return True
        self.wrong_tries += 1
        self.save(update_fields=["wrong_tries"])
        return False


class LoginCode(TextedCode):
    """Lets a mother log in."""

    mother = models.OneToOneField("antenatal.Mother", models.CASCADE, related_name="login_code")


class StaffCode(TextedCode):
    """Lets someone on the staff choose a password."""

    user = models.OneToOneField(User, models.CASCADE, related_name="login_code")

    @staticmethod
    def seconds():
        return settings.STAFF_CODE_SECONDS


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
