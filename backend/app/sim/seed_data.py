from typing import NamedTuple

RANDOM_SEED = 42


class HubSeed(NamedTuple):
    """Static hub details (coordinates are city centres)."""

    name: str
    latitude: float
    longitude: float
    manager: str
    phone: str


HUBS = [
    HubSeed("Hubballi", 15.3647, 75.1240, "Ramesh Patil", "+919000000001"),
    HubSeed("Pune", 18.5204, 73.8567, "Sanjay Kulkarni", "+919000000002"),
    HubSeed("Bengaluru", 12.9716, 77.5946, "Suresh Gowda", "+919000000003"),
    HubSeed("Belgaum", 15.8497, 74.4977, "Prashant Joshi", "+919000000004"),
    HubSeed("Hyderabad", 17.3850, 78.4867, "Venkat Reddy", "+919000000005"),
]

DRIVER_NAMES = [
    "Rajesh Kumar", "Manjunath Hegde", "Santosh Jadhav", "Mohan Naik", "Prakash Shinde",
    "Basavaraj Kalli", "Ganesh More", "Srinivas Rao", "Vijay Pawar", "Ramu Yadav",
    "Anil Chavan", "Shankar Murthy", "Dilip Salunkhe", "Naveen Gowda", "Kiran Patil",
    "Harish Reddy", "Sunil Bhosale", "Lokesh Shetty", "Imran Sheikh", "Yogesh Kamble",
]  # fmt: skip

# Planted demo trucks
HELD_TRUCK = "MH12AB1234"  # loaded at Pune, held 6 hours
NO_DRIVER_TRUCK = "KA25CD5678"  # at Hubballi, no driver, departure overdue
WORKSHOP_TRUCK = "KA22EF9012"  # repaired, ready, not dispatched
STOPPED_TRUCK = "KA01JK7788"  # stopped on the highway for over an hour

PLANTED_TRUCKS = (
    HELD_TRUCK,
    NO_DRIVER_TRUCK,
    WORKSHOP_TRUCK,
    STOPPED_TRUCK,
)  # the simulator leaves these alone

# Load percentage of the planted loaded trucks (others get a random 20 to 100)
PLANTED_LOAD_PCT = {HELD_TRUCK: 55, NO_DRIVER_TRUCK: 80}

HIGHWAY_SPOT = (14.2251, 76.3980)  # NH48 near Chitradurga, far from any hub

MOVING_TRUCKS = [
    "KA01AB2101", "MH14CD3302", "TS09EF4403", "KA05GH5504", "MH12JK6605", "KA32LM7706",
    "MH04NP8807", "TS08QR9908", "KA19ST1109", "MH20UV2210", "KA03WX3311", "TS10YZ4412",
    "MH09AA5513",
]  # fmt: skip
LEAVING_TRUCKS = ["KA25BC6614", "MH12DE7715", "TS07FG8816", "KA51HJ9917"]
PARKED_TRUCKS = ["MH01KL1018", "KA02MN2119", "TS11PQ3220", "MH43RS4321"]
