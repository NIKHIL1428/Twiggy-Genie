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
        s=rewrite_hinglish(normalized(text))
        req=parse_requirements(s)
        if s in ("my usual","what is my usual","what's my usual","suggest my usual"):
            return Plan(action="usual",requirements=req)
        if re.fullmatch(r"(?:order|get me|reorder|add) (?:my )?usual(?: food| meal)?",s):
            return Plan(action="reorder_usual",requirements=req)
        if re.search(r"\b(?:view|show|check)\b.*\bcart\b",s) or s in ("cart","my cart"):
            return Plan(action="view")
        if s in ("checkout","check out","preview order","show order preview","review order"):
            return Plan(action="preview")
        if s in ("clear cart","empty cart","remove everything","clear my cart"):
            return Plan(action="clear")
        order_id=re.search(r"\bo-[a-f0-9]{32}\b",s)
        if re.search(r"\b(?:track|status|where is)\b.*\border\b",s):
            return Plan(action="track",order_id="O-"+order_id.group()[2:] if order_id else None)
        if re.search(r"\bcancel\b.*\border\b",s):
            return Plan(action="cancel",order_id="O-"+order_id.group()[2:] if order_id else None)
        num=re.search(r"(?:make it|change(?: it)? to|quantity(?: to)?)\s+(\d+|\w+)",s)
        if num:
            q=parse_number(num.group(1))
            return Plan(action="quantity",quantity=q) if q else Plan(action="clarify",question="How many portions would you like?")
        if re.search(r"\b(?:swap|replace|change)\b",s) and re.search(r"less spicy|mild",s):
            return Plan(action="swap",max_spice=2,requirements=req)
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
