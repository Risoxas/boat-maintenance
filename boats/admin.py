import csv
from datetime import timedelta

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from boats.models import (
    Boat,
    BoatPhoto,
    Customer,
    Employee,
    OrderDetail,
    Product,
    ServiceOrder,
    ServiceProofPhoto,
)


class BoatPhotoInline(admin.TabularInline):
    model = BoatPhoto
    extra = 1
    readonly_fields = ("thumbnail",)

    @admin.display(description="Preview")
    def thumbnail(self, obj: BoatPhoto) -> str:
        if not obj.image:
            return "No image"
        return format_html(
            '<img src="{}" style="max-height:120px;border-radius:6px;" />',
            obj.image.url,
        )


class ServiceProofPhotoInline(admin.TabularInline):
    model = ServiceProofPhoto
    extra = 1
    readonly_fields = ("thumbnail",)

    @admin.display(description="Proof Preview")
    def thumbnail(self, obj: ServiceProofPhoto) -> str:
        if not obj.image:
            return "No image"
        return format_html(
            '<img src="{}" style="max-height:140px;border-radius:6px;" />',
            obj.image.url,
        )


class OrderDetailInline(admin.TabularInline):
    model = OrderDetail
    extra = 1


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "contact_first_name",
        "contact_last_name",
        "company_name",
        "email",
        "phone_number",
        "boat_count",
        "order_count",
        "total_spent_display",
    )
    list_filter = ("state_province", "country")
    search_fields = ("contact_first_name", "contact_last_name", "company_name", "email")

    @admin.display(description="Boats")
    def boat_count(self, obj: Customer) -> int:
        return obj.boats.count()

    @admin.display(description="Orders")
    def order_count(self, obj: Customer) -> int:
        return obj.service_orders.count()

    @admin.display(description="Total Spent")
    def total_spent_display(self, obj: Customer) -> str:
        return f"${obj.total_spent:,.2f}"


class MooringCheckOverdueFilter(admin.SimpleListFilter):
    title = "inspection status"
    parameter_name = "inspection_status"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        return [
            ("overdue", "Overdue (>30 days)"),
            ("current", "Up to date (≤30 days)"),
            ("never", "Never checked"),
        ]

    def queryset(self, request: HttpRequest, queryset: QuerySet[Boat]) -> QuerySet[Boat]:
        cutoff = timezone.localdate() - timedelta(days=30)
        if self.value() == "overdue":
            return queryset.filter(last_check__lt=cutoff)
        if self.value() == "current":
            return queryset.filter(last_check__gte=cutoff)
        if self.value() == "never":
            return queryset.filter(last_check__isnull=True)
        return queryset


@admin.register(Boat)
class BoatAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "mooring_no",
        "mooring_location",
        "customer",
        "last_check",
        "last_check_status",
        "photo_count",
    )
    list_filter = ("mooring_location", MooringCheckOverdueFilter, "last_check")
    search_fields = ("name", "mooring_no", "customer__contact_last_name")
    inlines = [BoatPhotoInline]
    actions = ("mark_checked_today", "export_boats_csv")

    @admin.display(description="Photos")
    def photo_count(self, obj: Boat) -> int:
        return obj.photos.count()

    @admin.action(description="Export selected boats to CSV")
    def export_boats_csv(
        self, request: HttpRequest, queryset: QuerySet[Boat]
    ) -> HttpResponse:
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="boats.csv"'

        writer = csv.writer(response)
        writer.writerow(
            [
                "Boat ID",
                "Name",
                "Mooring No",
                "Mooring Location",
                "Depth (ft)",
                "Customer",
                "Last Check",
                "Check Age",
            ]
        )
        for boat in queryset.select_related("customer"):
            writer.writerow(
                [
                    boat.pk,
                    boat.name,
                    boat.mooring_no,
                    boat.mooring_location,
                    boat.depth if boat.depth is not None else "",
                    str(boat.customer) if boat.customer else "",
                    boat.last_check.isoformat() if boat.last_check else "",
                    self.last_check_status(boat),
                ]
            )
        return response

    @admin.action(description="Mark selected boats as checked today")
    def mark_checked_today(self, request: HttpRequest, queryset: QuerySet[Boat]) -> None:
        updated = queryset.update(last_check=timezone.localdate())
        self.message_user(request, f"{updated} boat(s) marked checked today.")

    @admin.display(description="Check Age")
    def last_check_status(self, obj: Boat) -> str:
        days = obj.days_since_last_check
        if days is None:
            return "Never checked"
        if days == 0:
            return "Today"
        return f"{days}d ago"


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        "first_name",
        "last_name",
        "work_phone",
        "active_orders",
        "completed_orders",
    )
    search_fields = ("first_name", "last_name")

    @admin.display(description="Active Orders")
    def active_orders(self, obj: Employee) -> int:
        return obj.active_orders_count

    @admin.display(description="Completed Orders")
    def completed_orders(self, obj: Employee) -> int:
        return obj.completed_orders_count


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "unit_price", "times_ordered")
    search_fields = ("name",)

    @admin.display(description="Times Ordered")
    def times_ordered(self, obj: Product) -> int:
        return obj.times_ordered


