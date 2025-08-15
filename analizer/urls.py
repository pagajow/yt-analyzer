from django.urls import path
from . import views

app_name = "analizer"

urlpatterns = [
    path("", views.CollectionsListView.as_view(), name="collections_list"),
    path("collections/new/", views.CollectionCreateView.as_view(), name="collection_create"),
    path("collections/<int:pk>/edit/", views.CollectionUpdateView.as_view(), name="collection_edit"),
    path("collections/<int:pk>/", views.CollectionDetailView.as_view(), name="collection_detail"),
    path("collections/<int:pk>/add/", views.CollectionAddView.as_view(), name="collection_add"),
    path("collections/<int:pk>/videos/", views.CollectionVideosView.as_view(), name="collection_videos"),
    
    path("collections/<int:pk>/delete/confirm/", views.CollectionDeleteView.as_view(), name="collection_delete_confirm" ),
    path("collections/<int:collection_pk>/channels/<int:pk>/remove/", views.CollectionRemoveChannelView.as_view(), name="collection_remove_channel"),

    # Actions
    path("collections/<int:pk>/add-channels/", views.collection_add_channels, name="collection_add_channels"),
    path("collections/<int:pk>/sync-all/", views.collection_sync_all, name="collection_sync_all"),
    path("collections/<int:pk>/sync-channel/<int:channel_id>/", views.collection_sync_single, name="collection_sync_single"),
]