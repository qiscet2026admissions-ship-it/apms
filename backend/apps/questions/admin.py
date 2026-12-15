from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Answer, Question, Revision, Tag, Vote

admin.site.register([Question, Answer, Tag, Vote, Revision], ReadOnlyAdmin)
