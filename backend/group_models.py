"""Typed group contracts; no identity/email/address or raw invite token leaves a group view."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field
from .catalogue import Dish,Restaurant

class GroupCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    restaurant_id:str=Field(pattern=r"^R\d{3}$")

class GroupJoin(BaseModel):
    model_config=ConfigDict(extra="forbid")
    invite_code:str=Field(min_length=24,max_length=128)

class GroupMember(BaseModel):
    label:str
    is_you:bool
    subtotal:int

class GroupLine(BaseModel):
    member_label:str
    is_yours:bool
    dish:Dish
    quantity:int
    total:int

class GroupView(BaseModel):
    id:str
    restaurant:Restaurant
    status:Literal["OPEN","TRANSFERRED"]
    is_host:bool
    members:list[GroupMember]
    lines:list[GroupLine]
    menu:list[Dish]
    total:int
    issues:list[str]

class GroupInvite(BaseModel):
    group:GroupView
    invite_code:str
    expires_at:int

class GroupSummary(BaseModel):
    id:str
    restaurant_name:str
    status:Literal["OPEN","TRANSFERRED"]
    is_host:bool
