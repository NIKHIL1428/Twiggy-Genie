"""Shared draft carts; personally authenticated membership and atomic owner-only transfer."""
from collections import Counter
import secrets
import time
import uuid
from .cart import CartError,CartLimits,CartService,CartView
from .cart_repository import CartRecord
from .constraints import dish_allowed
from .group_models import GroupInvite,GroupLine,GroupMember,GroupSummary,GroupView
from .store import token_digest

INVITE_TTL=24*60*60
MAX_MEMBERS=12

class GroupService:
    def __init__(self,cart:CartService,clock=time.time):
        self.cart=cart
        self.store=cart.repository.store
        self.clock=clock
        with self.store.connection() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS food_groups(
                id TEXT PRIMARY KEY, host_id TEXT NOT NULL REFERENCES users(id),
                restaurant_id TEXT NOT NULL, invite_digest TEXT NOT NULL UNIQUE,
                invite_expires INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('OPEN','TRANSFERRED'))
              );
              CREATE TABLE IF NOT EXISTS food_group_members(
                group_id TEXT NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id),
                position INTEGER NOT NULL,
                PRIMARY KEY(group_id,user_id),UNIQUE(group_id,position)
              );
              CREATE TABLE IF NOT EXISTS food_group_items(
                group_id TEXT NOT NULL,user_id TEXT NOT NULL,dish_id TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 100),
                PRIMARY KEY(group_id,user_id,dish_id),
                FOREIGN KEY(group_id,user_id) REFERENCES food_group_members(group_id,user_id) ON DELETE CASCADE
              );
            """)

    def _group(self,db,user_id,group_id):
        row=db.execute("""SELECT g.* FROM food_groups g JOIN food_group_members m ON g.id=m.group_id
                         WHERE g.id=? AND m.user_id=?""",(group_id,user_id)).fetchone()
        if row is None: raise CartError("group_not_found","Group not found",404)
        return row

    def _open(self,row):
        if row["status"]!="OPEN": raise CartError("group_locked","Group has already been transferred")

    def _data(self,db,row):
        members=db.execute("SELECT user_id,position FROM food_group_members WHERE group_id=? ORDER BY position",(row["id"],)).fetchall()
        profiles={m["user_id"]:self.cart.repository.profile(db,m["user_id"]) for m in members}
        items=db.execute("SELECT user_id,dish_id,quantity FROM food_group_items WHERE group_id=? ORDER BY user_id,dish_id",(row["id"],)).fetchall()
        return members,profiles,items

    def _snapshot(self,row,profiles,items):
        host=profiles[row["host_id"]]
        restaurant=self.cart.catalogue.restaurants[row["restaurant_id"]]
        quantities=Counter()
        per_member=Counter()
        issues=[]
        for item in items:
            dish=self.cart.catalogue.dishes.get(item["dish_id"])
            if not dish or dish.restaurant_id!=restaurant.id:
                issues.append("A dish is no longer available in the selected restaurant.")
                continue
            quantities[dish.id]+=item["quantity"]
            per_member[item["user_id"]]+=dish.price*item["quantity"]
        if not restaurant.is_open: issues.append("Restaurant is closed.")
        if any(p.city!=restaurant.city for p in profiles.values()): issues.append("All members must have the restaurant's city in their food profile.")
        for member,p in profiles.items():
            if p.budget is not None and per_member[member]>p.budget: issues.append("A member contribution exceeds their budget.")
        limits=CartLimits(diets=sorted({p.diet for p in profiles.values()}),
                          exclude_allergens=sorted({a for p in profiles.values() for a in p.allergens}),
                          max_total=host.budget)
        if len(limits.exclude_allergens)>50: issues.append("Too many allergies to verify safely.")
        view=self.cart.snapshot(CartRecord(0,dict(quantities),limits.model_dump(exclude_defaults=True)),host)
        issues.extend(i.message for i in view.issues)
        return view,per_member,list(dict.fromkeys(issues))

    def _view(self,db,row,user_id):
        members,profiles,items=self._data(db,row)
        cart,subtotals,issues=self._snapshot(row,profiles,items)
        restaurant=self.cart.catalogue.restaurants[row["restaurant_id"]]
        labels={m["user_id"]:("Host" if m["user_id"]==row["host_id"] else "Member "+str(m["position"])) for m in members}
        menu=[dish for dish in self.cart.catalogue.menu(restaurant.id)
              if restaurant.is_open and all(p.city==restaurant.city and dish_allowed(dish,p) for p in profiles.values())]
        return GroupView(id=row["id"],restaurant=restaurant,status=row["status"],is_host=user_id==row["host_id"],
             members=[GroupMember(label=labels[m["user_id"]],is_you=m["user_id"]==user_id,subtotal=subtotals[m["user_id"]]) for m in members],
             lines=[GroupLine(member_label=labels[i["user_id"]],is_yours=i["user_id"]==user_id,
                    dish=self.cart.catalogue.dishes[i["dish_id"]],quantity=i["quantity"],total=self.cart.catalogue.dishes[i["dish_id"]].price*i["quantity"]) for i in items if i["dish_id"] in self.cart.catalogue.dishes],
             menu=menu,total=cart.total,issues=issues)

    def create(self,user_id,restaurant_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            profile=self.cart.repository.profile(db,user_id)
            restaurant=self.cart.catalogue.restaurants.get(restaurant_id)
            if not restaurant or restaurant.city!=profile.city or not restaurant.is_open:
                raise CartError("restaurant_unavailable","Select an open restaurant in your city",404)
            if not any(dish_allowed(d,profile) for d in self.cart.catalogue.menu(restaurant_id)):
                raise CartError("no_eligible_menu","No dishes meet your profile")
            group_id=str(uuid.uuid4())
            code=secrets.token_urlsafe(32);expiry=int(self.clock())+INVITE_TTL
            db.execute("INSERT INTO food_groups VALUES(?,?,?,?,?,'OPEN')",(group_id,user_id,restaurant_id,token_digest(code),expiry))
            db.execute("INSERT INTO food_group_members VALUES(?,?,1)",(group_id,user_id))
            return GroupInvite(group=self._view(db,self._group(db,user_id,group_id),user_id),invite_code=code,expires_at=expiry)

    def rotate_invite(self,user_id,group_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row=self._group(db,user_id,group_id);self._open(row)
            if row["host_id"]!=user_id: raise CartError("host_required","Only the host can invite",403)
            code=secrets.token_urlsafe(32);expiry=int(self.clock())+INVITE_TTL
            db.execute("UPDATE food_groups SET invite_digest=?,invite_expires=? WHERE id=?",(token_digest(code),expiry,group_id))
            return GroupInvite(group=self._view(db,row,user_id),invite_code=code,expires_at=expiry)

    def join(self,user_id,code):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM food_groups WHERE invite_digest=? AND invite_expires>?",(token_digest(code),int(self.clock()))).fetchone()
            if row is None: raise CartError("invite_invalid","Invite is invalid or expired",404)
            self._open(row)
            if db.execute("SELECT 1 FROM food_group_members WHERE group_id=? AND user_id=?",(row["id"],user_id)).fetchone():
                return self._view(db,row,user_id)
            members,profiles,items=self._data(db,row)
            if len(members)>=MAX_MEMBERS: raise CartError("group_full","Group is full")
            p=self.cart.repository.profile(db,user_id)
            if p.city!=self.cart.catalogue.restaurants[row["restaurant_id"]].city:
                raise CartError("city_mismatch","Join with the restaurant's city in your profile")
            profiles[user_id]=p
            _,_,issues=self._snapshot(row,profiles,items)
            if issues: raise CartError("incompatible_group","Existing group items are incompatible with your current profile: "+issues[0])
            if not any(all(dish_allowed(d,profile) for profile in profiles.values()) for d in self.cart.catalogue.menu(row["restaurant_id"])):
                raise CartError("no_eligible_menu","No dish meets everyone's restrictions")
            db.execute("INSERT INTO food_group_members VALUES(?,?,?)",(row["id"],user_id,len(members)+1))
            return self._view(db,row,user_id)

    def get(self,user_id,group_id):
        with self.store.connection() as db:
            db.execute("BEGIN")
            return self._view(db,self._group(db,user_id,group_id),user_id)

    def list(self,user_id):
        with self.store.connection() as db:
            rows=db.execute("SELECT g.* FROM food_groups g JOIN food_group_members m ON g.id=m.group_id WHERE m.user_id=? ORDER BY g.rowid DESC LIMIT 50",(user_id,)).fetchall()
            return [GroupSummary(id=r["id"],restaurant_name=self.cart.catalogue.restaurants[r["restaurant_id"]].name,status=r["status"],is_host=r["host_id"]==user_id) for r in rows]

    def set_quantity(self,user_id,group_id,dish_id,quantity):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row=self._group(db,user_id,group_id);self._open(row)
            dish=self.cart.catalogue.dishes.get(dish_id)
            if not dish or dish.restaurant_id!=row["restaurant_id"]:
                raise CartError("dish_restaurant_mismatch","Select a dish from this group's restaurant")
            old=db.execute("SELECT quantity FROM food_group_items WHERE group_id=? AND user_id=? AND dish_id=?",(group_id,user_id,dish_id)).fetchone()
            if quantity==0:
                db.execute("DELETE FROM food_group_items WHERE group_id=? AND user_id=? AND dish_id=?",(group_id,user_id,dish_id))
            else:
                db.execute("INSERT INTO food_group_items VALUES(?,?,?,?) ON CONFLICT(group_id,user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(group_id,user_id,dish_id,quantity))
            result=self._view(db,row,user_id)
            if quantity>(old["quantity"] if old else 0) and result.issues:
                raise CartError("group_constraints",result.issues[0])
            return result

    def transfer(self,user_id,group_id)->CartView:
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row=self._group(db,user_id,group_id);self._open(row)
            if row["host_id"]!=user_id: raise CartError("host_required","Only the host can transfer the group cart",403)
            _,profiles,items=self._data(db,row)
            view,_,issues=self._snapshot(row,profiles,items)
            if issues: raise CartError("group_constraints",issues[0])
            if not view.checkout_ready: raise CartError("empty_group","Add items before transfer")
            old=self.cart.repository.load(db,user_id)
            if old.quantities: raise CartError("personal_cart_not_empty","Clear or finish your personal cart before transfer")
            quantities={i.dish.id:i.quantity for i in view.items}
            saved=self.cart.repository.save(db,user_id,old.revision,quantities,view.limits.model_dump(exclude_defaults=True))
            db.execute("UPDATE food_groups SET status='TRANSFERRED' WHERE id=?",(group_id,))
            return self.cart.snapshot(saved,profiles[user_id])
