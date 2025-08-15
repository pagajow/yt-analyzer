# Create your views here.
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy, reverse
from django.views.generic import ListView, CreateView, UpdateView, DetailView, TemplateView, DeleteView
from django.db.models import Count
from django.db import transaction
from django.views.decorators.http import require_POST

from .models import Collection, Channel, Video
from .forms import CollectionForm, CollectionSourcesForm

from utils.utils import parse_date, minutes_to_seconds
import hashlib
from redis.exceptions import ConnectionError
from .tasks import enqueue_job, job_add_channels, job_sync_all, job_sync_single


# --- Views ---
class CollectionVideosView(ListView):
    """List of all collection's videos."""
    model = Video
    template_name = "analizer/collection_videos.html"
    context_object_name = "videos"
    paginate_by = 100  # use a positive number; 0 disables pagination

    # Whitelist mapping: URL value -> Django order_by field
    ORDER_MAP = {
        "-published_at": "-published_at",   # default: newest first
        "published_at": "published_at",
        "-view_count": "-view_count",
        "view_count": "view_count",
        "-views_per_subscriber": "-views_per_subscriber",
        "views_per_subscriber": "views_per_subscriber",
        "-like_ratio": "-like_ratio",
        "like_ratio": "like_ratio",
    }

    def get_collection(self) -> Collection:
        return get_object_or_404(Collection, pk=self.kwargs["pk"])

    def get_queryset(self):
        collection = self.get_collection()
        qs = (
            Video.objects
            .filter(channel__collections=collection)
            .select_related("channel")
        )

        # --- filters from URL ---
        start_str = self.request.GET.get("startdate")
        stop_str = self.request.GET.get("stopdate")
        min_dur_str = self.request.GET.get("min_duration")
        max_dur_str = self.request.GET.get("max_duration")

        if start_str:
            parsed = parse_date(start_str)  # assumed to return (start_dt, end_dt)
            if parsed:
                start_dt, _ = parsed
                qs = qs.filter(published_at__gte=start_dt)

        if stop_str:
            parsed = parse_date(stop_str)
            if parsed:
                _, stop_dt = parsed
                qs = qs.filter(published_at__lte=stop_dt)

        min_sec = minutes_to_seconds(min_dur_str)
        max_sec = minutes_to_seconds(max_dur_str)
        if min_sec is not None:
            qs = qs.filter(duration_seconds__gte=min_sec)
        if max_sec is not None:
            qs = qs.filter(duration_seconds__lte=max_sec)

        # --- ordering from URL (validated via ORDER_MAP) ---
        order_param = self.request.GET.get("order", "-published_at")
        order_by = self.ORDER_MAP.get(order_param, "-published_at")
        qs = qs.order_by(order_by)

        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        collection = self.get_collection()
        ctx["collection"] = collection
        ctx["filters"] = {
            "startdate": self.request.GET.get("startdate", ""),
            "stopdate": self.request.GET.get("stopdate", ""),
            "min_duration": self.request.GET.get("min_duration", ""),
            "max_duration": self.request.GET.get("max_duration", ""),
            "order": self.request.GET.get("order", "-published_at"),
        }
        # Keep current filters in pagination links
        qs_params = self.request.GET.copy()
        qs_params.pop("page", None)
        ctx["querystring"] = qs_params.urlencode()
        return ctx

class CollectionsListView(ListView):
    """HOME: list of all collections."""
    model = Collection
    template_name = "analizer/collections_list.html"
    context_object_name = "collections"
    
    def get_queryset(self):
        return (
            Collection.objects
            .annotate(
                channel_count=Count("channels", distinct=True),
                video_count=Count("channels__videos", distinct=True)  # ✅ corrected relation name
            )
        )


class CollectionCreateView(CreateView):
    """Create a new collection."""
    model = Collection
    form_class = CollectionForm
    template_name = "analizer/collection_form.html"
    success_url = reverse_lazy("analizer:collections_list")
    


class CollectionUpdateView(UpdateView):
    """Edit an existing collection."""
    model = Collection
    form_class = CollectionForm
    template_name = "analizer/collection_form.html"

    def get_success_url(self):
        collection = self.get_object()
        return reverse_lazy("analizer:collection_detail", kwargs={"pk": collection.pk})


class CollectionDetailView(DetailView):
    """Collection detail with tabs (Overview + Add Channels)."""
    model = Collection
    template_name = "analizer/collection_detail.html"
    context_object_name = "collection"

    def get_context_data(self, **kwargs):
        collection = self.get_object()
        ctx = super().get_context_data(**kwargs)
        # Channels in this collection
        ctx["channels"] = (
            Channel.objects.filter(collections=collection)
            .order_by("-subscriber_count", "title")
            .prefetch_related("collections")
        )
        # Simple aggregate counts
        ctx["videos_count"] = Video.objects.filter(channel__collections=collection).count()
        return ctx


