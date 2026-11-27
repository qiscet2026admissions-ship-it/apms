from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import FileRecord


@admin.register(FileRecord)
class FileRecordAdmin(ReadOnlyAdmin):
    list_display = ["original_file_name", "area", "file_size_bytes", "uploaded_by", "uploaded_at"]
    list_filter = ["area"]
    search_fields = ["original_file_name", "sha256"]
    readonly_fields = [f.name for f in FileRecord._meta.fields]
