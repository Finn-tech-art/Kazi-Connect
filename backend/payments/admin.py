from django.contrib import admin

from .models import LedgerEntry, Payment


class ReadOnlyAdmin(admin.ModelAdmin):
    """Money records are evidence. Staff can look, never edit: changes go through the services."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ["id", "booking", "status", "amount_kes", "phone", "attempt_number", "mpesa_receipt", "created_at"]
    list_filter = ["status"]
    search_fields = ["booking__reference", "mpesa_receipt", "checkout_request_id", "phone"]


@admin.register(LedgerEntry)
class LedgerEntryAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "entry_type", "ledger_account", "debit_kes", "credit_kes", "booking", "transaction_id"]
    list_filter = ["entry_type", "ledger_account"]
    search_fields = ["booking__reference", "transaction_id"]
