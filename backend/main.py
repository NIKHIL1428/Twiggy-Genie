"""HTTP entrypoint; external tools will reuse the same authenticated service."""
from pathlib import Path
import sqlite3
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from .streaming import chat_events
from .order_stream import order_events
from .groups import GroupService
from .group_models import GroupCreate,GroupJoin,GroupInvite,GroupView,GroupSummary
from .catalogue import Catalogue
from .agent import GenieAgent
from .agent_models import ChatRequest, ChatReply, ChatHistory
from .agent_planner import RulePlanner
from .conversation import ConversationRepository
from .llm_planner import configured_planner
from .mcp_tools import ToolFacade
from .checkout import CheckoutService
from .order_repository import OrderRepository
from .order_service import OrderService
from .order_models import OrderPreview, OrderReceipt, PlaceOrderRequest, PlacementResult
from .cart import AddItem, CartError, CartService, CartView, SetQuantity, SwapItem
from .cart_repository import CartRepository
from .search import CatalogueService, SearchFilters, RestaurantResult, MenuResult
from .models import Account, Login, Profile, Signup, Token
from .store import Store, default_db_path
from .ingress import IngressGuard

def create_app(db_path: str | Path | None = None, lifespan=None) -> FastAPI:
    app = FastAPI(title="Twiggy Commerce API", version="0.1.0", lifespan=lifespan)
    store = Store(db_path or default_db_path())
    app.state.store = store
    app.add_middleware(IngressGuard, store=store)
    catalogue = Catalogue.load()
    catalogue_service = CatalogueService(catalogue)
    cart_service = CartService(CartRepository(store), catalogue)
    order_repository = OrderRepository(store)
    checkout_service = CheckoutService(cart_service, order_repository)
    order_service = OrderService(order_repository)
    app.state.checkout = checkout_service
    app.state.orders = order_service
    app.state.cart = cart_service
    group_service=GroupService(cart_service)
    app.state.groups=group_service
    app.state.catalogue = catalogue_service
    facade = ToolFacade(store,catalogue_service,cart_service,checkout_service,order_service)
    planner = configured_planner(RulePlanner([d.name for d in catalogue.dishes.values()],[r.name for r in catalogue.restaurants.values()]),store)
    agent = GenieAgent(facade,ConversationRepository(store),planner)
    app.state.agent = agent

    def bearer(authorization: str | None = Header(default=None)) -> str:
        parts = (authorization or "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or len(parts[1]) > 256:
            raise HTTPException(401, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"})
        return parts[1]

    def current_user(token: str = Depends(bearer)) -> Account:
        account = store.authenticate(token)
        if account is None:
            raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
        return account

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/auth/signup", response_model=Token, status_code=201)
    def signup(request: Signup):
        try:
            return Token(token=store.create_user(request.profile, request.email, request.password))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Email is already registered")
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/auth/login", response_model=Token)
    def login(request: Login):
        token = store.login(request.email, request.password)
        if not token:
            raise HTTPException(401, "Invalid credentials")
        return Token(token=token)

    @app.post("/api/eval/token", response_model=Token)
    def eval_token(profile: Profile):
        try:
            return Token(token=store.create_user(profile))
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.get("/api/profile", response_model=Account)
    def profile(user: Account = Depends(current_user)):
        return user

    @app.put("/api/profile", response_model=Profile)
    def update_profile(profile: Profile, user: Account = Depends(current_user)):
        try:
            return store.update_profile(user.id, profile)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/restaurants/search", response_model=list[RestaurantResult])
    def search_restaurants(filters: SearchFilters, user: Account = Depends(current_user)):
        return catalogue_service.search(user.profile, filters)

    @app.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuResult)
    def get_menu(restaurant_id: str, user: Account = Depends(current_user)):
        try:
            return catalogue_service.menu(user.profile, restaurant_id)
        except KeyError:
            raise HTTPException(404, "Restaurant not found in your city")

    def cart_call(operation, *args):
        try:
            return operation(*args)
        except CartError as exc:
            raise HTTPException(exc.status, {"code": exc.code, "message": exc.message})

    @app.get("/api/cart", response_model=CartView)
    def view_cart(user: Account = Depends(current_user)):
        return cart_service.view(user.id)

    @app.post("/api/cart/items", response_model=CartView)
    def add_to_cart(request: AddItem, user: Account = Depends(current_user)):
        return cart_call(cart_service.add, user.id, request)

    @app.patch("/api/cart/items/{dish_id}", response_model=CartView)
    def update_quantity(dish_id: str, request: SetQuantity, user: Account = Depends(current_user)):
        return cart_call(cart_service.set_quantity, user.id, dish_id, request)

    @app.delete("/api/cart/items/{dish_id}", response_model=CartView)
    def remove_cart_item(dish_id: str, user: Account = Depends(current_user)):
        return cart_service.remove(user.id, dish_id)

    @app.post("/api/cart/swap", response_model=CartView)
    def swap_cart_item(request: SwapItem, user: Account = Depends(current_user)):
        return cart_call(cart_service.swap, user.id, request)

    @app.delete("/api/cart", response_model=CartView)
    def clear_cart(user: Account = Depends(current_user)):
        return cart_service.clear(user.id)

    @app.post("/api/orders/preview", response_model=OrderPreview)
    def preview_order(user: Account = Depends(current_user)):
        return cart_call(checkout_service.preview, user.id)

    @app.post("/api/orders/place", response_model=PlacementResult)
    def place_order(request: PlaceOrderRequest, user: Account = Depends(current_user)):
        return cart_call(checkout_service.place, user.id, request.confirmation_id)

    @app.get("/api/orders", response_model=list[OrderReceipt])
    def list_orders(limit: int = 20, user: Account = Depends(current_user)):
        return cart_call(order_service.list, user.id, limit)

    @app.get("/api/orders/{order_id}", response_model=OrderReceipt)
    def track_order(order_id: str, user: Account = Depends(current_user)):
        return cart_call(order_service.track, user.id, order_id)

    @app.get("/api/orders/{order_id}/stream")
    def stream_order(order_id: str, user: Account = Depends(current_user), token: str = Depends(bearer)):
        # Reject unknown or another user's order with HTTP 404 before opening the SSE stream.
        cart_call(order_service.track,user.id,order_id)
        def authorized():
            account=store.authenticate(token)
            return account is not None and account.id==user.id
        return StreamingResponse(order_events(order_service,user.id,order_id,authorized),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})

    @app.post("/api/orders/{order_id}/cancel", response_model=OrderReceipt)
    def cancel_order(order_id: str, user: Account = Depends(current_user)):
        return cart_call(order_service.cancel, user.id, order_id)

    @app.post("/api/groups",response_model=GroupInvite,status_code=201)
    def create_group(request:GroupCreate,user:Account=Depends(current_user)):
        return cart_call(group_service.create,user.id,request.restaurant_id)

    @app.get("/api/groups",response_model=list[GroupSummary])
    def list_groups(user:Account=Depends(current_user)):
        return group_service.list(user.id)

    @app.post("/api/groups/join",response_model=GroupView)
    def join_group(request:GroupJoin,user:Account=Depends(current_user)):
        return cart_call(group_service.join,user.id,request.invite_code)

    @app.get("/api/groups/{group_id}",response_model=GroupView)
    def view_group(group_id:str,user:Account=Depends(current_user)):
        return cart_call(group_service.get,user.id,group_id)

    @app.post("/api/groups/{group_id}/invite",response_model=GroupInvite)
    def rotate_group_invite(group_id:str,user:Account=Depends(current_user)):
        return cart_call(group_service.rotate_invite,user.id,group_id)

    @app.put("/api/groups/{group_id}/items/{dish_id}",response_model=GroupView)
    def set_group_item(group_id:str,dish_id:str,request:SetQuantity,user:Account=Depends(current_user)):
        return cart_call(group_service.set_quantity,user.id,group_id,dish_id,request.quantity)

    @app.post("/api/groups/{group_id}/transfer",response_model=CartView)
    def transfer_group(group_id:str,user:Account=Depends(current_user)):
        return cart_call(group_service.transfer,user.id,group_id)

    @app.post("/api/genie/chat", response_model=ChatReply)
    def genie_chat(request: ChatRequest, user: Account = Depends(current_user)):
        return cart_call(agent.chat, user, request)

    @app.post("/api/genie/chat/stream")
    def genie_stream(request: ChatRequest, user: Account = Depends(current_user)):
        return StreamingResponse(chat_events(agent,user,request),media_type="text/event-stream",
                                 headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

    @app.get("/api/genie/conversations/{conversation_id}",response_model=ChatHistory)
    def genie_history(conversation_id: str,user: Account=Depends(current_user)):
        return cart_call(agent.history,user,conversation_id)

    @app.post("/api/auth/logout", status_code=204)
    def logout(token: str = Depends(bearer), user: Account = Depends(current_user)):
        store.revoke(token)

    frontend=Path(__file__).resolve().parent.parent/"frontend"
    if frontend.is_dir():
        app.mount("/assets",StaticFiles(directory=frontend),name="frontend_assets")

        @app.get("/",include_in_schema=False)
        def web_app():
            return FileResponse(frontend/"index.html")

    return app

app = create_app()
