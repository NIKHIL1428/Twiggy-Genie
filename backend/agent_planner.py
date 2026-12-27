"""A conservative, deterministic food-intent parser for offline operation."""
import re
from .agent_models import Plan
from .cart import Requirements
from .hinglish import rewrite_hinglish
from .meal_context import requested_meal
from .weather_context import requested_weather

NUMBER_WORDS={"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,
              "ek":1,"do":2,"teen":3,"char":4,"paanch":5}
CUISINES=("north indian","south indian","chinese","biryani","street food","healthy","desserts","seafood")
ALLERGENS=("peanut","peanuts","groundnuts","tree nuts","nuts","dairy","milk","egg","eggs","gluten","wheat","soy","soya","shellfish","prawns","shrimp")
AFFIRMATIVES={"yes","yes please","yes, please","confirm","confirm order","confirm the order","confirm my order",
              "please confirm the order","please confirm my order","confirm the order please","confirm my order please",
              "confirm the order, please","confirm my order, please","yes confirm the order","yes, confirm the order",
              "yes confirm my order","yes, confirm my order","place the order","place order","place my order",
              "please place the order","please place my order","place the order please",
              "haan","ha","han","haan please","haan kar do","kar do","confirm karo","order confirm karo","order confirm kar do","haan order confirm kar do"}
NEGATIVES={"no","no thanks","not now","don't order","do not order","nahi","nahin","order mat karo","nahi order mat karo","cancel confirmation"}

def normalized(text:str) -> str:
    return re.sub(r"\s+"," ",text.strip().casefold().rstrip(" .!?"))

def affirmation(text:str) -> bool:
    # Whole-message allowlist only: a confirmation question is not an approval.
    return "?" not in text and normalized(text) in AFFIRMATIVES

def rejection(text:str) -> bool:
    return normalized(text) in NEGATIVES

def intent_text(text:str)->str:
    return rewrite_hinglish(re.sub(r"^(?:actually|please)[, ]+", "", normalized(text)))

def browse_intent(text:str)->bool:
    s=intent_text(text)
    return bool(re.search(r"\b(?:recommend|suggest|show|search|find|options)\b",s) and not re.search(r"\b(?:order|add|get me)\b",s))

def relative_quantity(text:str):
    if "?" in text:
        return None
    m=re.fullmatch(r"(add|remove) (\d+|"+"|".join(NUMBER_WORDS)+r")(?: (?:more|less|portion|portions|serving|servings))?",intent_text(text))
    if not m:
        return None
    n=parse_number(m.group(2))
    return 0 if n is None else n if m.group(1)=="add" else -n

def total_intent(text:str)->bool:
    return bool(re.fullmatch(r"(?:how much is (?:the |my )?total|what(?: is|'s) (?:the |my )?total|(?:cart |order )?total|how much is (?:my|the) cart)",intent_text(text)))

def explicit_edit_request(text:str)->bool:
    return bool(relative_quantity(text) is not None or re.match(r"^(?:(?:don't|do not|never)\s+)?(?:make|change|set|quantity|swap|replace|remove|delete)\b",intent_text(text)))

def tracking_intent(text:str) -> Plan|None:
    """Recognize existing-order lookups before food interpretation or model calls."""
    s=intent_text(text)
    ids=list(dict.fromkeys("O-"+m[2:] for m in re.findall(r"\bo-[a-f0-9]{32}\b",s)))
    if len(ids)>1:
        return Plan(action="clarify",question="Please provide one order ID to track.")
    # An explicit cancellation remains separate from a read-only lookup.
    cancel=re.fullmatch(r"(?:please )?cancel (?:my |the )?order(?: (?:id )?o-[a-f0-9]{32})?(?: please)?",s)
    if cancel and "?" not in text:
        return Plan(action="cancel",order_id=ids[0] if ids else None)
    if re.search(r"\bcancel\b.*\border\b",s) and not ids:
        return Plan(action="clarify",question="To cancel an order, say cancel order followed by its ID. No order has been cancelled.")
    if ids:
        return Plan(action="track",order_id=ids[0])
    if re.fullmatch(r"(?:order(?: id)?[: ]+)?o-[a-z0-9-]+",s):
        return Plan(action="clarify",question="Please copy the full order ID from Your Orders.")
    if (s in ("where is my food","where is my delivery","how much time will it take","how long will it take")
        or re.search(r"\b(?:track|status|where is)\b.*\border\b|\border\b.*\bstatus\b",s)
        or re.search(r"\b(?:already|previously)\s+(?:ordered|placed an order)\b|\b(?:existing|previous|last) order\b",s)
        or re.search(r"\b(?:when|how (?:much|long|soon)|what time)\b.*\b(?:deliver\w*|arriv\w*|reach)\b",s)
        or re.search(r"\b(?:my order|my food|my delivery)\b.*\b(?:eta|arriv\w*|deliver\w*|where|how long)\b",s)):
        return Plan(action="track")
    return None


