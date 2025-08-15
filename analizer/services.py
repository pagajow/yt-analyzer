# analizer/services.py
# All code/comments in English.

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone as dj_tz
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .models import Collection, Channel, Video
from utils.utils import safe_div  # your validated version

# -----------------------------------------------------------------------------
# Data contracts (simple, model-agnostic)
# -----------------------------------------------------------------------------

@dataclass
class ResolvedItem:
    """Result of trying to resolve an input line to a channel_id."""
    raw: str
    channel_id: Optional[str]
    error: Optional[str] = None

@dataclass
class ChannelCore:
    """Minimal channel core needed by models."""
    channel_id: str
    title: Optional[str]
    custom_url: Optional[str]
    subscriber_count: Optional[int]   # None when hidden
    hidden_subscriber_count: bool
    uploads_playlist_id: Optional[str]

@dataclass
class VideoMeta:
    """Per-video metadata normalized for model upsert."""
    video_id: str
    title: Optional[str]
    published_at_iso: Optional[str]    # RFC3339 from API
    duration_seconds: Optional[int]    # single source of truth for duration
    view_count: Optional[int]
    like_count: Optional[int]
    comment_count: Optional[int]
    thumbnail_url: Optional[str]
    raw_snippet: Dict[str, Any] | None
    raw_statistics: Dict[str, Any] | None
    raw_content_details: Dict[str, Any] | None

@dataclass
class SyncSummary:
    """Batch summary for UI messages."""
    added: int = 0
    updated: int = 0
    failed: int = 0
    details: List[Tuple[str, str]] = None  # list of (channel_id or raw, "ok/updated/failed: reason")


# -----------------------------------------------------------------------------
# Helpers (pure)
# -----------------------------------------------------------------------------

def iso8601_duration_to_seconds(s: Optional[str]) -> Optional[int]:
    """Parse ISO-8601 duration (e.g., PT1H2M3S or P2DT3H4M) to seconds."""
    if not s:
        return None
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s) \
        or re.fullmatch(r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s)
    if not m:
        return None
    g = [int(x or 0) for x in m.groups()]
    if len(g) == 3:  # PT H M S
        h, mi, se = g; d = 0
    else:            # P D T H M S
        d, h, mi, se = g
    return d * 86400 + h * 3600 + mi * 60 + se

