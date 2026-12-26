"""Atomic checkout with one-time, owner-bound and expiring confirmation IDs."""
import hashlib
import json
import secrets
import time
import uuid
from collections.abc import Callable

from .cart import CartError, CartService, CartView
from .models import Profile
from .order_models import (DeliveryAddress, OrderPreview, OrderReceipt, OrderSnapshot, PlacementResult)
from .order_repository import Confirmation, OrderRepository
from .store import token_digest

CONFIRMATION_TTL_SECONDS = 300

def fingerprint(cart: CartView, profile: Profile) -> str:
    # Includes exact items/prices, delivery address, saved preferences and cart revision.
    content = json.dumps({"cart":cart.model_dump(mode="json"),"profile":profile.model_dump(mode="json")},
                         sort_keys=True,separators=(",",":"))
    return hashlib.sha256(content.encode()).hexdigest()

class CheckoutService:
    def __init__(self, cart: CartService, repository: OrderRepository, clock: Callable[[],float]=time.time):
        self.cart, self.repo, self.clock = cart, repository, clock

    def _snapshot(self, db, user_id: str):
        record = self.cart.repository.load(db,user_id)
        profile = self.cart.repository.profile(db,user_id).with_location()
        view = self.cart.snapshot(record,profile)
        if not view.checkout_ready:
            if view.issues:
                issue = view.issues[0]
                raise CartError(issue.code,issue.message)
            raise CartError("empty_cart","Add at least one eligible item before checkout")
        return record, profile, view

    def _issue(self, db, user_id: str, cart: CartView, binding: str, stage: int, expiry: int):
        raw = secrets.token_urlsafe(32)
        self.repo.add_confirmation(db,Confirmation(token_digest(raw),user_id,cart.revision,binding,stage,expiry))
        return raw

    def preview(self, user_id: str) -> OrderPreview:
        with self.repo.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            _, profile, view = self._snapshot(db,user_id)
            expiry = int(self.clock()) + CONFIRMATION_TTL_SECONDS
            self.repo.invalidate(db,user_id)
            raw = self._issue(db,user_id,view,fingerprint(view,profile),1,expiry)
            return OrderPreview(confirmation_id=raw,expires_at=expiry,cart=view,
                                requires_extra_confirmation=view.requires_extra_confirmation)

    def place(self, user_id: str, confirmation_id: str) -> PlacementResult:
        digest = token_digest(confirmation_id)
        with self.repo.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(self.clock())
            confirmation = self.repo.get_confirmation(db,user_id,digest)
            if confirmation is None or confirmation.used:
                raise CartError("invalid_confirmation","Confirmation is invalid or already used")
            if confirmation.expires_at <= now:
                raise CartError("confirmation_expired","Confirmation expired; preview the order again")
            record, profile, view = self._snapshot(db,user_id)
            binding = fingerprint(view,profile)
            if record.revision != confirmation.cart_revision or not secrets.compare_digest(binding,confirmation.fingerprint):
                raise CartError("stale_confirmation","Cart or profile changed; preview the order again")

            # First explicit acknowledgement of a high-value order never places it.
            if view.requires_extra_confirmation and confirmation.stage == 1:
                self.repo.consume(db,user_id,digest)
                second = self._issue(db,user_id,view,binding,2,confirmation.expires_at)
                return PlacementResult(status="ADDITIONAL_CONFIRMATION_REQUIRED",
                    confirmation_id=second,expires_at=confirmation.expires_at,cart=view,
                    message="Order exceeds INR 2,000. Ask for a second explicit confirmation before placing.")
            if confirmation.stage not in (1,2) or (confirmation.stage==2 and not view.requires_extra_confirmation):
                raise CartError("invalid_confirmation","Confirmation stage does not match the current cart")

            order_id = "O-" + uuid.uuid4().hex
            delivery = DeliveryAddress(city=profile.city,address=profile.address,lat=profile.lat,lng=profile.lng)
            snapshot = OrderSnapshot(cart=view,delivery=delivery)
            self.repo.consume(db,user_id,digest)
            self.repo.create_order(db,user_id,order_id,digest,snapshot.model_dump_json(),now)
            # Consume confirmation, create the order and clear the cart in the same transaction.
            self.cart.repository.save(db,user_id,record.revision,{}, {})
            self.repo.invalidate(db,user_id)
            receipt = OrderReceipt(order_id=order_id,status="PLACED",placed_at=now,updated_at=now,snapshot=snapshot)
            return PlacementResult(status="PLACED",order_id=order_id,order=receipt,message="Order placed successfully")
