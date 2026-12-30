from django.contrib import admin

from .models import Enquiry

admin.site.site_header = 'Enquiry tracker'
admin.site.index_title = 'Staff inbox'


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'name', 'email', 'phone', 'message_preview', 'ai_status', 'intent')
    list_filter = ('ai_status', 'intent')
    ordering = ('-created_at', '-id')
    empty_value_display = 'Not available'
    fields = ('created_at', 'name', 'email', 'phone', 'message', 'ai_status', 'intent', 'draft')
    readonly_fields = fields

    @admin.display(description='Message')
    def message_preview(self, enquiry):
        return enquiry.message if len(enquiry.message) <= 80 else enquiry.message[:77] + '...'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
