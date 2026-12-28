from django.db import models


class BaseModel(models.Model):
    """Stores unknown text as NULL, never as an empty string (the book uses a dash)."""

    class Meta:
        abstract = True

    def blank_text_to_null(self):
        for field in self._meta.concrete_fields:
            if field.null and getattr(self, field.attname) == "":
                setattr(self, field.attname, None)

    def clean_fields(self, exclude=None):
        self.blank_text_to_null()
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        self.blank_text_to_null()
        super().save(*args, **kwargs)