def parse_number(value:str) -> int|None:
    if value.isdigit():
        number=int(value)
    else:
        number=NUMBER_WORDS.get(value,0)
    return number if 1<=number<=100 else None

def parse_requirements(text:str) -> Requirements:
    s=rewrite_hinglish(normalized(text))
    budget=re.search(r"(?:under|below|less than|up to|within|budget(?: of)?|max(?:imum)?)\s*(?:rs\.?|inr|\u20b9)?\s*(\d[\d,]*)(?!\d)(?!\s*(?:minutes?|mins?))",s)
    eta=re.search(r"(?:in|within|under|arrives? in|max(?:imum)?)\s*(\d+)\s*(?:minutes?|mins?)",s)
    max_total=int(budget.group(1).replace(",","")) if budget else None
    max_eta=int(eta.group(1)) if eta else None
    max_total=max_total if max_total is not None and 1<=max_total<=100000 else None
    max_eta=max_eta if max_eta is not None and 1<=max_eta<=240 else None
    diet=None
    if re.search(r"\bjain\b",s): diet="jain"
    elif re.search(r"\beggetarian\b",s): diet="eggetarian"
    elif re.search(r"\bnon[- ]?veg(?:etarian)?\b",s): diet="nonveg"
    elif re.search(r"\b(?:veg|vegetarian)\b",s): diet="veg"
    allergens=[]
    markers=list(re.finditer(r"\b(allergic to|allergy to|allergies to|without|avoid|no)\s+",s))
    for i,marker in enumerate(markers):
        segment=s[marker.end():markers[i+1].start() if i+1<len(markers) else len(s)]
        segment=re.split(r"[.;]",segment,maxsplit=1)[0]
        found=[]
        for name in ALLERGENS:
            if re.match(r"^(?:any\s+)?"+re.escape(name)+r"\b",segment) or re.search(r"(?:,|\band\b)\s*"+re.escape(name)+r"\b",segment):
                found.append(name)
        allergens.extend(found)
        # Each explicit allergy marker is evaluated independently; a known allergy
        # elsewhere in the sentence must not hide an unknown one.
        if marker.group(1) in ("allergic to","allergy to","allergies to"):
            for part in re.split(r",|\band\b",segment):
                item=part.strip()
                if not item or re.match(r"(?:i\b|i'm\b|my\b|please\b|under\b|within\b|order\b)",item):
                    continue
                if not any(re.match(r"^(?:any\s+)?"+re.escape(name)+r"\b",item) for name in ALLERGENS):
                    allergens.append(item)
    return Requirements(diet=diet,exclude_allergens=sorted(set(allergens)),max_total=max_total,max_eta_minutes=max_eta)

