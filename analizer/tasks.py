import django_rq
from .models import Collection
from .services import sync_from_lines, sync_collection_all, sync_collection_single

def enqueue_job(func, job_id: str, *args):
    queue = django_rq.get_queue("default")
    if queue.fetch_job(job_id):
        return None  # już w kolejce lub w trakcie
    return queue.enqueue(func, *args, job_id=job_id)

def job_add_channels(collection_id: int, lines: list[str], update_existing: bool):
    collection = Collection.objects.get(pk=collection_id)
    sync_from_lines(collection, lines, update_existing=update_existing)

def job_sync_all(collection_id: int):
    collection = Collection.objects.get(pk=collection_id)
    sync_collection_all(collection)

def job_sync_single(collection_id: int, channel_id: int):
    collection = Collection.objects.get(pk=collection_id)
    sync_collection_single(collection, channel_id)
