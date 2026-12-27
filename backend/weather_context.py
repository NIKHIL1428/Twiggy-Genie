"""Optional city-level Open-Meteo context for the non-commercial demo."""
from dataclasses import dataclass
import json
import math
import os
import re
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from .models import CITY_CENTERS

WEATHER_KEYS = {
    "rainy": ("vada pav", "pav bhaji", "noodles", "khichdi", "dal", "roll"),
    "hot": ("salad", "fruit custard", "sprouts", "lemon rice", "rasmalai"),
    "cool": ("khichdi", "dal", "rice", "upma", "noodles", "paneer"),
}
WMO_CODES = {0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}
WET_CODES = WMO_CODES - {0,1,2,3,45,48,71,73,75,77,85,86}


@dataclass(frozen=True)
class Weather:
    temperature: float
    code: int

    @property
    def kind(self):
        if self.code in WET_CODES:
            return "rainy"
        if self.temperature >= 30:
            return "hot"
        if self.temperature <= 18:
            return "cool"
        return "mild"


def requested_weather(text: str) -> bool:
    return (bool(re.match(r"^(?:suggest|recommend|show|find|what should i eat)\b",text))
            and bool(re.search(r"\b(?:weather|temperature)\b",text))
            and not re.search(r"\b(?:order|add|buy|place|checkout|cancel|swap|get me)\b",text))


def weather_rank(name: str, kind: str) -> int:
    return next((i for i,key in enumerate(WEATHER_KEYS.get(kind,())) if key in name.casefold()),99)


def fetch_weather(city: str) -> Weather:
    lat,lng=CITY_CENTERS[city]
    url="https://api.open-meteo.com/v1/forecast?"+urlencode({"latitude":lat,"longitude":lng,
        "current":"temperature_2m,weather_code","temperature_unit":"celsius","timezone":"GMT","timeformat":"unixtime"})
    with urlopen(Request(url,headers={"User-Agent":"Twiggy-Genie-Evaluation/1.0"}),timeout=3) as response:
        raw=response.read(16385)
    if len(raw)>16384:
        raise ValueError("Weather response too large")
    data=json.loads(raw)
    current=data["current"]
    temperature,code,stamp=current["temperature_2m"],current["weather_code"],current["time"]
    if (type(temperature) not in (int,float) or not math.isfinite(temperature) or not -60<=temperature<=65
            or type(code) is not int or code not in WMO_CODES or type(stamp) not in (int,float)
            or not math.isfinite(stamp) or not -900<=time.time()-stamp<=7200
            or data.get("current_units",{}).get("temperature_2m")!="°C"):
        raise ValueError("Invalid or stale weather response")
    return Weather(float(temperature),code)


class WeatherService:
    """Six fixed city keys, single-flight per city, bounded success/failure cache."""
    def __init__(self,fetch=None,clock=time.monotonic,enabled=None):
        self.fetch=fetch or fetch_weather
        self.clock=clock
        self.enabled=(os.getenv("TWIGGY_WEATHER_ENABLED","1")=="1") if enabled is None else enabled
        self.cache={}
        self.locks={city:threading.Lock() for city in CITY_CENTERS}

    def get(self,city: str) -> Weather|None:
        if not self.enabled or city not in self.locks:
            return None
        with self.locks[city]:
            entry=self.cache.get(city)
            if entry and entry[0]>self.clock():
                return entry[1]
            try:
                result=self.fetch(city)
            except (OSError,ValueError,KeyError,TypeError):
                result=None
            self.cache[city]=(self.clock()+(900 if result is not None else 120),result)
            return result
