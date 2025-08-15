from django.contrib import admin
from django.utils.html import format_html
from .models import Collection, Channel, Video


class VideoInline(admin.TabularInline):
    """Quick peek of latest videos on channel page."""
    model = Video
    fields = ("title", "published_at", "view_count", "like_ratio", "comment_ratio")
    extra = 0
    ordering = ("-published_at",)
    readonly_fields = fields


@admin.action(description="Recompute KPIs for selected videos")
def recompute_videos_kpis(modeladmin, request, queryset):
    for v in queryset.select_related("channel"):
        v.recompute_kpis()
        v.save(update_fields=["views_per_subscriber", "like_ratio", "comment_ratio", "updated_at"])


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "description_short", "created_at", "updated_at")
    search_fields = ("name", "description")
    ordering = ("name",)
    list_per_page = 25

    @admin.display(description="Description")
    def description_short(self, obj):
        if not obj.description:
            return ""
        return (obj.description[:60] + "…") if len(obj.description) > 60 else obj.description


@admin.register(Channel)
class ChannelAdmin(admin.ModelAdmin):
    list_display = ("title_or_id", "channel_id", "subscriber_count", "is_active", "last_synced_at", "collections_count")
    search_fields = ("title", "channel_id", "custom_url")
    list_filter = ("is_active", "collections")
    ordering = ("-subscriber_count",)
    readonly_fields = ("handle_preview",)
    filter_horizontal = ("collections",)
    inlines = [VideoInline]
    list_per_page = 25

    @admin.display(description="Title")
    def title_or_id(self, obj):
        return obj.title or obj.channel_id

    @admin.display(description="Handle")
    def handle_preview(self, obj):
        return f"@{obj.handle}" if obj.handle else "-"

    @admin.display(description="Collections")
    def collections_count(self, obj):
        return obj.collections.count()


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("thumb", "title", "channel", "published_at", "view_count", "like_ratio_fmt",
                    "comment_ratio_fmt", "views_per_subscriber_fmt", "open_on_youtube")
    search_fields = ("title", "video_id", "channel__title", "channel__channel_id")
    list_filter = ("channel",)
    date_hierarchy = "published_at"
    ordering = ("-published_at",)
    actions = [recompute_videos_kpis]
    readonly_fields = ("preview_url",)
    list_per_page = 50

    @admin.display(description="Like ratio")
    def like_ratio_fmt(self, obj):
        return "-" if obj.like_ratio is None else f"{obj.like_ratio*100:.1f}%"

    @admin.display(description="Comment ratio")
    def comment_ratio_fmt(self, obj):
        return "-" if obj.comment_ratio is None else f"{obj.comment_ratio*100:.2f}%"

    @admin.display(description="Views/Sub")
    def views_per_subscriber_fmt(self, obj):
        return "-" if obj.views_per_subscriber is None else f"{obj.views_per_subscriber:.3f}"

    @admin.display(description="YouTube")
    def open_on_youtube(self, obj):
        return format_html('<a href="{}" target="_blank">Open</a>', obj.url)

    @admin.display(description="Thumbnail")
    def thumb(self, obj):
        if not obj.thumbnail_url:
            return "-"
        return format_html('<img src="{}" style="height:32px;width:auto;border-radius:2px;" />', obj.thumbnail_url)

    @admin.display(description="Video URL")
    def preview_url(self, obj):
        return obj.url
