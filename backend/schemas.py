"""Skema validasi input Pydantic untuk seluruh endpoint API."""

from typing import Optional

from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=3, max_length=128)


class ProductCreate(BaseModel):
    productCode: str = Field(..., pattern=r"^[A-Za-z0-9_-]{2,15}$")
    productName: str = Field(..., min_length=2, max_length=70)
    productLine: str = Field(..., min_length=2, max_length=50)
    productScale: str = Field(..., min_length=2, max_length=10)
    productVendor: str = Field(..., min_length=2, max_length=50)
    productDescription: str = Field(..., min_length=3, max_length=2000)
    quantityInStock: int = Field(..., ge=0, le=1_000_000)
    buyPrice: float = Field(..., ge=0, le=99_999_999.99)
    MSRP: float = Field(..., ge=0, le=99_999_999.99)


class ProductUpdate(BaseModel):
    productName: Optional[str] = Field(None, min_length=2, max_length=70)
    productLine: Optional[str] = Field(None, min_length=2, max_length=50)
    productScale: Optional[str] = Field(None, min_length=2, max_length=10)
    productVendor: Optional[str] = Field(None, min_length=2, max_length=50)
    productDescription: Optional[str] = Field(None, min_length=3, max_length=2000)
    quantityInStock: Optional[int] = Field(None, ge=0, le=1_000_000)
    buyPrice: Optional[float] = Field(None, ge=0, le=99_999_999.99)
    MSRP: Optional[float] = Field(None, ge=0, le=99_999_999.99)


class CustomerCreate(BaseModel):
    customerNumber: Optional[int] = Field(None, ge=1)
    customerName: str = Field(..., min_length=2, max_length=50)
    contactLastName: str = Field(..., min_length=1, max_length=50)
    contactFirstName: str = Field(..., min_length=1, max_length=50)
    phone: str = Field(..., min_length=5, max_length=50)
    addressLine1: str = Field(..., min_length=3, max_length=50)
    addressLine2: Optional[str] = Field(None, max_length=50)
    city: str = Field(..., min_length=2, max_length=50)
    state: Optional[str] = Field(None, max_length=50)
    postalCode: Optional[str] = Field(None, max_length=15)
    country: str = Field(..., min_length=2, max_length=50)
    salesRepEmployeeNumber: Optional[int] = Field(None, ge=1)
    creditLimit: Optional[float] = Field(None, ge=0, le=99_999_999.99)


class CustomerUpdate(BaseModel):
    customerName: Optional[str] = Field(None, min_length=2, max_length=50)
    contactLastName: Optional[str] = Field(None, min_length=1, max_length=50)
    contactFirstName: Optional[str] = Field(None, min_length=1, max_length=50)
    phone: Optional[str] = Field(None, min_length=5, max_length=50)
    addressLine1: Optional[str] = Field(None, min_length=3, max_length=50)
    addressLine2: Optional[str] = Field(None, max_length=50)
    city: Optional[str] = Field(None, min_length=2, max_length=50)
    state: Optional[str] = Field(None, max_length=50)
    postalCode: Optional[str] = Field(None, max_length=15)
    country: Optional[str] = Field(None, min_length=2, max_length=50)
    salesRepEmployeeNumber: Optional[int] = Field(None, ge=1)
    creditLimit: Optional[float] = Field(None, ge=0, le=99_999_999.99)


class CheckoutItem(BaseModel):
    productCode: str = Field(..., pattern=r"^[A-Za-z0-9_-]{2,15}$")
    quantityOrdered: int = Field(..., gt=0, le=100_000)


class CheckoutRequest(BaseModel):
    customerNumber: int = Field(..., ge=1)
    productCode: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9_-]{2,15}$")
    quantityOrdered: Optional[int] = Field(None, gt=0, le=100_000)
    items: Optional[list[CheckoutItem]] = None
    comments: Optional[str] = Field(None, max_length=500)

    @model_validator(mode="after")
    def normalize_items(self) -> "CheckoutRequest":
        """Dukung payload 1 produk langsung maupun daftar multi-item."""
        if self.items and len(self.items) > 0:
            return self
        if self.productCode and self.quantityOrdered:
            self.items = [
                CheckoutItem(
                    productCode=self.productCode,
                    quantityOrdered=self.quantityOrdered,
                )
            ]
            return self
        raise ValueError("Isi 'productCode' & 'quantityOrdered' atau daftar 'items'.")
