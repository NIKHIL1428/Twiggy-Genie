"""Deterministic accelerated order simulator; status is durable, not in-memory."""
import time
from collections.abc import Callable
from .cart import CartError
from .order_models import OrderReceipt, OrderSnapshot, OrderStatus
from .order_repository import OrderRepository

# Demo time in seconds. The customer-facing delivery ETA remains the estimate from commerce.
TRANSITIONS: tuple[tuple[int, OrderStatus], ...] = (
    (0,"PLACED"),(5,"ACCEPTED"),(15,"PREPARING"),(45,"OUT_FOR_DELIVERY"),(75,"DELIVERED"),
)
RANK = {status:i for i,(_,status) in enumerate(TRANSITIONS)}

def simulated_status(placed_at: int, now: int) -> tuple[OrderStatus,int]:
    elapsed = max(0,now-placed_at)
    seconds,status = next((s,st) for s,st in reversed(TRANSITIONS) if elapsed>=s)
    return status,placed_at+seconds

class OrderService:
    def __init__(self, repository: OrderRepository,clock: Callable[[],float]=time.time):
        self.repo,self.clock = repository,clock

    def _receipt(self,row,status=None,updated_at=None):
        return OrderReceipt(order_id=row["id"],status=status or row["status"],placed_at=row["placed_at"],
            updated_at=row["updated_at"] if updated_at is None else updated_at,
            snapshot=OrderSnapshot.model_validate_json(row["snapshot"]))

    def _refresh(self,db,user_id,row,now):
        if row["status"]=="CANCELLED":
            return self._receipt(row)
        status,transition_at = simulated_status(row["placed_at"],now)
        # Never move backwards if the host clock is adjusted.
        if RANK[status] <= RANK[row["status"]]:
            return self._receipt(row)
        self.repo.update_status(db,user_id,row["id"],status,transition_at)
        return self._receipt(row,status,transition_at)

    def _get(self,db,user_id,order_id):
        row = self.repo.get_order(db,user_id,order_id)
        if row is None:
            raise CartError("order_not_found","Order not found",404)
        return row

    def track(self,user_id:str,order_id:str) -> OrderReceipt:
        with self.repo.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._refresh(db,user_id,self._get(db,user_id,order_id),int(self.clock()))

    def list(self,user_id:str,limit:int=20) -> list[OrderReceipt]:
        if not 1<=limit<=100:
            raise CartError("invalid_limit","Limit must be between 1 and 100",422)
        with self.repo.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(self.clock())
            return [self._refresh(db,user_id,row,now) for row in self.repo.list_orders(db,user_id,limit)]

    def cancel(self,user_id:str,order_id:str) -> OrderReceipt:
        with self.repo.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(self.clock())
            row = self._get(db,user_id,order_id)
            receipt = self._refresh(db,user_id,row,now)
            if receipt.status=="CANCELLED":
                return receipt
            if receipt.status not in ("PLACED","ACCEPTED","PREPARING"):
                raise CartError("cannot_cancel","Order cannot be cancelled after out-for-delivery")
            self.repo.update_status(db,user_id,order_id,"CANCELLED",max(now,receipt.updated_at))
            return receipt.model_copy(update={"status":"CANCELLED","updated_at":max(now,receipt.updated_at)})