def _parse_published_at_iso(s: Optional[str]) -> Optional[datetime]:
    """Convert YouTube RFC3339 (e.g., '2024-01-01T12:34:56Z') to aware datetime."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


# -----------------------------------------------------------------------------
# Low-level YouTube API calls (stateless; no DB access)
# -----------------------------------------------------------------------------

def build_yt_client(api_key: str):
    """Create a YouTube Data API v3 client for a given API key."""
    return build("youtube", "v3", developerKey=api_key)

def resolve_channel_id(yt, text: str, *, use_html_fallback: bool = True) -> Optional[str]:
    """
    Resolve various inputs to a channel_id (UC...):
    - direct UC id
    - /channel/UC... URL
    - @handle (standalone or in URL) via channels.list(forHandle=...)
    - optional HTML fallback (best-effort)
    """
    t = text.strip()

    # UC directly
    if re.fullmatch(r"UC[0-9A-Za-z_-]{22}", t):
        return t

    # /channel/UC... in URL
    m = re.search(r"/channel/(UC[0-9A-Za-z_-]{22})", t)
    if m:
        return m.group(1)

    # @handle (raw or URL form)
    mh = re.search(r"/@([A-Za-z0-9._-]+)", t)
    handle = f"@{mh.group(1)}" if mh else (t if t.startswith("@") else f"@{t}")
    try:
        resp = yt.channels().list(part="id", forHandle=handle).execute()
        items = resp.get("items", [])
        if items:
            return items[0]["id"]
    except HttpError:
        pass

    if use_html_fallback:
        try:
            r = requests.get(t, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            mm = re.search(r'"channelId":"(UC[0-9A-Za-z_-]{22})"', r.text)
            if mm:
                return mm.group(1)
        except Exception:
            pass

    return None

def fetch_channel_core(yt, channel_id: str) -> Optional[ChannelCore]:
    """Get snippet, statistics, and contentDetails for a channel."""
    resp = yt.channels().list(
        part="snippet,statistics,contentDetails",
        id=channel_id,
        maxResults=1,
    ).execute()
    items = resp.get("items") or []
    it = items[0] if items else None
    if not it:
        return None

    st = it.get("statistics") or {}
    subs_hidden = bool(st.get("hiddenSubscriberCount"))
    subs_val = None if subs_hidden else int(st.get("subscriberCount", 0))

    try:
        uploads = it["contentDetails"]["relatedPlaylists"]["uploads"]
    except Exception:
        uploads = None

    sn = it.get("snippet") or {}
    return ChannelCore(
        channel_id=it["id"],
        title=sn.get("title"),
        custom_url=sn.get("customUrl"),
        subscriber_count=subs_val,
        hidden_subscriber_count=subs_hidden,
        uploads_playlist_id=uploads,
    )

def list_upload_video_ids(yt, uploads_playlist_id: str) -> List[str]:
    """Return all video IDs from an uploads playlist."""
    ids: List[str] = []
    page: Optional[str] = None
    while True:
        resp = yt.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_playlist_id,
            maxResults=50,
            pageToken=page,
        ).execute()
        ids.extend([it["contentDetails"]["videoId"] for it in resp.get("items", [])])
        page = resp.get("nextPageToken")
        if not page:
            break
        time.sleep(0.05)  # gentle throttle
    return ids

def fetch_videos_meta(yt, video_ids: List[str]) -> Dict[str, VideoMeta]:
    """Batch-fetch videos().list and normalize to VideoMeta."""
    out: Dict[str, VideoMeta] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        resp = yt.videos().list(
            part="snippet,statistics,contentDetails",
            id=",".join(batch),
            maxResults=50,
        ).execute()
        for v in resp.get("items", []):
            sn = (v.get("snippet") or {})
            st = (v.get("statistics") or {})
            cd = (v.get("contentDetails") or {})
            thumbs = sn.get("thumbnails") or {}
            thumb = (thumbs.get("maxres") or thumbs.get("standard") or thumbs.get("high")
                     or thumbs.get("medium") or thumbs.get("default") or {}).get("url")

            out[v["id"]] = VideoMeta(
                video_id=v["id"],
                title=sn.get("title"),
                published_at_iso=sn.get("publishedAt"),
                duration_seconds=iso8601_duration_to_seconds(cd.get("duration")),
                view_count=int(st["viewCount"]) if "viewCount" in st else None,
                like_count=int(st["likeCount"]) if "likeCount" in st else None,
                comment_count=int(st["commentCount"]) if "commentCount" in st else None,
                thumbnail_url=thumb,
                raw_snippet=sn,
                raw_statistics=st,
                raw_content_details=cd,
            )
        time.sleep(0.05)  # gentle throttle
    return out


# -----------------------------------------------------------------------------
# Resolve & batch helpers (stateless, returns data; no DB)
# -----------------------------------------------------------------------------

def resolve_lines_to_channel_ids(collection: Collection, lines: Iterable[str]) -> List[ResolvedItem]:
    """
    Convert mixed inputs to channel IDs using the collection's API key.
    Does not touch DB. Suitable for previews.
    """
    yt = build_yt_client(collection.api_key)
    out: List[ResolvedItem] = []
    seen: set[str] = set()

    for raw in (ln.strip() for ln in lines if str(ln).strip()):
        cid = None
        err = None
        try:
            cid = resolve_channel_id(yt, raw)
            if cid and cid in seen:
                # Deduplicate quietly; mark as ok but repeated
                out.append(ResolvedItem(raw=raw, channel_id=cid, error="duplicate"))
                continue
            if not cid:
                err = "not_resolved"
        except HttpError as e:
            err = f"http_error:{e.resp.status}"
        except Exception:
            err = "unexpected_error"
        if cid:
            seen.add(cid)
        out.append(ResolvedItem(raw=raw, channel_id=cid, error=err))
    return out


# -----------------------------------------------------------------------------
# Database syncing (creates/updates models; atomic per-channel)
# -----------------------------------------------------------------------------

def _upsert_channel_from_core(collection: Collection, core: ChannelCore) -> Channel:
    """Create/update Channel model from ChannelCore; link to collection."""
    ch, _created = Channel.objects.select_for_update().get_or_create(channel_id=core.channel_id)
    if core.title is not None:
        ch.title = core.title
    if core.custom_url is not None:
        ch.custom_url = core.custom_url
    ch.subscriber_count = core.subscriber_count
    ch.hidden_subscriber_count = core.hidden_subscriber_count
    ch.uploads_playlist_id = core.uploads_playlist_id or ""
    ch.is_active = True
    ch.last_synced_at = dj_tz.now()
    ch.save()
    ch.collections.add(collection)
    return ch

def _upsert_videos_for_channel(ch: Channel, metas: Dict[str, VideoMeta]) -> Tuple[int, int]:
    """Create/update Video records for a channel; returns (created, updated)."""
    created = updated = 0
    for vid, m in metas.items():
        v, was_created = Video.objects.get_or_create(channel=ch, video_id=vid)
        if m.title is not None:
            v.title = m.title
        # Published at
        dt = _parse_published_at_iso(m.published_at_iso)
        if dt:
            v.published_at = dt
        v.duration_seconds = m.duration_seconds
        v.view_count = m.view_count
        v.like_count = m.like_count
        v.comment_count = m.comment_count
        if m.thumbnail_url:
            v.thumbnail_url = m.thumbnail_url

        # Raw blobs (useful for debugging)
        v.raw_snippet = m.raw_snippet
        v.raw_statistics = m.raw_statistics
        v.raw_content_details = m.raw_content_details

        # KPIs
        subs = None if ch.hidden_subscriber_count else ch.subscriber_count
        v.views_per_subscriber = safe_div(v.view_count, subs)
        v.like_ratio = safe_div(v.like_count, v.view_count)
        v.comment_ratio = safe_div(v.comment_count, v.view_count)

        v.save()
        created += int(was_created)
        updated += int(not was_created)
    return created, updated

def sync_channel_and_videos(collection: Collection, channel_id: str) -> bool:
    """
    Atomically sync a channel (meta + uploads + videos). On any API error, roll back and return False.
    """
    yt = build_yt_client(collection.api_key)
    try:
        core = fetch_channel_core(yt, channel_id)
        if not core or not core.uploads_playlist_id:
            return False

        with transaction.atomic():
            ch = _upsert_channel_from_core(collection, core)
            video_ids = list_upload_video_ids(yt, core.uploads_playlist_id)
            if not video_ids:
                return True  # channel without videos is valid

            metas = fetch_videos_meta(yt, video_ids)
            _upsert_videos_for_channel(ch, metas)
        return True

    except HttpError:
        return False
    except Exception:
        return False


# -----------------------------------------------------------------------------
# Batch orchestration helpers (for views)
# -----------------------------------------------------------------------------

def sync_from_lines(collection: Collection, lines: Iterable[str], *, update_existing: bool = True) -> SyncSummary:
    """
    Resolve inputs to channel IDs and sync each. Returns a summary for UI.
    If update_existing=False, existing channels are only linked to the collection (no re-sync).
    """
    resolved = resolve_lines_to_channel_ids(collection, lines)
    summary = SyncSummary(added=0, updated=0, failed=0, details=[])

    for item in resolved:
        if not item.channel_id:
            summary.failed += 1
            summary.details.append((item.raw, f"failed:{item.error or 'resolve_failed'}"))
            continue

        exists = Channel.objects.filter(channel_id=item.channel_id).exists()
        if exists and not update_existing:
            # Ensure relation exists; do not refresh meta/videos
            ch = Channel.objects.get(channel_id=item.channel_id)
            ch.collections.add(collection)
            summary.updated += 1  # consider as "linked"
            summary.details.append((item.channel_id, "linked_existing"))
            continue

        ok = sync_channel_and_videos(collection, item.channel_id)
        if not ok:
            summary.failed += 1
            summary.details.append((item.channel_id, "failed:sync_error"))
            continue

        if exists:
            summary.updated += 1
            summary.details.append((item.channel_id, "updated"))
        else:
            summary.added += 1
            summary.details.append((item.channel_id, "added"))

    return summary

def sync_collection_all(collection: Collection) -> SyncSummary:
    """
    Re-sync all active channels in the collection. Returns batch summary.
    """
    channel_ids = Channel.objects.filter(collections=collection, is_active=True)\
                                 .values_list("channel_id", flat=True)
    summary = SyncSummary(added=0, updated=0, failed=0, details=[])
    for cid in channel_ids:
        ok = sync_channel_and_videos(collection, cid)
        if ok:
            summary.updated += 1
            summary.details.append((cid, "updated"))
        else:
            summary.failed += 1
            summary.details.append((cid, "failed:sync_error"))
    return summary

def sync_collection_single(collection: Collection, channel_db_id: int) -> bool:
    """
    Re-sync a single channel by DB pk. Returns True/False.
    """
    ch = get_object_or_404(Channel, pk=channel_db_id)
    return sync_channel_and_videos(collection, ch.channel_id)
