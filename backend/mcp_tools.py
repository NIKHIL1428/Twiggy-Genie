"""Shared MCP tool facade independent of SDK transport or LLM provider."""
from pydantic import BaseModel, ConfigDict, Field
from .cart import AddItem, CartError, CartService, CartView, Requirements, SetQuantity, SwapItem
from .checkout import CheckoutService
from .models import Account
from .order_models import OrderPreview, OrderReceipt, PlacementResult
from .order_service import OrderService
from .search import CatalogueService, MenuResult, RestaurantResult, SearchFilters
from .store import Store

REQUIRED_TOOLS = (
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
)
OPTIONAL_TOOLS = ("set_cart_quantity", "remove_from_cart", "swap_cart_item", "clear_cart", "list_orders")

class RestaurantSearchResult(BaseModel):
    restaurants: list[RestaurantResult]

class OrderListResult(BaseModel):
    orders: list[OrderReceipt]

class ToolAddInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(default=1, strict=True, ge=1, le=100)
    restaurant_id: str | None = Field(default=None, pattern=r"^R\d{3}$")
    requirements: Requirements = Field(default_factory=Requirements)

def bearer_token(value: str | None) -> str | None:
    parts = (value or "").split()
    return parts[1] if len(parts)==2 and parts[0].lower()=="bearer" and len(parts[1])<=256 else None

class ToolFacade:
    def __init__(self, store: Store, catalogue: CatalogueService, cart: CartService,
                 checkout: CheckoutService, orders: OrderService):
        self.store,self.catalogue,self.cart,self.checkout,self.orders = store,catalogue,cart,checkout,orders

    def authenticate(self, authorization: str | None) -> Account:
        token = bearer_token(authorization)
        account = self.store.authenticate(token) if token else None
        if account is None:
            raise CartError("unauthorized","Valid bearer token required",401)
        return account

    def search_restaurants(self,user: Account,filters: SearchFilters) -> RestaurantSearchResult:
        return RestaurantSearchResult(restaurants=self.catalogue.search(user.profile,filters))

    def get_menu(self,user: Account,restaurant_id: str) -> MenuResult:
        try:
            return self.catalogue.menu(user.profile,restaurant_id)
        except KeyError:
            raise CartError("restaurant_not_found","Restaurant not found in your city",404)

    def add_to_cart(self,user: Account,request: ToolAddInput,expected_revision: int|None=None) -> CartView:
        if request.restaurant_id is not None:
            dish=self.catalogue.catalogue.dishes.get(request.dish_id)
            if dish is None or dish.restaurant_id != request.restaurant_id:
                raise CartError("dish_restaurant_mismatch","Dish does not belong to that restaurant",409)
        return self.cart.add(user.id,AddItem(dish_id=request.dish_id,quantity=request.quantity,
                                            requirements=request.requirements),expected_revision)

    def view_cart(self,user: Account) -> CartView:
        return self.cart.view(user.id)

    def preview_order(self,user: Account) -> OrderPreview:
        return self.checkout.preview(user.id)

    def place_order(self,user: Account,confirmation_id: str) -> PlacementResult:
        return self.checkout.place(user.id,confirmation_id)

    def track_order(self,user: Account,order_id: str) -> OrderReceipt:
        return self.orders.track(user.id,order_id)

    def cancel_order(self,user: Account,order_id: str) -> OrderReceipt:
        return self.orders.cancel(user.id,order_id)

    def set_cart_quantity(self,user: Account,dish_id: str,quantity: int,expected_revision: int|None=None,
                          requirements: Requirements|None=None) -> CartView:
        return self.cart.set_quantity(user.id,dish_id,SetQuantity(quantity=quantity),expected_revision,requirements)

    def remove_from_cart(self,user: Account,dish_id: str,expected_revision: int|None=None) -> CartView:
        return self.cart.remove(user.id,dish_id,expected_revision)

    def swap_cart_item(self,user: Account,request: SwapItem,expected_revision: int|None=None) -> CartView:
        return self.cart.swap(user.id,request,expected_revision)

    def clear_cart(self,user: Account,expected_revision: int|None=None) -> CartView:
        return self.cart.clear(user.id,expected_revision)

    def list_orders(self,user: Account,limit: int=20) -> OrderListResult:
        return OrderListResult(orders=self.orders.list(user.id,limit))
