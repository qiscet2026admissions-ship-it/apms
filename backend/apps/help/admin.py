from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Article, ArticleRole

admin.site.register([Article, ArticleRole], ReadOnlyAdmin)