class RulePlanner:
    def __init__(self,dish_names:list[str],restaurant_names:list[str]|None=None):
        self.names=sorted({n.split(" (")[0].casefold() for n in dish_names},key=len,reverse=True)
        self.restaurants=sorted({n.casefold() for n in (restaurant_names or [])},key=len,reverse=True)

    def plan(self,text:str) -> Plan:
        s=intent_text(text)
        if explicit_edit_request(text):
            s=re.sub(r"^please\s+","",s)
        req=parse_requirements(s)
        if s=="reorder yesterday's meal":
            return Plan(action="clarify",question="Which dish from yesterday would you like to reorder? Check Your Orders for its name.",requirements=req)
        if s=="suggest cheaper food":
            return Plan(action="clarify",question="What is your maximum budget for cheaper food suggestions?",requirements=req)
        if explicit_edit_request(text) and re.match(r"^(?:don't|do not|never)\b",s):
            return Plan(action="clarify",question="No edit was made. What would you like to do with your cart?",requirements=req)
        if s in ("my usual","what is my usual","what's my usual","suggest my usual"):
            return Plan(action="usual",requirements=req)
        if re.fullmatch(r"(?:order|get me|reorder|add) (?:my )?usual(?: food| meal)?",s):
            return Plan(action="reorder_usual",requirements=req)
        if total_intent(text) or re.search(r"\b(?:view|show|check)\b.*\bcart\b",s) or s in ("cart","my cart"):
            return Plan(action="view")
        if s in ("checkout","check out","preview order","show order preview","review order"):
            return Plan(action="preview")
        if s in ("clear cart","empty cart","remove everything","clear my cart"):
            return Plan(action="clear")
        existing_order=tracking_intent(text)
        if existing_order:
            return existing_order
        edit_prefix=re.match(r"^(?:make|change|set|quantity|swap|replace|remove|delete)\b",s)
        if edit_prefix and "?" in text:
            return Plan(action="clarify",question="Which cart edit would you like to make? State the change directly.",requirements=req)
        if re.fullmatch(r"(?:make|change) (?:it|this|that) (?:less spicy|mild)",s):
            return Plan(action="swap",max_spice=2,requirements=req)
        amount_words=r"\d+|"+"|".join(NUMBER_WORDS)
        num=re.fullmatch(r"(?:make|change|set)\s+(?:the\s+)?(.{1,160}?)\s+(?:quantity\s+)?(?:to\s+)?("+amount_words+r")(?:\s+(?:portions?|servings?))?(?:\s+(?:under|within|below|no|without|avoid|allergic to)\b.*)?",s)
        if num:
            q=parse_number(num.group(2))
            target=None if num.group(1) in ("it","this","that","quantity","to") else num.group(1)
            return Plan(action="quantity",query=target,quantity=q,requirements=req) if q else Plan(action="clarify",question="How many portions would you like?",requirements=req)
        num=re.fullmatch(r"(?:quantity(?: to)?|change to)\s+("+amount_words+r")",s)
        if num:
            q=parse_number(num.group(1))
            return Plan(action="quantity",quantity=q,requirements=req) if q else Plan(action="clarify",question="How many portions would you like?",requirements=req)
        remove=re.fullmatch(r"(?:remove|delete)\s+(?:the\s+)?(.{1,160}?)(?:\s+from (?:my |the )?cart)?",s)
        if remove:
            target=remove.group(1)
            return Plan(action="remove",query=None if target in ("it","this","that","item") else target,requirements=req)
        swap=re.fullmatch(r"(?:swap|replace|change)\s+(?:the\s+)?(.{1,160}?)\s+(?:for|with|to)\s+(.{1,160})",s)
        if swap:
            target,replacement=swap.groups()
            mild=bool(re.search(r"\b(?:less spicy|mild)\b",replacement))
            if mild:
                replacement=re.sub(r"\b(?:less spicy|mild)\b","",replacement).strip()
                if replacement in ("","something","something else","one","food","a dish"):
                    replacement=None
            return Plan(action="swap",query=None if target in ("it","this","that","item") else target,
                        replacement_query=replacement,max_spice=2 if mild else None,requirements=req)
        if re.fullmatch(r"(?:swap|replace|change)(?: it)?(?: for)? (?:something )?(?:less spicy|mild)",s):
            return Plan(action="swap",max_spice=2,requirements=req)
        if edit_prefix:
            return Plan(action="clarify",question="Which cart item and change do you mean? For example, make the dosa two, or remove the dosa.",requirements=req)
        if "order from" in s or "from restaurant" in s:
            named=next((name for name in self.restaurants if re.search(r"\b"+re.escape(name)+r"\b",s)),None)
            if named:
                return Plan(action="order",query=named,requirements=req)
            return Plan(action="clarify",question="I couldn't identify that restaurant in the catalogue. Which restaurant or dish should I use?",requirements=req)
        query=None
        text_for_match=re.sub(r"\bbiryanis\b","biryani",s)
        for name in self.names:
            if re.search(r"\b"+re.escape(name)+r"\b",text_for_match):
                query=name
                break
        if query is None:
            for phrase in ("chicken biryani","paneer biryani","biryani","prawn","chicken","paneer","dosa","noodles","fried rice","salad"):
                if re.search(r"\b"+re.escape(phrase)+r"\b",text_for_match):
                    query=phrase;break
        cuisine=next((c.title() for c in CUISINES if re.search(r"\b"+re.escape(c)+r"\b",s)),None)
        if "dessert" in s: cuisine="Desserts"
        if query and cuisine=="Biryani": cuisine=None
        min_spice=3 if "spicy" in s and "less spicy" not in s and "not spicy" not in s else None
        max_spice=2 if re.search(r"\b(?:mild|less spicy|not spicy)\b",s) else None
        meal=requested_meal(s)
        if requested_weather(s) and not query and not cuisine and not any(name in s for name in self.restaurants):
            return Plan(action="weather_suggestion",requirements=req,min_spice=min_spice,max_spice=max_spice)
        if meal and not query and not cuisine and not any(name in s for name in self.restaurants):
            return Plan(action="meal_suggestion",query=meal,requirements=req,min_spice=min_spice,max_spice=max_spice)
        q=1
        amount=re.search(r"(?:\bfor\s+|\border\s+|\bget me\s+)(\d+|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch)\b",s)
        if amount:
            q=parse_number(amount.group(1))
            if q is None:
                return Plan(action="clarify",question="Please choose a quantity between 1 and 100.",requirements=req)
        actionable=bool(query or cuisine or req.diet or min_spice is not None or max_spice is not None or req.exclude_allergens or "light" in s)
        if not actionable:
            return Plan(action="clarify",requirements=req,question="What type of food or cuisine would you like?")
        browse=bool(re.search(r"\b(?:recommend|suggest|show|search|find|options)\b",s)) and not re.search(r"\b(?:order|add|get me)\b",s)
        return Plan(action="search" if browse else "order",query=query,cuisine=cuisine,quantity=q,
                    min_spice=min_spice,max_spice=max_spice,requirements=req)
