import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from backend.main import create_app
from backend.models import Profile
from backend.cart import CartError,AddItem

class GroupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.app=create_app(Path(tmp.name)/"group.db")
        self.s=self.app.state.groups
        self.host=self.user()
        self.guest=self.user()
        self.stranger=self.user()
        self.restaurant=next(r for r in self.app.state.catalogue.catalogue.restaurants.values()
            if r.city=="Bengaluru" and r.is_open and len([d for d in self.app.state.catalogue.catalogue.menu(r.id) if d.veg_type=="veg"])>=2)
        self.created=self.s.create(self.host,self.restaurant.id)
        self.id=self.created.group.id
        self.dish=min((d for d in self.created.group.menu if d.veg_type=="veg"),key=lambda d:d.price)

    def user(self,**updates):
        data={"city":"Bengaluru","diet":"veg","budget":2000}|updates
        st=self.app.state.store
        return st.authenticate(st.create_user(Profile(**data))).id

    def test_shared_cart_and_host_transfer_without_order(self):
        self.s.join(self.guest,self.created.invite_code)
        self.s.set_quantity(self.host,self.id,self.dish.id,1)
        shared=self.s.set_quantity(self.guest,self.id,self.dish.id,2)
        self.assertEqual(shared.total,3*self.dish.price)
        self.assertEqual(len(shared.members),2)
        self.assertNotIn(self.host,shared.model_dump_json())
        self.assertNotIn(self.created.invite_code,shared.model_dump_json())
        with self.assertRaises(CartError):self.s.transfer(self.guest,self.id)
        self.assertFalse(self.app.state.cart.view(self.host).items)
        cart=self.s.transfer(self.host,self.id)
        self.assertEqual(cart.items[0].quantity,3)
        self.assertEqual(self.s.get(self.guest,self.id).status,"TRANSFERRED")
        self.assertFalse(self.app.state.orders.list(self.host))
        self.assertFalse(self.app.state.cart.view(self.guest).items)
        with self.assertRaises(CartError):self.s.transfer(self.host,self.id)
        with self.assertRaises(CartError):self.s.set_quantity(self.guest,self.id,self.dish.id,1)
        preview=self.app.state.checkout.preview(self.host)
        self.assertTrue(preview.confirmation_id)

    def test_membership_invite_rotation_expiry_and_city(self):
        with self.assertRaises(CartError):self.s.get(self.stranger,self.id)
        with self.assertRaises(CartError):self.s.set_quantity(self.stranger,self.id,self.dish.id,1)
        other=self.user(city="Delhi")
        with self.assertRaises(CartError):self.s.join(other,self.created.invite_code)
        fresh=self.s.rotate_invite(self.host,self.id)
        with self.assertRaises(CartError):self.s.join(self.guest,self.created.invite_code)
        self.s.join(self.guest,fresh.invite_code)
        with self.assertRaises(CartError):self.s.rotate_invite(self.guest,self.id)
        self.s.clock=lambda:fresh.expires_at+1
        with self.assertRaises(CartError):self.s.join(self.stranger,fresh.invite_code)

    def test_member_cannot_erase_other_and_budget_is_atomic(self):
        limited=self.user(budget=self.dish.price)
        self.s.join(limited,self.created.invite_code)
        self.s.set_quantity(self.host,self.id,self.dish.id,1)
        self.s.set_quantity(limited,self.id,self.dish.id,0)
        self.assertEqual(self.s.get(self.host,self.id).total,self.dish.price)
        with self.assertRaises(CartError):self.s.set_quantity(limited,self.id,self.dish.id,2)
        self.assertEqual(len(self.s.get(self.host,self.id).lines),1)

    def test_profile_change_blocks_transfer_and_personal_cart_preserved(self):
        self.s.join(self.guest,self.created.invite_code)
        self.s.set_quantity(self.guest,self.id,self.dish.id,1)
        self.app.state.store.update_profile(self.guest,Profile(city="Delhi",diet="veg"))
        with self.assertRaises(CartError):self.s.transfer(self.host,self.id)
        self.app.state.store.update_profile(self.guest,Profile(city="Bengaluru",diet="veg"))
        self.app.state.cart.add(self.host,AddItem(dish_id=self.dish.id))
        with self.assertRaises(CartError):self.s.transfer(self.host,self.id)
        self.assertEqual(self.app.state.cart.view(self.host).items[0].quantity,1)
        self.assertEqual(self.s.get(self.host,self.id).status,"OPEN")

    def test_concurrent_transfer_only_once(self):
        self.s.set_quantity(self.host,self.id,self.dish.id,1)
        def attempt():
            try:self.s.transfer(self.host,self.id);return True
            except CartError:return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(lambda _:attempt(),range(2))),1)

    def test_all_member_allergies_and_diets_apply_to_entire_group(self):
        if not self.dish.allergens:
            dish=next(d for d in self.created.group.menu if d.allergens)
        else:dish=self.dish
        allergic=self.user(allergens=[dish.allergens[0]])
        self.s.join(allergic,self.created.invite_code)
        with self.assertRaises(CartError):self.s.set_quantity(self.host,self.id,dish.id,1)
        self.assertFalse(self.s.get(self.host,self.id).lines)
