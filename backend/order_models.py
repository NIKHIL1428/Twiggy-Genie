"""Typed checkout and order contracts."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .cart import CartView
from .models import City

OrderStatus = Literal["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED","CANCELLED"]

class DeliveryAddress(BaseModel):
    city: City
    address: str | None
    lat: float
    lng: float

class OrderSnapshot(BaseModel):
    cart: CartView
    delivery: DeliveryAddress

class OrderReceipt(BaseModel):
    order_id: str
    status: OrderStatus
    placed_at: int
    updated_at: int
    snapshot: OrderSnapshot

class OrderPreview(BaseModel):
    confirmation_id: str
    expires_at: int
    cart: CartView
    requires_extra_confirmation: bool

class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(min_length=20,max_length=256)

class PlacementResult(BaseModel):
    status: Literal["PLACED","ADDITIONAL_CONFIRMATION_REQUIRED"]
    order_id: str | None = None
    order: OrderReceipt | None = None
    confirmation_id: str | None = None
    expires_at: int | None = None
    cart: CartView | None = None
    message: str
