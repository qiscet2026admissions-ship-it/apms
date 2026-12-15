from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Resource, ResourceLink

admin.site.register([Resource, ResourceLink], ReadOnlyAdmin)
