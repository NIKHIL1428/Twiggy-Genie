"""Genie orchestration: tools use the shared MCP facade; consent never comes from a model."""
import threading
import time
import uuid
import re
from .agent_models import ChatReply,ChatRequest,ChatHistory,Plan,ToolTrace,ProviderUsage,DishChoice
from .agent_planner import RulePlanner,affirmation,rejection,normalized,parse_number,NUMBER_WORDS,explicit_edit_request,tracking_intent,intent_text,browse_intent,relative_quantity,total_intent
from .cart import CartError,Requirements,SwapItem
from .conversation import ConversationRepository
from .constraints import allergens_for
from .preferences import usual_dishes
from .mcp_tools import ToolAddInput,ToolFacade
from .models import Account
from .search import SearchFilters
from .meal_context import current_meal, meal_rank
from .weather_context import WeatherService, weather_rank

class GenieAgent:
    def __init__(self,facade:ToolFacade,repository:ConversationRepository,planner=None):
        self.facade,self.repo=facade,repository
        self.weather=WeatherService()
        self.planner=planner or RulePlanner([d.name for d in facade.catalogue.catalogue.dishes.values()],[r.name for r in facade.catalogue.catalogue.restaurants.values()])
        # Fixed striped locks serialize turns for the same user within this process.
        self._locks=[threading.RLock() for _ in range(64)]

    def chat(self,user:Account,request:ChatRequest,on_event=None) -> ChatReply:
        with self._locks[hash(user.id)%len(self._locks)]:
            try:
                convo=self.repo.open(user.id,request.conversation_id)
            except KeyError:
                raise CartError("conversation_not_found","Conversation not found",404)
            state=convo.state
            choices=state.pop("choices",None)
            usual_choice=state.pop("usual_cart_choice",None)
            usual_offer=state.pop("usual_offer",None)
            edit_choice=state.pop("edit_choice",None)
            browse_context=state.pop("browse_context",None)
            browse=browse_intent(request.message)
            intent=intent_text(request.message)
            delta=relative_quantity(request.message)
            usual_order_request="?" not in request.message and normalized(request.message) in ("order it","order this","add it","add this","order that","add that")
            quantity_match=re.fullmatch(r"(?:make it |order )?([0-9]{1,6}|"+"|".join(NUMBER_WORDS)+r")(?: portions?| servings?| please)?",normalized(request.message)) if "?" not in request.message else None
            # A spoken/typed option number is as explicit as clicking a server-issued choice.
            choice_number=None
            if "?" not in request.message:
                match=re.fullmatch(r"(?:option|choice|number|select option|add option)\s+([1-9]|one|two|three)",intent)
                if match:
                    choice_number=parse_number(match.group(1))
                else:
                    ordinal=re.fullmatch(r"(?:the )?(first|second|third)(?: one| option)?",intent)
                    if ordinal:
                        choice_number={"first":1,"second":2,"third":3}[ordinal.group(1)]
            trace=[]
            order=None
            mode="deterministic"
            planner_status="not_needed" if affirmation(request.message) or rejection(request.message) else "not_configured"
            provider_usage=ProviderUsage()
            def tool(name,*args):
                started=time.perf_counter()
                if on_event:
                    on_event('tool',{'name':name,'status':'running','summary':'Running'})
                try:
                    result=getattr(self.facade,name)(user,*args)
                    trace.append(ToolTrace(name=name,status="success",summary="Completed",
                                           latency_ms=round((time.perf_counter()-started)*1000)))
                    if on_event:
                        on_event("tool",trace[-1].model_dump(mode="json"))
                    return result
                except CartError as exc:
                    trace.append(ToolTrace(name=name,status="error",summary=exc.code,
                                           latency_ms=round((time.perf_counter()-started)*1000)))
                    if on_event:
                        on_event("tool",trace[-1].model_dump(mode="json"))
                    raise
            def preview():
                p=tool("preview_order")
                state["pending"]={"confirmation_id":p.confirmation_id,"stage":1,"expires_at":p.expires_at,"cart_revision":p.cart.revision}
                return self._preview_text(p.cart,p.requires_extra_confirmation)
            def cart_after_edit():
                cart=tool("view_cart")
                if not cart.items:
                    return "Your cart is empty."
                if not cart.checkout_ready:
                    return "Your cart needs to be adjusted before checkout: "+"; ".join(i.message for i in cart.issues)
                return preview()
            pending=state.get("pending")
            try:
                if request.selection_id or choice_number is not None:
                    # An explicit click may add exactly one server-issued choice, never place an order.
                    state.pop("pending",None)
                    state.pop("clarification_requirements",None)
                    planner_status="not_needed"
                    cart=tool("view_cart")
                    options=(choices or {}).get("options",[])
                    selected=(next((c for c in options if c["selection_id"]==request.selection_id),None)
                              if request.selection_id else options[choice_number-1] if choice_number<=len(options) else None)
                    if not choices or choices["expires_at"]<=time.time() or choices["cart_revision"]!=cart.revision:
                        text="That suggestion is no longer current. Ask for fresh suggestions before adding food."
                    elif not selected:
                        state["choices"]=choices
                        text=f"Please choose one of the current {len(options)} suggestions. Nothing has been added to your cart."
                    else:
                        req=Requirements.model_validate(choices["requirements"])
                        tool("add_to_cart",ToolAddInput(dish_id=selected["dish_id"],quantity=selected["quantity"],requirements=req),cart.revision)
                        text=cart_after_edit()
                elif choices and intent in ("that one","this one","that","this","it","add it","order it"):
                    state.pop("pending",None)
                    planner_status="not_needed"
                    cart=tool("view_cart")
                    if choices["expires_at"]>time.time() and choices["cart_revision"]==cart.revision:
                        state["choices"]=choices
                        if browse_context:
                            state["browse_context"]=browse_context
                        text="Which suggestion do you mean? Choose option 1, 2 or 3. Nothing has been added to your cart."
                    else:
                        text="Those suggestions expired. Ask for fresh suggestions."
                elif (lookup:=tracking_intent(request.message)) is not None:
                    # A status lookup never becomes a food order or cart edit, even
                    # when another conversational prompt is outstanding.
                    state.pop("pending",None)
                    state.pop("clarification_requirements",None)
                    planner_status="not_needed"
                    if lookup.action=="clarify":
                        text=lookup.question
                    else:
                        text,order=self._execute(lookup,state,tool,user,cart_after_edit)
                elif usual_choice and "?" not in request.message and normalized(request.message) in ("clear","clear it","clear cart","clear the cart","clear my cart","review","review it","review cart","review the cart","review my cart"):
                    state.pop("pending",None)
                    state.pop("clarification_requirements",None)
                    planner_status="not_needed"
                    if usual_choice["expires_at"]<=time.time():
                        text="That cart choice has expired. Say order my usual again or review your current cart."
                    elif normalized(request.message).startswith("clear"):
                        # Compare the revision inside the write transaction, not in a prior read.
                        tool("clear_cart",usual_choice["cart_revision"])
                        text="Your cart has been cleared. Say order my usual to preview your preferred dish."
                    else:
                        text="Here is your current cart, not your usual: "+cart_after_edit()
                elif usual_offer and (usual_order_request or (usual_offer["stage"]=="quantity" and quantity_match)):
                    state.pop("pending",None)
                    state.pop("clarification_requirements",None)
                    planner_status="not_needed"
                    cart=tool("view_cart")
                    if usual_offer["expires_at"]<=time.time() or cart.revision!=usual_offer["cart_revision"]:
                        text="Your usual suggestion is no longer current. Say my usual again for a fresh suggestion."
                    elif cart.items:
                        state["usual_cart_choice"]={"cart_revision":cart.revision,"expires_at":time.time()+300}
                        text="Your cart already contains food. Would you like to review or clear it before ordering your usual?"
                    elif usual_order_request:
                        usual_offer["stage"]="quantity"
                        state["usual_offer"]=usual_offer
                        text="How many portions of your usual would you like to order?"
                    else:
                        quantity=parse_number(quantity_match.group(1))
                        if quantity is None:
                            state["usual_offer"]=usual_offer
                            text="Please choose between 1 and 100 portions of your usual."
                        else:
                            tool("add_to_cart",ToolAddInput(dish_id=usual_offer["dish_id"],quantity=quantity),cart.revision)
                            text=cart_after_edit()
                elif normalized(request.message) in ("clear","clear it","review","review it"):
                    state.pop("pending",None)
                    planner_status="not_needed"
                    text="Do you mean your cart? Say clear cart to empty it, or checkout to review it."
                elif affirmation(request.message):
                    if not pending:
                        cart=tool("view_cart")
                        text=("There is no active order preview. Your cart is still available. Select Review order or type checkout to see a fresh preview, then confirm."
                              if cart.items else "There is no active order preview. What would you like to order?")
                    else:
                        result=tool("place_order",pending["confirmation_id"])
                        if result.status=="ADDITIONAL_CONFIRMATION_REQUIRED":
                            state["pending"]={"confirmation_id":result.confirmation_id,"stage":2,"expires_at":result.expires_at,"cart_revision":result.cart.revision}
                            text=f"Your total is INR {result.cart.total}. This exceeds INR 2,000. Please confirm again with yes to place it."
                        else:
                            state.pop("pending",None)
                            order=result.order
                            state["last_order_id"]=result.order_id
                            text=f"Order placed successfully! Order ID: {result.order_id}. You can ask me to track it."
                elif rejection(request.message):
                    state.pop("pending",None)
                    state.pop("clarification_requirements",None)
                    text="Okay, no order placed. Your cart remains available."
                elif total_intent(request.message):
                    planner_status="not_needed"
                    text,order=self._execute(Plan(action="view"),state,tool,user,cart_after_edit)
                elif delta is not None:
                    state.pop("pending",None)
                    planner_status="not_needed"
                    cart=tool("view_cart")
                    if len(cart.items)!=1:
                        text="Which dish should I change? Name the dish and its desired quantity. Nothing was changed."
                    elif delta==0 or not 0<=cart.items[0].quantity+delta<=100:
                        text="Choose a quantity between 0 and 100. Nothing was changed."
                    else:
                        line=cart.items[0]
                        quantity=line.quantity+delta
                        if quantity==0:
                            tool("remove_from_cart",line.dish.id,cart.revision)
                        else:
                            tool("set_cart_quantity",line.dish.id,quantity,cart.revision,Requirements())
                        text=cart_after_edit()
                elif edit_choice and normalized(request.message)=="cancel edit":
                    state.pop("pending",None)
                    planner_status="not_needed"
                    text="Cart edit cancelled. Nothing was changed."
                elif edit_choice and not explicit_edit_request(request.message) and not re.match(r"^(?:please\s+)?(?:order|add|get me|suggest|show|search|find|clear|empty|checkout|review|track|cancel)\b",normalized(request.message)):
                    # A bare dish name answers the outstanding cart-edit question, not a new order.
                    state.pop("pending",None)
                    planner_status="not_needed"
                    if edit_choice["expires_at"]<=time.time():
                        text="That cart edit expired. Please restate the edit you want."
                    elif "?" in request.message or len(normalized(request.message))>160:
                        state["edit_choice"]=edit_choice
                        text="Please name the cart dish you want to edit, or say cancel edit."
                    else:
                        plan=Plan.model_validate(edit_choice["plan"]).model_copy(update={"query":normalized(request.message)})
                        text,order=self._execute(plan,state,tool,user,cart_after_edit,edit_choice["cart_revision"])
                else:
                    # Never interpret mixed or ambiguous messages as confirmation.
                    state.pop("pending",None)
                    rules=getattr(self.planner,"rules",self.planner)
                    contextual_browse=False
                    if browse_context and not re.search(r"\b(?:order|add|get me|buy|checkout|clear|cancel|remove|swap|replace|make|change|set)\b",intent):
                        candidate=rules.plan(request.message)
                        if candidate.action in ("search","order","clarify") and (candidate.query or candidate.cuisine or candidate.requirements!=Requirements() or candidate.min_spice is not None or candidate.max_spice is not None):
                            prior=Plan.model_validate(browse_context)
                            if not candidate.query and not candidate.cuisine:
                                candidate=candidate.model_copy(update={"query":prior.query,"cuisine":prior.cuisine})
                            if candidate.min_spice is None and candidate.max_spice is None:
                                candidate=candidate.model_copy(update={"min_spice":prior.min_spice,"max_spice":prior.max_spice})
                            plan=self._merge_clarification(candidate.model_copy(update={"action":"search"}),prior.requirements)
                            contextual_browse=True
                            planner_status="not_needed"
                    if contextual_browse:
                        pass
                    elif intent in ("reorder yesterday's meal","suggest cheaper food"):
                        plan=rules.plan(request.message)
                        planner_status="not_needed"
                    elif hasattr(self.planner,"plan_with_telemetry"):
                        plan,mode,planner_status,provider_usage=self.planner.plan_with_telemetry(request.message,state.get("messages",[]),user.profile,actor_id=user.id)
                    elif hasattr(self.planner,"plan_with_diagnostics"):
                        plan,mode,planner_status=self.planner.plan_with_diagnostics(request.message,state.get("messages",[]),user.profile)
                    elif hasattr(self.planner,"plan_with_history"):
                        plan,mode=self.planner.plan_with_history(request.message,state.get("messages",[]),user.profile)
                        planner_status="provider_ok" if mode=="llm" else "fallback"
                    else:
                        plan=self.planner.plan(request.message)
                    if browse and plan.action=="order":
                        plan=plan.model_copy(update={"action":"search"})
                    if plan.action=="clarify":
                        previous=state.get("clarification_requirements")
                        if previous:
                            plan=self._merge_clarification(plan,Requirements.model_validate(previous))
                        state["clarification_requirements"]=plan.requirements.model_dump(mode="json")
                        if browse or contextual_browse:
                            state["browse_context"]=plan.model_dump(mode="json")
                        text=plan.question or "What type of food would you like?"
                    else:
                        saved=state.pop("clarification_requirements",None)
                        if saved and plan.action in ("order","search","meal_suggestion","weather_suggestion"):
                            plan=self._merge_clarification(plan,Requirements.model_validate(saved))
                        if (browse or contextual_browse) and plan.action=="search":
                            state["browse_context"]=plan.model_dump(mode="json")
                        text,order=self._execute(plan,state,tool,user,cart_after_edit)
            except CartError as exc:
                state.pop("pending",None)
                text=exc.message+". No new order was placed."
            cart=self.facade.view_cart(user)
            history=state.get("messages",[])
            history.extend([{"role":"user","text":request.message},{"role":"assistant","text":text}])
            state["messages"]=history[-20:]
            self.repo.save(user.id,convo,state)
            pending=state.get("pending")
            if pending and (pending["expires_at"]<=time.time() or pending.get("cart_revision",cart.revision)!=cart.revision):
                pending=None
            return ChatReply(conversation_id=convo.id,text=text,cart=cart,order=order,trace=trace,
                             confirmation_required=bool(pending),confirmation_stage=pending["stage"] if pending else None,
                             confirmation_expires_at=pending["expires_at"] if pending else None,mode=mode,planner_status=planner_status,provider_usage=provider_usage,suggestions=self._active_choices(state,cart))

    def history(self,user:Account,conversation_id:str) -> ChatHistory:
        with self._locks[hash(user.id)%len(self._locks)]:
            try:
                convo=self.repo.open(user.id,conversation_id)
            except KeyError:
                raise CartError("conversation_not_found","Conversation not found",404)
            pending=convo.state.get("pending")
            cart=self.facade.view_cart(user)
            stage=pending["stage"] if pending and pending["expires_at"]>time.time() and pending.get("cart_revision",cart.revision)==cart.revision and cart.checkout_ready else None
            last_order=None
            if convo.state.get("last_order_id"):
                try:
                    last_order=self.facade.track_order(user,convo.state["last_order_id"])
                except CartError:
                    pass
            return ChatHistory(conversation_id=convo.id,messages=convo.state.get("messages",[]),
                               confirmation_stage=stage,confirmation_expires_at=pending["expires_at"] if stage else None,
                               cart=cart,last_order=last_order,suggestions=self._active_choices(convo.state,cart))

    @staticmethod
    def _active_choices(state,cart):
        batch=state.get("choices") or {}
        if batch.get("expires_at",0)<=time.time() or batch.get("cart_revision")!=cart.revision:
            return []
        return batch.get("options",[])

    @staticmethod
    def _merge_clarification(plan:Plan,previous:Requirements) -> Plan:
        current=plan.requirements
        def cap(a,b):
            return min(a,b) if a is not None and b is not None else a if b is None else b
        diet=previous.diet or current.diet
        if previous.diet and current.diet and previous.diet!=current.diet:
            # Prefer the stricter diet rather than relax a prior user request.
            rank={"nonveg":0,"eggetarian":1,"veg":2,"jain":3}
            diet=max((previous.diet,current.diet),key=rank.get)
        req=Requirements(diet=diet,exclude_allergens=sorted(set(previous.exclude_allergens+current.exclude_allergens)),
                         max_total=cap(previous.max_total,current.max_total),
                         max_eta_minutes=cap(previous.max_eta_minutes,current.max_eta_minutes))
        return plan.model_copy(update={"requirements":req})

    @staticmethod
    def _preview_text(cart,high):
        lines=", ".join(f"{i.quantity} x {i.dish.name}" for i in cart.items)
        extra=" A second confirmation will be required because the total exceeds INR 2,000." if high else ""
        return f"Cart preview: {lines}. Total INR {cart.total}; ETA about {cart.eta_minutes} minutes. Reply yes or confirm the order, or say no to decline."+extra

    @staticmethod
    def _dish_matches(dishes, target):
        if not target:
            return list(dishes)
        target=re.sub(r"^the\s+","",normalized(target))
        exact=[d for d in dishes if target in (d.id.casefold(),d.name.casefold())]
        return exact or [d for d in dishes if re.search(r"\b"+re.escape(target)+r"\b",d.name.casefold())]

    def _execute(self,plan,state,tool,user,cart_after_edit,expected_edit_revision=None):
        order=None
        if plan.action=="view":
            cart=tool("view_cart")
            return (f"Your cart has {sum(i.quantity for i in cart.items)} items, total INR {cart.total}." if cart.items else "Your cart is empty."),None
        if plan.action=="preview":
            return cart_after_edit(),None
        if plan.action=="clear":
            tool("clear_cart")
            return "Your cart has been cleared.",None
        if plan.action in ("track","cancel"):
            order_id=plan.order_id or state.get("last_order_id")
            if not order_id and plan.action=="track":
                # Auto-select only an unambiguous, authenticated account history.
                history=tool("list_orders",2).orders
                if len(history)==1:
                    order_id=history[0].order_id
                elif not history:
                    return "You have no placed orders yet. Your Orders will show new orders after confirmation.",None
            if not order_id:
                return "Which order ID would you like me to use? Copy it from Your Orders.",None
            order=tool("track_order" if plan.action=="track" else "cancel_order",order_id)
            state["last_order_id"]=order.order_id
            text=f"Order {order.order_id}: {order.status}."
            if order.status=="DELIVERED":
                text+=" Your demo order has been delivered."
            elif order.status=="CANCELLED":
                text+=" Your order is cancelled."
            elif plan.action=="track":
                text+=f" Original estimated delivery time: about {order.snapshot.cart.eta_minutes} minutes. Demo tracking uses an accelerated simulator."
            return text,order
        if plan.action in ("usual","reorder_usual"):
            catalogue=self.facade.catalogue.catalogue
            history=tool("list_orders",100).orders
            choices=usual_dishes(history,user.profile,catalogue)
            if not choices:
                return "I don't have any completed orders that match your current food profile. What would you like to try?",None
            if plan.action=="usual":
                dish=choices[0]
                restaurant=catalogue.restaurants[dish.restaurant_id]
                cart=tool("view_cart")
                state["usual_offer"]={"dish_id":dish.id,"cart_revision":cart.revision,"expires_at":time.time()+300,"stage":"offered"}
                return f"Your usual is {dish.name} from {restaurant.name}, currently INR {dish.price}. Say order it to choose portions, or order my usual to preview one portion.",None
            cart=tool("view_cart")
            if cart.items:
                state["usual_cart_choice"]={"cart_revision":cart.revision,"expires_at":time.time()+300}
                return "Your cart already contains food. Would you like to review or clear it before ordering your usual?",None
            for dish in choices:
                try:
                    tool("add_to_cart",ToolAddInput(dish_id=dish.id,restaurant_id=dish.restaurant_id,
                                                   quantity=1,requirements=plan.requirements),cart.revision)
                    return cart_after_edit(),None
                except CartError:
                    continue
            return "Your usual is not currently eligible. What else would you like to try?",None
        if plan.action in ("quantity","remove","swap"):
            cart=tool("view_cart")
            if expected_edit_revision is not None and cart.revision!=expected_edit_revision:
                return "Your cart changed since that question. Please restate the edit.",None
            if not cart.items:
                return "Your cart is empty. Which dish would you like to add before editing it?",None
            matches=self._dish_matches([line.dish for line in cart.items],plan.query)
            if len(matches)!=1:
                state["edit_choice"]={"plan":plan.model_dump(mode="json"),"cart_revision":cart.revision,"expires_at":time.time()+300}
                names="; ".join(f"{line.dish.name} ({line.dish.id})" for line in cart.items)
                return f"Which cart dish should I edit? {names}. Reply with its name or ID, or say cancel edit.",None
            original=matches[0]
            if plan.action=="quantity":
                tool("set_cart_quantity",original.id,plan.quantity,cart.revision,plan.requirements)
                return cart_after_edit(),None
            if plan.action=="remove":
                if plan.requirements!=Requirements():
                    return "Please request the item removal separately from new dietary or budget restrictions.",None
                tool("remove_from_cart",original.id,cart.revision)
                return cart_after_edit(),None
            menu=tool("get_menu",original.restaurant_id)
            choices=[x.dish for x in menu.items if x.dish.id!=original.id
                     and (plan.max_spice is None or (x.dish.spice_level<original.spice_level and x.dish.spice_level<=plan.max_spice))]
            if plan.replacement_query:
                choices=self._dish_matches(choices,plan.replacement_query)
            elif plan.max_spice is None:
                return "Which replacement dish would you like? Say swap the dish for a named replacement.",None
            for replacement in choices:
                try:
                    tool("swap_cart_item",SwapItem(from_dish_id=original.id,to_dish_id=replacement.id,requirements=plan.requirements),cart.revision)
                    return cart_after_edit(),None
                except CartError as exc:
                    if exc.code=="cart_changed":
                        raise
                    continue
            # A named replacement may switch restaurants only when replacing
            # the sole cart line. The existing atomic swap validates the entire
            # resulting cart, including its original constraints and revision.
            if plan.replacement_query and len(cart.items)==1:
                rows=tool("search_restaurants",SearchFilters(query=plan.replacement_query,limit=100)).restaurants
                candidates=self._dish_matches([item.dish for row in rows for item in row.suggested_dishes
                    if item.dish.restaurant_id!=original.restaurant_id and (plan.max_spice is None or item.dish.spice_level<original.spice_level and item.dish.spice_level<=plan.max_spice)],plan.replacement_query)
                for replacement in candidates:
                    try:
                        tool("swap_cart_item",SwapItem(from_dish_id=original.id,to_dish_id=replacement.id,requirements=plan.requirements),cart.revision)
                        restaurant=self.facade.catalogue.catalogue.restaurants[replacement.restaurant_id]
                        return f"Swapped to {replacement.name} from {restaurant.name}. "+cart_after_edit(),None
                    except CartError as exc:
                        if exc.code=="cart_changed":
                            raise
            return "I found no matching replacement that meets your cart constraints. Your cart is unchanged. Would you like to try another dish?",None
        meal=None
        weather_requested=plan.action=="weather_suggestion"
        weather=None
        if weather_requested:
            meal=current_meal()
            plan=plan.model_copy(update={"action":"search","query":None})
        if plan.action=="meal_suggestion":
            meal=current_meal() if plan.query=="now" else plan.query
            plan=plan.model_copy(update={"action":"search","query":None})
        if plan.action not in ("search","order"):
            return "What type of food would you like?",None

        req=plan.requirements
        cart=tool("view_cart")
        caps=[x for x in (user.profile.budget,req.max_total,cart.limits.max_total) if x is not None]
        max_total=min(caps) if caps else None
        remaining=max_total-cart.total if max_total is not None else None
        if remaining is not None and remaining<plan.quantity:
            return "The current budget cannot cover that quantity. Would you like to reduce the quantity?",None
        exclusions=sorted(set(req.exclude_allergens+cart.limits.exclude_allergens))
        if len(exclusions)>50:
            return "There are too many allergy restrictions to verify safely. Please review your requirements.",None
        _, unknown = allergens_for(user.profile.allergens + exclusions)
        if unknown:
            return ("The catalogue cannot verify these allergy entries: " +
                    ", ".join(sorted(x.replace("_", " ") for x in unknown)) +
                    ". Check your Food profile or request for typing mistakes. Keep any real allergies saved; I cannot safely recommend food while they are unverified."),None
        filters=SearchFilters(query=plan.query,cuisine=plan.cuisine,diet=req.diet,
            exclude_allergens=exclusions,
            max_price=remaining//plan.quantity if remaining is not None else None,
            max_eta_minutes=req.max_eta_minutes,min_spice=plan.min_spice,max_spice=plan.max_spice,
            limit=100,sort_by="price" if max_total is not None else "rating")
        # Every recommendation and order search observes existing cart limits.
        rank={"nonveg":0,"eggetarian":1,"veg":2,"jain":3}
        diets=cart.limits.diets+([req.diet] if req.diet else [])
        eta_caps=[x for x in (req.max_eta_minutes,cart.limits.max_eta_minutes) if x is not None]
        filters=filters.model_copy(update={"diet":max(diets,key=rank.get) if diets else None,
            "max_eta_minutes":min(eta_caps) if eta_caps else None,"sort_by":"rating" if meal else filters.sort_by})
        rows=tool("search_restaurants",filters).restaurants
        candidates=[(r.restaurant,item) for r in rows for item in r.suggested_dishes
                    if cart.restaurant_id is None or r.restaurant.id==cart.restaurant_id]
        # A dish-name request must not auto-add unrelated food merely because a
        # restaurant name contains that word (e.g. a dessert shop named Dosa Hub).
        if plan.query and self._dish_matches(self.facade.catalogue.catalogue.dishes.values(),plan.query):
            matching_ids={d.id for d in self._dish_matches([item.dish for _,item in candidates],plan.query)}
            candidates=[pair for pair in candidates if pair[1].dish.id in matching_ids]
        alternative=False
        related=False
        if not candidates and (plan.query or plan.cuisine) and not meal:
            # First try a related main ingredient, then broader options. The only
            # relaxed fields are food selectors; all hard filters stay unchanged.
            # Alternatives are always read-only until explicitly selected.
            ingredients={"chicken","paneer","mutton","fish","prawn","egg","tofu","mushroom","soya"}
            query_tokens=re.findall(r"[a-z]+",(plan.query or "").casefold())
            anchor=next((token for token in query_tokens if token in ingredients),None)
            if anchor and len(query_tokens)>1:
                related_rows=tool("search_restaurants",filters.model_copy(update={"query":anchor,"cuisine":None})).restaurants
                candidates=[(r.restaurant,item) for r in related_rows for item in r.suggested_dishes
                            if (cart.restaurant_id is None or r.restaurant.id==cart.restaurant_id)
                            and anchor in re.findall(r"[a-z]+",item.dish.name.casefold())]
                related=bool(candidates)
            if not candidates:
                alternative_rows=tool("search_restaurants",filters.model_copy(update={"query":None,"cuisine":None})).restaurants
                candidates=[(r.restaurant,item) for r in alternative_rows for item in r.suggested_dishes
                            if cart.restaurant_id is None or r.restaurant.id==cart.restaurant_id]
            alternative=bool(candidates)
            if alternative:
                # Prioritize distinct named dishes so three variants of one dish
                # do not obscure other choices; retain the search's ranked order.
                unique=[];duplicate=[];names=set()
                for pair in candidates:
                    name=pair[1].dish.name.split(" (")[0].casefold()
                    if name in names:duplicate.append(pair)
                    else:names.add(name);unique.append(pair)
                candidates=unique+duplicate
        if not candidates:
            if plan.quantity>1 and max_total:
                return f"I cannot find {plan.quantity} portions in your delivery city that meet your INR {max_total} budget and other restrictions. Nothing was added. Would fewer portions or a different dish work?",None
            if max_total is not None:
                return f"I couldn't find an eligible dish in your delivery city within your INR {max_total} budget and other restrictions. Nothing was added. Would you like to try a different dish or budget?",None
            return "I couldn't find that food in your delivery city within your diet, allergen and delivery constraints. Nothing was added. Would you like a different dish?",None
        if plan.action=="search" or alternative:
            label=("I couldn't find an exact match within your restrictions. Here are eligible alternatives (different dishes)"
                   if alternative else "Here are some eligible options")
            if related:
                label+=" with a similar main ingredient"
            elif alternative and plan.cuisine:
                label+=" outside the requested cuisine"
            if meal:
                if weather_requested:
                    weather=self.weather.get(user.profile.city)
                ranker=(lambda name:weather_rank(name,weather.kind)) if weather and weather.kind!="mild" else (lambda name:meal_rank(name,meal))
                candidates.sort(key=lambda pair:(ranker(pair[1].dish.name),-pair[1].dish.rating,pair[1].eta_minutes,pair[1].dish.price,pair[1].dish.id))
                unique=[]
                names=set()
                for pair in candidates:
                    name=pair[1].dish.name.split(" (")[0].casefold()
                    if name not in names:
                        names.add(name);unique.append(pair)
                preferred=[p for p in unique if ranker(p[1].dish.name)<99]
                candidates=preferred or unique
                label=f"Suggestions for {meal}" if preferred else f"No preferred {meal} dishes match; other eligible options"
                if weather_requested:
                    if weather:
                        context=f"{user.profile.city} {round(weather.temperature)}°C, {weather.kind} conditions (Open-Meteo, CC BY 4.0)"
                        label=context+" — "+("Weather-inspired picks" if preferred and weather.kind!="mild" else "Eligible picks for "+meal if preferred else "Other eligible options")
                    else:
                        label="Weather unavailable — "+label
            # Bind choices to this user-owned conversation and the exact cart revision.
            picks=[DishChoice(selection_id=uuid.uuid4().hex,dish_id=i.dish.id,name=i.dish.name,restaurant=r.name,
                price=i.dish.price,quantity=plan.quantity,eta_minutes=i.eta_minutes,veg_type=i.dish.veg_type) for r,i in candidates[:3]]
            state["choices"]={"options":[p.model_dump(mode="json") for p in picks],"requirements":req.model_dump(mode="json"),
                              "cart_revision":cart.revision,"expires_at":time.time()+300}
            options="; ".join(f"{n}. {p.name} from {p.restaurant}, INR {p.price*p.quantity}, {p.eta_minutes} min" for n,p in enumerate(picks,1))
            credit=" Weather data from Open-Meteo (https://open-meteo.com/en/license)." if weather else ""
            return f"{label}: {options}. Which would you like? Select a dish or say option 1, 2 or 3. Nothing has been added to your cart."+credit,None
        for restaurant,item in candidates:
            try:
                tool("add_to_cart",ToolAddInput(dish_id=item.dish.id,restaurant_id=restaurant.id,
                                               quantity=plan.quantity,requirements=req))
                return cart_after_edit(),None
            except CartError:
                continue
        return "I couldn't add a dish that satisfies all of your current cart restrictions. Would you like to change the selection?",None