class CollectionAddView(TemplateView):
    template_name = "analizer/collection_add_channels.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        collection = get_object_or_404(Collection, pk=self.kwargs["pk"])
        ctx["collection"] = collection
        ctx["form"] = CollectionSourcesForm()  # empty form for rendering
        return ctx
    
class CollectionDeleteView(DeleteView):
    model = Collection
    template_name = "analizer/collection_delete_confirm.html"
    context_object_name = "collection"
    success_url = reverse_lazy("analizer:collections_list")

    def delete(self, request, *args, **kwargs):
        self.object = self.get_object()
        with transaction.atomic():
            channels = Channel.objects.filter(collections=self.object).distinct()
            for channel in channels:
                # If the channel belongs only to this collection, delete it
                if channel.collections.count() == 1:
                    channel.delete()
                else:
                    # Otherwise, just remove it from this collection
                    self.object.channels.remove(channel)
            self.object.delete()

        messages.success(request, f"Collection '{self.object.name}' deleted.")
        return super().delete(request, *args, **kwargs)    
    
    
class CollectionRemoveChannelView(DeleteView):
    template_name = "analizer/channel_remove_confirm.html"
    context_object_name = "channel"
    model = Channel  # We remove *from the collection*, not the whole model immediately

    def get_success_url(self):
        return reverse_lazy("analizer:collection_detail", kwargs={"pk": self.kwargs["collection_pk"]})

    def get_object(self, queryset=None):
        self.collection = get_object_or_404(Collection, pk=self.kwargs["collection_pk"])
        return get_object_or_404(Channel, pk=self.kwargs["pk"], collections=self.collection)

    def delete(self, request, *args, **kwargs):
        channel = self.get_object()
        with transaction.atomic():
            self.collection.channels.remove(channel)
            # If the channel does not belong to any collection, delete it
            if channel.collections.count() == 0:
                channel.delete()

        messages.success(request, f"Channel '{channel.title}' removed from collection.")
        return super().delete(request, *args, **kwargs)
    

# --- Actions (POST) ---
@require_POST
def collection_add_channels(request, pk: int):
    collection = get_object_or_404(Collection, pk=pk)

    form = CollectionSourcesForm(request.POST)
    if not form.is_valid():
        return render(request, "analizer/collection_add_channels.html",
                      {"form": form, "collection": collection}, status=400)

    lines = [ln.strip() for ln in form.cleaned_data["raw_inputs"].splitlines() if ln.strip()]
    update_existing = form.cleaned_data["update_existing"]
    key = f"{collection.id}-{update_existing}-{hashlib.md5('|'.join(lines).encode()).hexdigest()}"

    try:
        job = enqueue_job(job_add_channels, f"yt_add-{key}", collection.id, lines, update_existing)
    except ConnectionError:
        messages.error(request, "No connection to Redis queue. Start Redis and try again.")
        return redirect("analizer:collection_detail", pk=pk)

    if job:
        messages.info(request, "Adding channels started in the background.")
    else:
        messages.warning(request, "Such a task is already in progress.")

    return redirect("analizer:collection_detail", pk=pk)

@require_POST
def collection_sync_all(request, pk: int):
    collection = get_object_or_404(Collection, pk=pk)
    key = f"{collection.id}"
    try:
        job = enqueue_job(job_sync_all, f"yt_all-{key}", collection.id)
    except ConnectionError:
        messages.error(request, "No connection to Redis queue. Start Redis and try again.")
        return redirect("analizer:collection_detail", pk=pk)

    if job:
        messages.info(request, "Full synchronization started in the background.")
    else:
        messages.warning(request, "Synchronization of this collection is already in progress.")
    return redirect("analizer:collection_detail", pk=pk)

@require_POST
def collection_sync_single(request, pk: int, channel_id: int):
    collection = get_object_or_404(Collection, pk=pk)
    
    key = f"{collection.id}-{channel_id}"
    try:
        job = enqueue_job(job_sync_single, f"yt_one-{key}", collection.id, channel_id)
    except ConnectionError:
        messages.error(request, "No connection to Redis queue. Start Redis and try again.")
        return redirect("analizer:collection_detail", pk=pk)

    if job:
        messages.info(request, "Channel synchronization started in the background.")
    else:
        messages.warning(request, "Synchronization of this channel is already in progress.")
    return redirect("analizer:collection_detail", pk=pk)

