"""Cart domain service: authoritative pricing, isolation and guardrails."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .cart_repository import CartRecord, CartRepository
from .catalogue import Catalogue, Dish
from .constraints import dish_allowed, diet_allows
from .eta import eta_minutes
from .models import Diet, Profile

HIGH_VALUE_THRESHOLD = 2000
MAX_QUANTITY = 100

class CartError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)

class Requirements(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diet: Diet | None = None
    exclude_allergens: list[str] = Field(default_factory=list, max_length=50)
    max_total: int | None = Field(default=None, strict=True, ge=1, le=100000)
    max_eta_minutes: int | None = Field(default=None, strict=True, ge=1, le=240)

class AddItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(default=1, strict=True, ge=1, le=MAX_QUANTITY)
    requirements: Requirements = Field(default_factory=Requirements)

class SetQuantity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(strict=True, ge=0, le=MAX_QUANTITY)

class SwapItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_dish_id: str = Field(pattern=r"^D\d{4}$")
    to_dish_id: str = Field(pattern=r"^D\d{4}$")
    requirements: Requirements = Field(default_factory=Requirements)

class CartLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diets: list[Diet] = Field(default_factory=list)
    exclude_allergens: list[str] = Field(default_factory=list)
    max_total: int | None = None
    max_eta_minutes: int | None = None

    def tighten(self, requested: Requirements) -> "CartLimits":
        values = self.model_dump()
        if requested.diet and requested.diet not in values["diets"]:
            values["diets"].append(requested.diet)
        values["exclude_allergens"] = sorted(set(self.exclude_allergens + requested.exclude_allergens))
        if len(values["exclude_allergens"]) > 50:
            raise CartError("too_many_allergens", "Too many excluded allergens", 422)
        for field in ("max_total", "max_eta_minutes"):
            old, new = getattr(self, field), getattr(requested, field)
            values[field] = min(old, new) if old is not None and new is not None else (
                old if new is None else new)
        return CartLimits.model_validate(values)

class CartIssue(BaseModel):
    code: str
    message: str
    dish_id: str | None = None

class CartLine(BaseModel):
    dish: Dish
    quantity: int
    line_total: int
    eta_minutes: int

class CartView(BaseModel):
    revision: int
    restaurant_id: str | None
    items: list[CartLine]
    subtotal: int
    total: int
    eta_minutes: int | None
    effective_budget: int | None
    limits: CartLimits
    issues: list[CartIssue]
    checkout_ready: bool
    requires_extra_confirmation: bool

class CartService:
    def __init__(self, repository: CartRepository, catalogue: Catalogue):
        self.repository = repository
        self.catalogue = catalogue

    def _dish(self, dish_id: str) -> Dish:
        dish = self.catalogue.dishes.get(dish_id)
        if dish is None:
            raise CartError("dish_not_found", "Dish not found", 404)
        return dish

    def snapshot(self, record: CartRecord, profile: Profile) -> CartView:
        limits = CartLimits.model_validate(record.constraints)
        items, issues = [], []
        restaurant_ids = set()
        def issue(code: str, message: str, dish_id: str | None = None):
            issues.append(CartIssue(code=code, message=message, dish_id=dish_id))
        for dish_id, quantity in sorted(record.quantities.items()):
            dish = self.catalogue.dishes.get(dish_id)
            if dish is None:
                issue("dish_not_found", "Dish is no longer in the catalogue", dish_id)
                continue
            restaurant = self.catalogue.restaurants[dish.restaurant_id]
            restaurant_ids.add(restaurant.id)
            if restaurant.city != profile.city:
                issue("city_mismatch", "Restaurant is outside your profile city", dish_id)
            if not restaurant.is_open:
                issue("restaurant_closed", "Restaurant is closed", dish_id)
            if not diet_allows(dish, profile.diet) or any(not diet_allows(dish, d) for d in limits.diets):
                issue("diet_violation", "Dish does not meet dietary restrictions", dish_id)
            if not dish_allowed(dish, profile, extra_allergens=limits.exclude_allergens):
                if not any(x.code == "diet_violation" and x.dish_id == dish_id for x in issues):
                    issue("allergen_violation", "Dish cannot be verified safe for your allergens", dish_id)
            if quantity < 1 or quantity > MAX_QUANTITY:
                issue("invalid_quantity", "Quantity must be between 1 and 100", dish_id)
            eta = eta_minutes(restaurant, dish, profile)
            if limits.max_eta_minutes is not None and eta > limits.max_eta_minutes:
                issue("eta_exceeded", "Estimated delivery exceeds your requested limit", dish_id)
            items.append(CartLine(dish=dish, quantity=quantity, line_total=dish.price * quantity, eta_minutes=eta))
        if len(restaurant_ids) > 1:
            issue("multiple_restaurants", "A cart can contain dishes from one restaurant only")
        total = sum(i.line_total for i in items)
        budgets = [b for b in (profile.budget, limits.max_total) if b is not None]
        budget = min(budgets) if budgets else None
        if budget is not None and total > budget:
            issue("budget_exceeded", f"Cart total exceeds budget of INR {budget}")
        return CartView(revision=record.revision, restaurant_id=next(iter(restaurant_ids)) if len(restaurant_ids)==1 else None,
                        items=items, subtotal=total, total=total,
                        eta_minutes=max((i.eta_minutes for i in items), default=None),
                        effective_budget=budget, limits=limits, issues=issues,
                        checkout_ready=bool(items) and not issues,
                        requires_extra_confirmation=total > HIGH_VALUE_THRESHOLD)

    def view(self, user_id: str) -> CartView:
        with self.repository.store.connection() as db:
            db.execute("BEGIN")
            profile = self.repository.profile(db, user_id)
            return self.snapshot(self.repository.load(db, user_id), profile)

    def _mutate(self, user_id: str, mutation, expected_revision: int|None=None):
        with self.repository.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            profile = self.repository.profile(db, user_id)
            old = self.repository.load(db, user_id)
            if expected_revision is not None and old.revision!=expected_revision:
                raise CartError("cart_changed","Your cart has changed; review it before continuing")
            quantities = dict(old.quantities)
            limits = CartLimits.model_validate(old.constraints)
            quantities, limits, validate = mutation(quantities, limits)
            if not quantities:
                limits = CartLimits()
            constraints = limits.model_dump(exclude_defaults=True)
            updated = CartRecord(old.revision, quantities, constraints)
            result = self.snapshot(updated, profile)
            if validate and result.issues:
                issue = result.issues[0]
                raise CartError(issue.code, issue.message)
            if quantities == old.quantities and constraints == old.constraints:
                return result
            saved = self.repository.save(db, user_id, old.revision, quantities, constraints)
            return self.snapshot(saved, profile)

    def add(self, user_id: str, request: AddItem, expected_revision: int|None=None) -> CartView:
        self._dish(request.dish_id)
        def change(q, limits):
            q[request.dish_id] = q.get(request.dish_id, 0) + request.quantity
            return q, limits.tighten(request.requirements), True
        return self._mutate(user_id, change, expected_revision)

    def set_quantity(self, user_id: str, dish_id: str, request: SetQuantity,
                     expected_revision: int|None=None, requirements: Requirements|None=None) -> CartView:
        def change(q, limits):
            if dish_id not in q:
                raise CartError("item_not_found", "Dish is not in your cart", 404)
            previous = q[dish_id]
            if request.quantity == 0:
                q.pop(dish_id)
            else:
                q[dish_id] = request.quantity
            # Reductions are allowed to repair an invalidated cart.
            tightened=limits.tighten(requirements) if requirements is not None else limits
            return q, tightened, request.quantity > previous or tightened!=limits
        return self._mutate(user_id, change, expected_revision)

    def remove(self, user_id: str, dish_id: str, expected_revision: int|None=None) -> CartView:
        def change(q, limits):
            q.pop(dish_id, None)
            return q, limits, False
        return self._mutate(user_id, change, expected_revision)

    def swap(self, user_id: str, request: SwapItem, expected_revision: int|None=None) -> CartView:
        self._dish(request.to_dish_id)
        def change(q, limits):
            if request.from_dish_id not in q:
                raise CartError("item_not_found", "Dish is not in your cart", 404)
            quantity = q.pop(request.from_dish_id)
            q[request.to_dish_id] = q.get(request.to_dish_id, 0) + quantity
            return q, limits.tighten(request.requirements), True
        return self._mutate(user_id, change, expected_revision)

    def clear(self, user_id: str, expected_revision: int|None=None) -> CartView:
        return self._mutate(user_id, lambda q, limits: ({}, CartLimits(), False),expected_revision)
