"""Conservative Roman-Hindi aliases for common food requests; not a general translator."""
import re

def rewrite_hinglish(text:str)->str:
    s=text
    # Explicit allergy construction: preserve unknown names so backend fails closed.
    s=re.sub(r"\b(moongfali|mungfali|moongphali)\b","peanuts",s)
    s=re.sub(r"\b(doodh|dudh)\b","dairy",s)
    s=re.sub(r"\b(anda|ande)\b","egg",s)
    s=re.sub(r"\b(kaju|badam)\b","tree nuts",s)
    s=re.sub(r"\b(?:peanuts?|dairy|egg|tree nuts|gluten|soy|shellfish)\s+(?:mat dalna|nahi|nahin|mat dena)\b",
             lambda m:"no "+re.split(r"\s+(?:mat dalna|nahi|nahin|mat dena)",m.group(0))[0],s)
    s=re.sub(r"\b([a-z]+(?:\s+[a-z]+)?)\s+se\s+allergy\b",r"allergic to \1",s)
    s=re.sub(r"\bbina\s+(peanuts?|dairy|egg|tree nuts|gluten|soy|shellfish)\b",r"no \1",s)
    # Unknown 'bina X' restrictions also fail closed instead of quietly dropping X.
    s=re.sub(r"\bbina\s+([a-z]+)\b",r"allergic to \1",s)
    s=re.sub(r"\bnon[- ]?veg(?:etarian)?\s+(?:nahi|nahin)\b","vegetarian",s)
    s=re.sub(r"\b(?:shakahari|shakaahari)\b","vegetarian",s)
    s=re.sub(r"\b(\d+)\s*(?:minutes?|mins?|minat)\s+(?:ke andar|mein|me|tak)\b",r"within \1 minutes",s)
    s=re.sub(r"(?<!\w)(?:rs\.?\s*|inr\s*|\u20b9\s*)?(\d[\d,]*)\s*(?:rupaye|rupees|rs\.?|ka)?\s+(?:ke andar|se kam|tak)\b",r"under \1",s)
    s=re.sub(r"\b(?:kam|thoda kam)\s+(?:teekha|tikha|spicy)\b","less spicy",s)
    s=re.sub(r"\b(?:teekha|tikha|masaledar)\b","spicy",s)
    s=re.sub(r"\b(?:meetha|mitha)\b","dessert",s)
    s=re.sub(r"\b(?:halka|halkaa)\b","light",s)
    swap=re.fullmatch(r"(.{1,120}?) ki jagah (.{1,120}?) (?:kar do|kardo|karo)",s)
    if swap:
        return f"swap {swap.group(1)} for {swap.group(2)}"
    if re.fullmatch(r"(?:mera )?khana kab tak (?:aayega|ayega|aaega)",s) or re.fullmatch(r"maine pehle hi order kar diya hai",s):
        return "track order"
    if re.fullmatch(r"itne paise nahi hain kuch sasta dikhao",s):
        return "suggest cheaper food"
    if re.fullmatch(r"jo kal mangaya tha wahi mangao",s):
        return "reorder yesterday's meal"
    if re.fullmatch(r"bhai kuch achha sa khila de under \d+",s):
        return "suggest something "+re.search(r"under \d+",s).group()
    s=re.sub(r"\bsouth india\b","south indian",s)
    if re.fullmatch(r"(?:mera |mere )?order (?:ka )?(?:status|kahan hai|kidhar hai)(?: batao)?",s):
        return "track order"
    if re.fullmatch(r"(?:mera )?order cancel (?:kar do|karo)",s):
        return "cancel order"
    if re.fullmatch(r"(?:mera )?cart (?:dikhao|batao)",s):
        return "show cart"
    if re.fullmatch(r"(?:mera )?cart (?:khali|clear) (?:karo|kar do)",s):
        return "clear cart"
    if re.fullmatch(r"(?:isko |ise )?(\d+|ek|do|teen|char|paanch) (?:kar do|kardo|karo)",s):
        return "make it "+re.search(r"\b(\d+|ek|do|teen|char|paanch)\b",s).group(1)
    s=re.sub(r"^mujhe\s+(\d+|ek|do|teen|char|paanch)\b",r"get me \1",s)
    s=re.sub(r"\b(?:mangao|mangwa do|chahiye|lao)\b","order",s)
    s=re.sub(r"\b(?:dikhao|suggest karo|batao)\b","suggest",s)
    return s
