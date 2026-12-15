from django.urls import path

from . import views

app_name = "stock"

urlpatterns = [
    path("rooms/", views.dashboard, name="dashboard"),
    path("rooms/weeks/new/", views.week_new, name="week_new"),
    path("rooms/<int:room_id>/weeks/<int:week_id>/", views.week_edit, name="week"),
    path("rooms/movements/", views.movement_list, name="movements"),
    path("rooms/movements/new/", views.movement_edit, name="movement_new"),
    path("rooms/movements/<int:pk>/", views.movement_edit, name="movement_edit"),
    path("rooms/movements/<int:pk>/delete/", views.movement_delete, name="movement_delete"),
    path("rooms/catalog/", views.catalog, name="catalog"),
    path("rooms/catalog/rooms/add/", views.add_room, name="add_room"),
    path("rooms/catalog/rooms/<int:pk>/rename/", views.rename_room, name="rename_room"),
    path("rooms/catalog/rooms/<int:pk>/retire/", views.retire_room, name="retire_room"),
    path("rooms/catalog/items/add/", views.add_item, name="add_item"),
    path("rooms/catalog/items/<int:pk>/rename/", views.rename_item, name="rename_item"),
    path("rooms/catalog/items/<int:pk>/retire/", views.retire_item, name="retire_item"),
]