@admin.register(OrderDetail)
class OrderDetailAdmin(admin.ModelAdmin):
    list_display = ("order", "product", "quantity", "unit_price", "line_total_display")
    list_select_related = ("order", "product")
    search_fields = ("product__name", "order__boat__name")

    @admin.display(description="Line Total")
    def line_total_display(self, obj: OrderDetail) -> str:
        return f"${obj.line_total:,.2f}"


class ProofCompletenessFilter(admin.SimpleListFilter):
    title = "photo proofs"
    parameter_name = "proof_status"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        return [
            ("complete", "Complete (Before & After)"),
            ("incomplete", "Missing Proofs"),
        ]

    def queryset(
        self, request: HttpRequest, queryset: QuerySet[ServiceOrder]
    ) -> QuerySet[ServiceOrder]:
        complete_ids = queryset.filter(
            proof_photos__stage=ServiceProofPhoto.Stage.BEFORE
        ).filter(
            proof_photos__stage=ServiceProofPhoto.Stage.AFTER
        ).values_list("pk", flat=True)
        if self.value() == "complete":
            return queryset.filter(pk__in=complete_ids).distinct()
        if self.value() == "incomplete":
            return queryset.exclude(pk__in=complete_ids).distinct()
        return queryset


@admin.register(ServiceOrder)
class ServiceOrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "boat",
        "customer",
        "employee",
        "service_date",
        "status_badge",
        "proof_count",
        "has_complete_proofs",
        "total_display",
    )
    list_filter = ("status", ProofCompletenessFilter, "service_date")
    search_fields = ("boat__name", "boat__mooring_no", "customer__contact_last_name")
    readonly_fields = ("total_display", "proof_gallery")
    inlines = [ServiceProofPhotoInline, OrderDetailInline]
    actions = ("export_as_csv", "mark_in_progress", "mark_completed")

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj: ServiceOrder) -> str:
        colors = {
            ServiceOrder.Status.SCHEDULED: ("#1d4ed8", "#dbeafe"),
            ServiceOrder.Status.IN_PROGRESS: ("#b45309", "#fef3c7"),
            ServiceOrder.Status.COMPLETED: ("#047857", "#d1fae5"),
        }
        fg, bg = colors.get(obj.status, ("#334155", "#f1f5f9"))
        return format_html(
            '<span style="padding:2px 8px;border-radius:999px;font-size:11px;'
            'font-weight:600;color:{};background:{};">{}</span>',
            fg,
            bg,
            obj.get_status_display(),
        )

    @admin.action(description="Mark selected orders as In Progress")
    def mark_in_progress(
        self, request: HttpRequest, queryset: QuerySet[ServiceOrder]
    ) -> None:
        updated = queryset.update(status=ServiceOrder.Status.IN_PROGRESS)
        self.message_user(request, f"{updated} service order(s) marked In Progress.")

    @admin.action(description="Mark selected orders as Completed")
    def mark_completed(
        self, request: HttpRequest, queryset: QuerySet[ServiceOrder]
    ) -> None:
        updated = queryset.update(status=ServiceOrder.Status.COMPLETED)
        self.message_user(request, f"{updated} service order(s) marked Completed.")

    @admin.action(description="Export selected service orders to CSV")
    def export_as_csv(
        self, request: HttpRequest, queryset: QuerySet[ServiceOrder]
    ) -> HttpResponse:
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="service_orders.csv"'

        writer = csv.writer(response)
        writer.writerow(
            [
                "Order ID",
                "Boat",
                "Mooring No",
                "Customer",
                "Employee",
                "Service Date",
                "Status",
                "Proof Count",
                "Total",
            ]
        )
        for order in queryset.select_related("boat", "customer", "employee"):
            writer.writerow(
                [
                    order.pk,
                    order.boat.name,
                    order.boat.mooring_no,
                    str(order.customer),
                    str(order.employee),
                    order.service_date.isoformat(),
                    order.get_status_display(),
                    order.proof_photos.count(),
                    f"{order.total_amount:.2f}",
                ]
            )
        return response

    @admin.display(description="Total")
    def total_display(self, obj: ServiceOrder) -> str:
        return f"${obj.total_amount:,.2f}"

    @admin.display(description="Proofs")
    def proof_count(self, obj: ServiceOrder) -> int:
        return obj.proof_photos.count()

    @admin.display(boolean=True, description="Before & After")
    def has_complete_proofs(self, obj: ServiceOrder) -> bool:
        return obj.has_before_and_after_proofs

    @admin.display(description="Before / After Proof Gallery")
    def proof_gallery(self, obj: ServiceOrder) -> str:
        photos = obj.proof_photos.all()
        if not photos:
            return "No proof photos uploaded yet."
        return format_html_join(
            "",
            '<div style="display:inline-block;margin:6px;text-align:center;">'
            '<div style="font-size:11px;font-weight:600;margin-bottom:4px;">{}</div>'
            '<img src="{}" style="max-height:180px;border-radius:6px;" />'
            "</div>",
            ((p.get_stage_display(), p.image.url) for p in photos if p.image),
        )
