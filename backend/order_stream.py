"""Authenticated, bounded SSE feed for the accelerated order simulator."""
import time
from .cart import CartError
from .streaming import encode_event

TERMINAL=frozenset({"DELIVERED","CANCELLED"})

def order_events(orders,user_id,order_id,authorized,*,sleep=time.sleep,interval=2,max_checks=46):
    """Check ownership and live authorization on each iteration; no write except simulator refresh."""
    previous=None
    for _ in range(max_checks):
        if not authorized():
            yield encode_event("error",{"code":"unauthorized","message":"Session expired."})
            return
        try:
            receipt=orders.track(user_id,order_id)
        except CartError as exc:
            yield encode_event("error",{"code":exc.code,"message":exc.message})
            return
        except Exception:
            yield encode_event("error",{"code":"tracking_failed","message":"Tracking temporarily unavailable."})
            return
        current=(receipt.status,receipt.updated_at)
        if current!=previous:
            yield encode_event("order",{"order_id":receipt.order_id,"status":receipt.status,"updated_at":receipt.updated_at})
            previous=current
        else:
            yield ": heartbeat\n\n"
        if receipt.status in TERMINAL:
            yield encode_event("done",{"order_id":receipt.order_id})
            return
        sleep(interval)
    yield encode_event("timeout",{"order_id":order_id})
