from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

MAX_PHOTO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_PHOTO_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]


def validate_photo_size(file_obj: object) -> None:
    size = getattr(file_obj, "size", None)
    if size is not None and size > MAX_PHOTO_SIZE_BYTES:
        raise ValidationError("Photo file size must be 5 MB or smaller.")


postal_validator = RegexValidator(
    regex=r"^\d{4,5}$",
    message="Postal code must be 4 or 5 digits.",
    code="invalid_postal_code",
)


def boat_photo_upload_path(instance: "BoatPhoto", filename: str) -> str:
    return f"boats/{instance.boat_id or 'unassigned'}/{filename}"


def service_proof_upload_path(instance: "ServiceProofPhoto", filename: str) -> str:
    return f"orders/{instance.order_id or 'unassigned'}/{instance.stage}/{filename}"


class Customer(models.Model):
    company_name = models.CharField(max_length=200, blank=True)
    contact_first_name = models.CharField(max_length=50)
    contact_last_name = models.CharField(max_length=50)
    billing_address = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_province = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=5, validators=[postal_validator], blank=True)
    country = models.CharField(max_length=50, blank=True)
    phone_number = models.CharField(max_length=20)
    mobile_phone_number = models.CharField(max_length=20, blank=True)
    email = models.EmailField(unique=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["contact_last_name", "contact_first_name"]

    def __str__(self) -> str:
        full_name = f"{self.contact_first_name} {self.contact_last_name}".strip()
        return f"{full_name} ({self.company_name})" if self.company_name else full_name

    @property
    def total_spent(self) -> Decimal:
        """Total billed amount across all of this customer's service orders."""
        return sum(
            (order.total_amount for order in self.service_orders.prefetch_related("items")),
            Decimal("0.00"),
        )


class Boat(models.Model):
    name = models.CharField(max_length=100)
    boat_type = models.CharField(max_length=150, blank=True)
    mooring_no = models.CharField(max_length=100, db_index=True)
    mooring_location = models.CharField(max_length=200)
    depth = models.PositiveIntegerField(blank=True, null=True, help_text="Mooring depth in feet")
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="boats",
        blank=True,
        null=True,
    )
    last_check = models.DateField(blank=True, null=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name", "mooring_no"]

    def __str__(self) -> str:
        return f"{self.name} (Mooring {self.mooring_no})"

    @property
    def days_since_last_check(self) -> int | None:
        if not self.last_check:
            return None
        return (timezone.localdate() - self.last_check).days


class BoatPhoto(models.Model):
    boat = models.ForeignKey(Boat, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(
        upload_to=boat_photo_upload_path,
        validators=[
            FileExtensionValidator(allowed_extensions=ALLOWED_PHOTO_EXTENSIONS),
            validate_photo_size,
        ],
    )
    caption = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Photo for {self.boat.name}"


class Employee(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    work_phone = models.CharField(max_length=20)

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def active_orders_count(self) -> int:
        return self.service_orders.exclude(status=ServiceOrder.Status.COMPLETED).count()

    @property
    def completed_orders_count(self) -> int:
        return self.service_orders.filter(status=ServiceOrder.Status.COMPLETED).count()


class ServiceOrder(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="service_orders")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="service_orders")
    boat = models.ForeignKey(Boat, on_delete=models.CASCADE, related_name="service_orders")
    order_date = models.DateField()
    service_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-service_date", "-id"]

    def __str__(self) -> str:
        return f"Order #{self.pk} · {self.boat.name} ({self.service_date})"

    def clean(self) -> None:
        super().clean()
        if self.order_date and self.service_date and self.service_date < self.order_date:
            raise ValidationError(
                {"service_date": "Service date cannot be earlier than order date."}
            )

    @property
    def total_amount(self) -> Decimal:
        return sum((item.line_total for item in self.items.all()), Decimal("0.00"))

    @property
    def has_before_and_after_proofs(self) -> bool:
        stages = set(self.proof_photos.values_list("stage", flat=True))
        return (
            ServiceProofPhoto.Stage.BEFORE in stages
            and ServiceProofPhoto.Stage.AFTER in stages
        )


class ServiceProofPhoto(models.Model):
    class Stage(models.TextChoices):
        BEFORE = "before", "Before Service"
        AFTER = "after", "After Service"

    order = models.ForeignKey(ServiceOrder, on_delete=models.CASCADE, related_name="proof_photos")
    stage = models.CharField(max_length=10, choices=Stage.choices, default=Stage.BEFORE)
    image = models.ImageField(
        upload_to=service_proof_upload_path,
        validators=[
            FileExtensionValidator(allowed_extensions=ALLOWED_PHOTO_EXTENSIONS),
            validate_photo_size,
        ],
    )
    caption = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["stage", "uploaded_at"]

    def __str__(self) -> str:
        return f"{self.get_stage_display()} proof for Order #{self.order_id}"


class Product(models.Model):
    name = models.CharField(max_length=100, unique=True)
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} (${self.unit_price})"

    @property
    def times_ordered(self) -> int:
        return self.order_items.count()


class OrderDetail(models.Model):
    order = models.ForeignKey(ServiceOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    quantity = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    def __str__(self) -> str:
        return f"{self.product.name} x {self.quantity} (Order #{self.order_id})"

    @property
    def line_total(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))
