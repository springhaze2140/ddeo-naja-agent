import unittest

from backend.cart import (
    create_travel_cart,
    add_or_update_cart_item,
    calculate_cart_budget,
)
from backend.knapsack import solve_01_knapsack
from backend.graph import optimize_visit_order, build_itinerary, dijkstra


class CartTests(unittest.TestCase):
    def test_quantity_and_budget(self):
        cart = create_travel_cart("51_150", "강릉시", 100000, 3)
        add_or_update_cart_item(
            cart, "현지 교통", "local_transport", 1530,
            quantity=cart["travelers"], slot="local_route"
        )
        summary = calculate_cart_budget(cart)
        self.assertEqual(summary["total_cost"], 4590)
        self.assertEqual(summary["remaining_budget"], 95410)

    def test_slot_replaces_existing_item(self):
        cart = create_travel_cart("51_150", "강릉시", 100000, 2)
        add_or_update_cart_item(cart, "가는 편", "transport", 10000, slot="outbound")
        add_or_update_cart_item(cart, "변경한 가는 편", "transport", 12000, slot="outbound")
        self.assertEqual(len(cart["items"]), 1)
        self.assertEqual(cart["items"][0]["name"], "변경한 가는 편")


class KnapsackTests(unittest.TestCase):
    def test_budget_constraint(self):
        items = [
            {"id": "a", "weight": 6, "value": 10},
            {"id": "b", "weight": 4, "value": 7},
            {"id": "c", "weight": 5, "value": 8},
        ]
        result = solve_01_knapsack(items, 10)
        self.assertLessEqual(result["total_cost"], 10)
        self.assertEqual(result["total_utility"], 17)


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.vertices = [
            {"id": "A", "name": "A"},
            {"id": "B", "name": "B"},
            {"id": "C", "name": "C"},
        ]
        self.graph = {
            "A": {"B": {"duration_min": 10, "price": 1000, "transfer_count": 0, "walk_distance_m": 0}},
            "B": {"C": {"duration_min": 5, "price": 500, "transfer_count": 0, "walk_distance_m": 0}},
            "C": {"B": {"duration_min": 7, "price": 500, "transfer_count": 0, "walk_distance_m": 0}},
            "B": {"C": {"duration_min": 5, "price": 500, "transfer_count": 0, "walk_distance_m": 0}},
        }

    def test_visit_order(self):
        result = optimize_visit_order(self.graph, self.vertices, "A")
        self.assertTrue(result["success"])
        self.assertEqual(result["route"], ["A", "B", "C"])
        self.assertEqual(result["total_duration_min"], 15)

    def test_itinerary_multiplies_fare_by_travelers(self):
        visit = {"success": True, "route": ["A", "B", "C"]}
        result = build_itinerary(visit, self.graph, self.vertices, travelers=3)
        self.assertEqual(result["total_fare_per_person"], 1500)
        self.assertEqual(result["total_fare"], 4500)

    def test_dijkstra(self):
        distances, _ = dijkstra(self.graph, "A")
        self.assertEqual(distances["C"], 15)



from backend.attractions import rank_attractions, filter_attractions
from backend.restaurants import build_food_catalog, filter_food_catalog
from backend.accommodation import calculate_room_stay_cost, filter_accommodation_catalog
from backend.transport import build_transport_options


class CatalogTests(unittest.TestCase):
    def test_attraction_priority_and_filter(self):
        catalog = rank_attractions([
            {"id": "1", "name": "바다 해변", "category": "관광지",
             "priority_score": 3, "is_highlight": True,
             "is_profile_priority": True, "has_image": True,
             "has_overview": True},
            {"id": "2", "name": "역사 박물관", "category": "문화시설",
             "priority_score": 1, "is_highlight": False,
             "is_profile_priority": False, "has_image": False,
             "has_overview": False},
        ])
        self.assertEqual(catalog[0]["priority_label"], "대표 추천")
        self.assertEqual(len(filter_attractions(catalog, mood="바다")), 1)

    def test_food_catalog_and_price_filter(self):
        source = {"d1": {"food": [{
            "id": "biz1", "name": "가게", "category": "한식",
            "address": "강릉", "source": "등록",
            "menus": [{"name": "순두부", "price": 10000},
                      {"name": "맥주", "price": 5000}],
        }]}}
        catalog = build_food_catalog("d1", source)
        self.assertEqual(len(catalog), 1)
        self.assertEqual(filter_food_catalog(catalog, max_price=9000), [])

    def test_accommodation_cost(self):
        room = {
            "contentid": "h1", "accommodation_name": "숙소",
            "room_name": "패밀리룸", "has_price": True,
            "base_count": 2, "max_count": 4,
            "prices": {"offseason_weekday": 80000},
        }
        conditions = {
            "departure_date": "2026-12-14",
            "return_date": "2026-12-15",
            "travelers": 3,
        }
        result = calculate_room_stay_cost(room, conditions)
        self.assertEqual(result["room_count"], 2)
        self.assertEqual(result["total_stay_cost"], 160000)

    def test_transport_date_and_traveler_filter(self):
        options = {"d1": {"outbound": [{
            "type": "train", "id": "t1",
            "departure_time": "2026-12-14T08:00:00",
            "arrival_time": "2026-12-14T10:00:00",
            "price": 20000, "grade": "일반",
            "departure": "서울", "arrival": "강릉",
        }]}}
        result = build_transport_options(
            options, "d1", "outbound",
            {"departure_date": "2026-12-14", "return_date": "2026-12-15",
             "travelers": 3, "transport_policy": {}},
        )
        self.assertEqual(result[0]["total_price"], 60000)


if __name__ == "__main__":
    unittest.main()
