"""Validated request/response and intent types for Genie."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .cart import CartView, Requirements
from .order_models import OrderReceipt

class ChatRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    message: str=Field(min_length=1,max_length=2000)
    conversation_id: str|None=Field(default=None,max_length=64)
    selection_id: str|None=Field(default=None,pattern=r"^[a-f0-9]{32}$")

class Plan(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action: Literal["order","search","quantity","swap","remove","view","preview","clear","track","cancel","usual","reorder_usual","clarify","meal_suggestion","weather_suggestion"]
    query: str|None=Field(default=None,max_length=160)
    replacement_query: str|None=Field(default=None,max_length=160)
    cuisine: str|None=Field(default=None,max_length=80)
    quantity: int=Field(default=1,strict=True,ge=1,le=100)
    min_spice: int|None=Field(default=None,ge=0,le=5)
    max_spice: int|None=Field(default=None,ge=0,le=5)
    requirements: Requirements=Field(default_factory=Requirements)
    order_id: str|None=Field(default=None,max_length=64)
    question: str|None=Field(default=None,max_length=240)

class ToolTrace(BaseModel):
    name: str
    status: Literal["success","error"]
    summary: str
    latency_ms: int

class ProviderUsage(BaseModel):
    """Per-turn provider usage; missing counters are never presented as zero-cost success."""
    model: str|None=None
    attempts: int=0
    responses: int=0
    input_tokens: int=0
    output_tokens: int=0
    usage_complete: bool=True

class DishChoice(BaseModel):
    selection_id: str
    dish_id: str
    name: str
    restaurant: str
    price: int
    quantity: int
    eta_minutes: int
    veg_type: Literal["veg","egg","nonveg"]


class ChatReply(BaseModel):
    conversation_id: str
    text: str
    cart: CartView
    confirmation_required: bool=False
    confirmation_stage: int|None=None
    confirmation_expires_at: int|None=None
    order: OrderReceipt|None=None
    trace: list[ToolTrace]=Field(default_factory=list)
    mode: Literal["deterministic","llm"]="deterministic"
    planner_status: str="not_configured"
    provider_usage: ProviderUsage=Field(default_factory=ProviderUsage)
    suggestions: list[DishChoice]=Field(default_factory=list)


class ChatMessage(BaseModel):
    role: Literal["user","assistant"]
    text: str

class ChatHistory(BaseModel):
    conversation_id: str
    messages: list[ChatMessage]
    confirmation_stage: int|None=None
    confirmation_expires_at: int|None=None
    cart: CartView
    last_order: OrderReceipt|None=None
    suggestions: list[DishChoice]=Field(default_factory=list)
