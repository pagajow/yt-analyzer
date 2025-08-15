from django.db import models
from django.core.validators import RegexValidator

from utils.utils import safe_div

# Create your models here.


# --- Validators ---
yt_channel_id_validator = RegexValidator(
    regex=r"^UC[0-9A-Za-z_-]{22}$",
    message="Must be a valid YouTube channel ID (starts with 'UC' + 22 chars).",
)

yt_video_id_validator = RegexValidator(
    regex=r"^[0-9A-Za-z_-]{11}$",
    message="Must be a valid YouTube video ID (11 chars).",
)

class TimeStampedModel(models.Model):
    """Abstract base with created/updated timestamps."""
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

class Collection(TimeStampedModel):
    name = models.CharField(max_length=100)
    api_key = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name
    

class Channel(TimeStampedModel):
    """
    Core channel metadata needed for analysis. We keep uploads playlist ID
    (no separate Playlist model for now).
    """
    channel_id = models.CharField(
        max_length=24,
        unique=True,
        validators=[yt_channel_id_validator],
        help_text="YouTube channel ID like 'UCxxxxxxxxxxxxxxxxxxxxxx'.",
    )
    title = models.CharField(max_length=255, blank=True)
    custom_url = models.CharField(max_length=255, blank=True)  # e.g. /@handle or legacy
    subscriber_count = models.PositiveIntegerField(null=True, blank=True)
    hidden_subscriber_count = models.BooleanField(default=False)
    uploads_playlist_id = models.CharField(max_length=64, blank=True)
    
    # housekeeping
    is_active = models.BooleanField(default=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    
    # relationships
    collections = models.ManyToManyField(
        Collection, related_name="channels", blank=True
    )
    
    def __str__(self):
        return f"{self.title or self.channel_id}"
    
    @property
    def handle(self) -> str | None:
        """Best-effort handle from custom_url if present."""
        if self.custom_url and "@" in self.custom_url:
            return self.custom_url.split("@", 1)[-1]
        return None
    
    

class Video(TimeStampedModel):
    """
    Per-video snapshot from YouTube Data API v3.
    We denormalize key metrics for fast filtering and keep raw JSON if needed.
    """
    channel = models.ForeignKey(
        Channel, on_delete=models.CASCADE, related_name="videos"
    )
    video_id = models.CharField(
        max_length=11, unique=True, validators=[yt_video_id_validator]
    )
    title = models.CharField(max_length=255, blank=True)

    # timing
    published_at = models.DateTimeField(null=True, blank=True)
    duration_seconds  = models.FloatField(null=True, blank=True)

    # counters (nullable because some channels hide likes/comments)
    view_count = models.BigIntegerField(null=True, blank=True)
    like_count = models.BigIntegerField(null=True, blank=True)
    comment_count = models.BigIntegerField(null=True, blank=True)

    # quick-access thumbnail URL
    thumbnail_url = models.URLField(blank=True)

    # derived KPIs for filtering/ranking
    views_per_subscriber = models.FloatField(null=True, blank=True)     # views / subscribers
    like_ratio = models.FloatField(null=True, blank=True)               # likes / views
    comment_ratio = models.FloatField(null=True, blank=True)            # comments / views

    # raw API blobs (optional, handy for debugging/experiments)
    raw_snippet = models.JSONField(null=True, blank=True)
    raw_statistics = models.JSONField(null=True, blank=True)
    raw_content_details = models.JSONField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["channel", "-published_at"]),
            models.Index(fields=["-view_count"]),
            models.Index(fields=["views_per_subscriber"]),
            models.Index(fields=["like_ratio"]),
            models.Index(fields=["comment_ratio"]),
        ]

    def __str__(self):
        return f"{self.video_id} - {self.title[:40]}"

    @property
    def url(self) -> str:
        """Convenience URL property."""
        return f"https://www.youtube.com/watch?v={self.video_id}"

    def recompute_kpis(self):
        """Recompute derived ratios safely using current counters + channel subs."""
        subs = None if (self.channel.hidden_subscriber_count) else self.channel.subscriber_count
        self.views_per_subscriber = safe_div(self.view_count, subs)
        self.like_ratio = safe_div(self.like_count, self.view_count)
        self.comment_ratio = safe_div(self.comment_count, self.view_count)