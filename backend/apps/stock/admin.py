from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Movement, ProjectRoom, StockItem, StockLine, StockWeek

admin.site.register([ProjectRoom, StockItem, StockWeek, StockLine, Movement], ReadOnlyAdmin)
