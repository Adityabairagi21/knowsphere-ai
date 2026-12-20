from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models

from rag.config import RagConfig

# The settings that each user can change. Everything else is set in .env.
USER_SETTINGS = ("llm_model", "temperature", "top_k", "threshold", "chunk_strategy", "chunk_size", "chunk_overlap",
                 "hybrid", "query_rewrite", "query_expansion", "mmr", "compression", "verify_answers")


class EmailUserManager(UserManager):
    def get_by_natural_key(self, email):
        return self.get(email__iexact=email)


class User(AbstractUser):
    """People sign in with their email address. The username is the name shown on screen."""

    username = models.CharField("name", max_length=80)
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Only the values that differ from the defaults in .env
    rag_settings = models.JSONField(default=dict, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]
    objects = EmailUserManager()

    def rag_config(self):
        """The default settings with this user's changes."""
        config = RagConfig.from_env()
        try:
            return config.with_(**{k: v for k, v in self.rag_settings.items() if k in USER_SETTINGS})
        except (ValueError, TypeError):
            return config
