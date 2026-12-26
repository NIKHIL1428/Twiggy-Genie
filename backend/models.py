"""Validated request and response models shared by the commerce API and MCP."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}

class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=50)
    city: City
    budget: int | None = Field(default=None, ge=1, le=100000)
    address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, values: list[str]) -> list[str]:
        clean = sorted({v.strip().lower().replace(" ", "_").replace("-", "_") for v in values})
        if any(not v or len(v) > 80 for v in clean):
            raise ValueError("Invalid allergen name")
        return clean

    def with_location(self) -> "Profile":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply both lat and lng, or neither")
        if self.lat is None:
            lat, lng = CITY_CENTERS[self.city]
            return self.model_copy(update={"lat": lat, "lng": lng})
        return self

class Signup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=8, max_length=128)
    profile: Profile

class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

class Token(BaseModel):
    token: str

class Account(BaseModel):
    id: str
    email: str | None
    profile: Profile
