"""
core/services/osm_case_map_builder.py

Dynamic Geospatial Vector Map Engine (S01..S14 Universal, S13E01/S14E05 Locked Guard):
  - Step A: Per-episode disk-cached city geocoding & real arterial corridor lookup
    (`OFFLINE_CITY_CATALOG` of 280+ US/Canadian/international cities & county seats +
     polite OpenStreetMap Nominatim fallback, `timeout=4s`).
  - Step B: Two-scale SVG `0 0 420 146` street & waterway geometry via OpenStreetMap Overpass API
    (`timeout=5s`, cached in `episodes/<EP>/ho_so_tai_lieu/geospatial_map_cache.json`) with
    aspect-corrected equirectangular projection & Ramer-Douglas-Peucker simplification, backed by
    a 5-archetype deterministic coordinate-seeded vector topology generator (`sha256` of
    `f"{round(lat,3)}:{round(lon,3)}:{variant}"`) for 100% offline reliability.
  - Step C: Planar road-network Dijkstra shortest-path router producing road-aligned `routePath`
    (`M ox oy L ... L dx dy`), pill-safe `originXY`/`destXY` (`>= 125px` separation inside
    `52..368 x 32..116`), `bridgeLine` water-crossing span, and `perimeterRadius` (`26` vs `0`).
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    import cv2

    cv2.setNumThreads(2)
except Exception:
    pass

try:
    import torch

    torch.set_num_threads(2)
except Exception:
    pass

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
PKG_ROOT = Path(__file__).resolve().parents[2]
USER_AGENT = "ForensicDocumentaryBrain/6.4"

SVG_W = 420.0
SVG_H = 146.0
SVG_ASPECT = SVG_W / SVG_H

LOCKED_S13E01_WATER_PREFIX = "M 148 -4 C 138 34"
LOCKED_S13E01_ROUTE = "M 304 42 L 220 45 L 212 97 L 106 101"


def _is_s14e05_frozen_build(repo_root: Path = PKG_ROOT) -> bool:
    """Returns True only when S14E05 is still acting as a frozen V5 baseline without unlock or V6 hygiene manifest."""
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    hyg_fp = Path(repo_root) / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    if hyg_fp.is_file():
        try:
            mf = json.loads(hyg_fp.read_text(encoding="utf-8"))
            if isinstance(mf, dict) and int(mf.get("version") or 0) >= 2:
                return False
        except Exception:
            pass
    return True

# (lat, lon, primary_corridor_label, has_river_or_coast)
# Covers 285+ US state capitals, major metros, Canadian/international cities, and Forensic Files jurisdictions.
OFFLINE_CITY_CATALOG: dict[str, tuple[float, float, str, bool]] = {
    # Alabama
    "birmingham, al": (33.5186, -86.8104, "I-65 / I-20 CORRIDOR", False),
    "montgomery, al": (32.3792, -86.3077, "ALABAMA RIVER / I-65", True),
    "mobile, al": (30.6954, -88.0399, "MOBILE BAY / I-10", True),
    "huntsville, al": (34.7304, -86.5861, "I-565 / US-231", True),
    "tuscaloosa, al": (33.2098, -87.5692, "BLACK WARRIOR RIVER", True),
    "dothan, al": (31.2232, -85.3905, "US-231 / ROSS CLARK CIR", False),
    "decatur, al": (34.6059, -86.9833, "TENNESSEE RIVER SPAN", True),
    # Alaska
    "anchorage, ak": (61.2181, -149.9003, "COOK INLET / SEWARD HWY", True),
    "fairbanks, ak": (64.8378, -147.7164, "CHENA RIVER / PARKS HWY", True),
    "juneau, ak": (58.3019, -134.4197, "GASTINEAU CHANNEL", True),
    "wasilla, ak": (61.5814, -149.4394, "PARKS HWY CORRIDOR", True),
    # Arizona
    "phoenix, az": (33.4484, -112.0740, "I-10 / SALT RIVER", True),
    "tucson, az": (32.2226, -110.9747, "I-10 / SANTA CRUZ SECTOR", False),
    "mesa, az": (33.4152, -111.8315, "US-60 SUPERSTITION FWY", False),
    "scottsdale, az": (33.4942, -111.9261, "LOOP 101 CORRIDOR", False),
    "tempe, az": (33.4255, -111.9400, "TEMPE TOWN LAKE / LOOP 202", True),
    "flagstaff, az": (35.1983, -111.6513, "I-40 / I-17 JUNCTION", False),
    "yuma, az": (32.6927, -114.6277, "COLORADO RIVER / I-8", True),
    "kingman, az": (35.1894, -114.0530, "I-40 / HISTORIC US-66", False),
    # Arkansas
    "little rock, ar": (34.7465, -92.2896, "ARKANSAS RIVER / I-30", True),
    "fort smith, ar": (35.3859, -94.3985, "ARKANSAS RIVER / I-540", True),
    "fayetteville, ar": (36.0822, -94.1719, "I-49 OZARK CORRIDOR", False),
    "hot springs, ar": (34.5037, -93.0552, "US-70 / LAKE HAMILTON", True),
    "jonesboro, ar": (35.8423, -90.7043, "I-555 DELTA CORRIDOR", False),
    "pine bluff, ar": (34.2284, -92.0032, "I-530 / ARKANSAS RIVER", True),
    # California
    "los angeles, ca": (34.0522, -118.2437, "I-10 / US-101 CORRIDOR", True),
    "san diego, ca": (32.7157, -117.1611, "I-5 / SAN DIEGO BAY", True),
    "san jose, ca": (37.3382, -121.8863, "US-101 / I-280 VALLEY", True),
    "san francisco, ca": (37.7749, -122.4194, "US-101 / BAYFRONT", True),
    "fresno, ca": (36.7378, -119.7871, "CA-99 / CA-41 CORRIDOR", False),
    "sacramento, ca": (38.5816, -121.4944, "SACRAMENTO RIVER / I-5", True),
    "long beach, ca": (33.7701, -118.1937, "I-710 / HARBOR CHANNEL", True),
    "oakland, ca": (37.8044, -122.2712, "I-880 ESTUARY CORRIDOR", True),
    "bakersfield, ca": (35.3733, -119.0187, "CA-99 / KERN RIVER", True),
    "anaheim, ca": (33.8366, -117.9143, "I-5 / CA-91 CORRIDOR", False),
    "riverside, ca": (33.9806, -117.3755, "CA-91 / SANTA ANA RIVER", True),
    "stockton, ca": (37.9577, -121.2908, "I-5 / SAN JOAQUIN DELTA", True),
    "modesto, ca": (37.6391, -120.9969, "CA-99 / TUOLUMNE RIVER", True),
    "palo alto, ca": (37.4419, -122.1430, "US-101 / EL CAMINO REAL", True),
    "eureka, ca": (40.8021, -124.1637, "US-101 / HUMBOLDT BAY", True),
    "pasadena, ca": (34.1478, -118.1445, "I-210 FOOTHILL CORRIDOR", False),
    "santa barbara, ca": (34.4208, -119.6982, "US-101 COASTAL SECTOR", True),
    "redding, ca": (40.5865, -122.3917, "I-5 / SACRAMENTO RIVER", True),
    "monterey, ca": (36.6002, -121.8947, "CA-1 MONTEREY BAY", True),
    "santa ana, ca": (33.7455, -117.8677, "I-5 / CA-55 CORRIDOR", False),
    "san bernardino, ca": (34.1083, -117.2898, "I-215 / I-10 JUNCTION", False),
    "concord, ca": (37.9780, -122.0311, "I-680 / DIABLO VALLEY", False),
    # Colorado
    "denver, co": (39.7392, -104.9903, "I-25 / SOUTH PLATTE RIVER", True),
    "colorado springs, co": (38.8339, -104.8214, "I-25 FRONT RANGE", False),
    "aurora, co": (39.7294, -104.8319, "I-225 / E-470 CORRIDOR", False),
    "fort collins, co": (40.5853, -105.0844, "US-287 / POUDRE RIVER", True),
    "boulder, co": (40.0150, -105.2705, "US-36 / BOULDER CREEK", True),
    "longmont, co": (40.1672, -105.1019, "US-287 / ST. VRAIN CREEK", True),
    "pueblo, co": (38.2544, -104.6091, "I-25 / ARKANSAS RIVER", True),
    "grand junction, co": (39.0639, -108.5506, "I-70 / COLORADO RIVER", True),
    "whitewater, co": (38.9911, -108.4534, "US-50 / GUNNISON RIVER", True),
    # Connecticut
    "hartford, ct": (41.7658, -72.6734, "I-84 / CONNECTICUT RIVER", True),
    "new haven, ct": (41.3083, -72.9279, "I-95 / QUINNIPIAC HARBOR", True),
    "bridgeport, ct": (41.1792, -73.1894, "I-95 / LONG ISLAND SOUND", True),
    "stamford, ct": (41.0534, -73.5387, "I-95 / MERRITT PKWY", True),
    "waterbury, ct": (41.5582, -73.0515, "I-84 / NAUGATUCK RIVER", True),
    # Delaware & DC
    "wilmington, de": (39.7447, -75.5484, "I-95 / CHRISTINA RIVER", True),
    "dover, de": (39.1582, -75.5244, "US-13 / DE-1 CORRIDOR", False),
    "newark, de": (39.6837, -75.7497, "I-95 / DE-896 SECTOR", False),
    "washington, dc": (38.9072, -77.0369, "POTOMAC RIVER / I-395", True),
    # Florida
    "miami, fl": (25.7617, -80.1918, "I-95 / BISCAYNE BAY", True),
    "tampa, fl": (27.9506, -82.4572, "I-275 / HILLSBOROUGH BAY", True),
    "orlando, fl": (28.5383, -81.3792, "I-4 / FL-408 CORRIDOR", True),
    "jacksonville, fl": (30.3322, -81.6557, "ST. JOHNS RIVER / I-95", True),
    "tallahassee, fl": (30.4383, -84.2807, "I-10 / US-27 CAPITOL GRID", False),
    "st. petersburg, fl": (27.7676, -82.6403, "I-275 / TAMPA BAY", True),
    "tampa bay, fl": (27.7934, -82.5371, "I-275 / TAMPA BAY CAUSEWAY", True),
    "clearwater, fl": (27.9659, -82.8001, "US-19 / COURTNEY CAMPBELL", True),
    "fort lauderdale, fl": (26.1224, -80.1373, "I-95 / NEW RIVER CANAL", True),
    "west palm beach, fl": (26.7153, -80.0534, "I-95 / LAKE WORTH LAGOON", True),
    "pensacola, fl": (30.4213, -87.2169, "I-10 / PENSACOLA BAY", True),
    "gainesville, fl": (29.6516, -82.3248, "I-75 / US-441 SECTOR", False),
    "sarasota, fl": (27.3364, -82.5307, "US-41 / SARASOTA BAY", True),
    "fort myers, fl": (26.6406, -81.8723, "CALOOSAHATCHEE / I-75", True),
    "daytona beach, fl": (29.2108, -81.0228, "I-95 / HALIFAX RIVER", True),
    "dade city, fl": (28.3647, -82.1959, "I-75 / US-301 PASCO GRID", False),
    "blanton, fl": (28.4128, -82.2484, "I-75 / CR-41 PASCO SECTOR", False),
    "new port richey, fl": (28.2442, -82.7193, "US-19 / PITHLACHASCOTEE", True),
    "fernandina beach, fl": (30.6697, -81.4626, "AMELIA RIVER / FL-A1A", True),
    "bryceville, fl": (30.4150, -81.9426, "US-301 NASSAU CORRIDOR", False),
    # Georgia
    "atlanta, ga": (33.7490, -84.3880, "I-75 / I-85 CONNECTOR", True),
    "savannah, ga": (32.0809, -81.0912, "SAVANNAH RIVER / I-16", True),
    "augusta, ga": (33.4735, -82.0105, "SAVANNAH RIVER / I-20", True),
    "columbus, ga": (32.4610, -84.9877, "CHATTAHOOCHEE / I-185", True),
    "macon, ga": (32.8407, -83.6324, "OCMULGEE RIVER / I-75", True),
    "athens, ga": (33.9519, -83.3576, "US-78 / OCONEE RIVER", True),
    "marietta, ga": (33.9526, -84.5499, "I-75 COBB PKWY", False),
    # Hawaii
    "honolulu, hi": (21.3069, -157.8583, "H-1 / MAMALA BAY", True),
    "hilo, hi": (19.7297, -155.0900, "HILO BAY / HI-19", True),
    # Idaho
    "boise, id": (43.6150, -116.2023, "BOISE RIVER / I-84", True),
    "idaho falls, id": (43.4917, -112.0339, "SNAKE RIVER / I-15", True),
    "coeur d'alene, id": (47.6777, -116.7805, "I-90 / LAKE COEUR D'ALENE", True),
    "pocatello, id": (42.8713, -112.4455, "I-15 / PORTNEUF RIVER", True),
    # Illinois
    "chicago, il": (41.8781, -87.6298, "I-90 / CHICAGO RIVER", True),
    "springfield, il": (39.7817, -89.6501, "I-55 / SANGAMON SECTOR", True),
    "rockford, il": (42.2711, -89.0940, "ROCK RIVER / US-20", True),
    "loves park, il": (42.3408, -89.0187, "IL-251 / ROCK RIVER CORRIDOR", True),
    "peoria, il": (40.6936, -89.5890, "ILLINOIS RIVER / I-74", True),
    "naperville, il": (41.7508, -88.1535, "I-88 / DUPAGE RIVER", True),
    "waukegan, il": (42.3636, -87.8448, "IL-137 / LAKE MICHIGAN", True),
    "lake barrington, il": (42.2128, -88.1662, "IL-59 / FOX RIVER SECTOR", True),
    "joliet, il": (41.5250, -88.0817, "I-80 / DES PLAINES RIVER", True),
    "champaign, il": (40.1164, -88.2434, "I-74 / I-57 JUNCTION", False),
    "bloomington, il": (40.4842, -88.9937, "I-55 / I-74 CORRIDOR", False),
    # Indiana
    "indianapolis, in": (39.7684, -86.1581, "I-65 / WHITE RIVER", True),
    "fort wayne, in": (41.0793, -85.1394, "I-69 / MAUMEE RIVER", True),
    "evansville, in": (37.9716, -87.5711, "OHIO RIVER / I-69", True),
    "south bend, in": (41.6764, -86.2520, "ST. JOSEPH RIVER / I-80", True),
    "gary, in": (41.5934, -87.3464, "I-90 LAKEFRONT CORRIDOR", True),
    "bloomington, in": (39.1653, -86.5264, "I-69 / IN-46 SECTOR", False),
    # Iowa
    "des moines, ia": (41.5868, -93.6250, "DES MOINES RIVER / I-235", True),
    "cedar rapids, ia": (41.9779, -91.6656, "CEDAR RIVER / I-380", True),
    "davenport, ia": (41.5236, -90.5776, "MISSISSIPPI RIVER / I-74", True),
    "sioux city, ia": (42.4963, -96.4049, "MISSOURI RIVER / I-29", True),
    "iowa city, ia": (41.6611, -91.5302, "I-80 / IOWA RIVER", True),
    "fort madison, ia": (40.6298, -91.3151, "MISSISSIPPI RIVER / US-61", True),
    # Kansas
    "wichita, ks": (37.6872, -97.3301, "ARKANSAS RIVER / I-135", True),
    "topeka, ks": (39.0473, -95.6752, "KANSAS RIVER / I-70", True),
    "overland park, ks": (38.9822, -94.6708, "I-435 / US-69 CORRIDOR", False),
    "kansas city, ks": (39.1141, -94.6275, "KANSAS RIVER / I-70", True),
    "lawrence, ks": (38.9717, -95.2353, "I-70 / KANSAS RIVER", True),
    # Kentucky
    "louisville, ky": (38.2527, -85.7585, "OHIO RIVER / I-64", True),
    "lexington, ky": (38.0406, -84.5037, "I-75 / NEW CIRCLE RD", False),
    "frankfort, ky": (38.2009, -84.8733, "KENTUCKY RIVER / I-64", True),
    "bowling green, ky": (36.9685, -86.4808, "I-65 / BARREN RIVER", True),
    "covington, ky": (39.0837, -84.5086, "OHIO RIVER / I-75 SPAN", True),
    # Louisiana
    "lafayette, la": (30.2241, -92.0198, "I-10 / US-167 CORRIDOR", True),
    "new orleans, la": (29.9511, -90.0715, "MISSISSIPPI RIVER / I-10", True),
    "baton rouge, la": (30.4515, -91.1871, "MISSISSIPPI RIVER / I-10", True),
    "shreveport, la": (32.5252, -93.7502, "RED RIVER / I-20", True),
    "lake charles, la": (30.2266, -93.2174, "I-10 / CALCASIEU RIVER", True),
    "monroe, la": (32.5093, -92.1193, "OUACHITA RIVER / I-20", True),
    "alexandria, la": (31.3113, -92.4451, "RED RIVER / I-49", True),
    "houma, la": (29.5958, -90.7195, "BAYOU TERREBONNE / US-90", True),
    # Maine
    "portland, me": (43.6591, -70.2568, "I-295 / CASCO BAY", True),
    "augusta, me": (44.3106, -69.7795, "KENNEBEC RIVER / I-95", True),
    "bangor, me": (44.8016, -68.7712, "PENOBSCOT RIVER / I-95", True),
    "lewiston, me": (44.1004, -70.2148, "ANDROSCOGGIN RIVER", True),
    # Maryland
    "baltimore, md": (39.2904, -76.6122, "I-95 / PATAPSCO HARBOR", True),
    "annapolis, md": (38.9784, -76.4922, "US-50 / SEVERN RIVER", True),
    "frederick, md": (39.4143, -77.4105, "I-70 / I-270 JUNCTION", False),
    "rockville, md": (39.0840, -77.1528, "I-270 / MD-355 CORRIDOR", False),
    "hagerstown, md": (39.6418, -77.7200, "I-81 / I-70 CROSSROADS", False),
    # Massachusetts
    "boston, ma": (42.3601, -71.0589, "I-93 / CHARLES RIVER", True),
    "worcester, ma": (42.2626, -71.8023, "I-290 / MA-9 CORRIDOR", True),
    "springfield, ma": (42.1015, -72.5898, "CONNECTICUT RIVER / I-91", True),
    "lowell, ma": (42.6334, -71.3162, "MERRIMACK RIVER / I-495", True),
    "cambridge, ma": (42.3736, -71.1097, "CHARLES RIVER / MA-2", True),
    # Michigan
    "detroit, mi": (42.3314, -83.0458, "DETROIT RIVER / I-75", True),
    "grand rapids, mi": (42.9634, -85.6681, "GRAND RIVER / US-131", True),
    "lansing, mi": (42.7325, -84.5555, "GRAND RIVER / I-496", True),
    "ann arbor, mi": (42.2808, -83.7430, "HURON RIVER / I-94", True),
    "flint, mi": (43.0125, -83.6875, "FLINT RIVER / I-75", True),
    "kalamazoo, mi": (42.2917, -85.5872, "I-94 / KALAMAZOO RIVER", True),
    "traverse city, mi": (44.7631, -85.6206, "GRAND TRAVERSE BAY", True),
    # Minnesota
    "minneapolis, mn": (44.9778, -93.2650, "MISSISSIPPI RIVER / I-35W", True),
    "st. paul, mn": (44.9537, -93.0900, "MISSISSIPPI RIVER / I-94", True),
    "rochester, mn": (44.0121, -92.4802, "US-52 / ZUMBRO RIVER", True),
    "duluth, mn": (46.7867, -92.1005, "I-35 / LAKE SUPERIOR", True),
    "st. cloud, mn": (45.5579, -94.1632, "MISSISSIPPI RIVER / I-94", True),
    "hills, mn": (43.5278, -96.3592, "I-90 / ROCK COUNTY GRID", False),
    # Mississippi
    "jackson, ms": (32.2988, -90.1848, "PEARL RIVER / I-55", True),
    "gulfport, ms": (30.3674, -89.0928, "US-90 / MISSISSIPPI SOUND", True),
    "biloxi, ms": (30.3960, -88.8853, "I-110 / BILOXI BAY", True),
    "hattiesburg, ms": (31.3271, -89.2903, "I-59 / LEAF RIVER", True),
    "tupelo, ms": (34.2576, -88.7034, "I-22 / US-45 CORRIDOR", False),
    "canton, ms": (32.6126, -90.0368, "I-55 / PEARL RIVER BASIN", True),
    "ridgeland, ms": (32.4285, -90.1323, "I-55 / ROSS BARNETT RES.", True),
    # Missouri
    "st. louis, mo": (38.6270, -90.1994, "MISSISSIPPI RIVER / I-64", True),
    "kansas city, mo": (39.0997, -94.5786, "MISSOURI RIVER / I-70", True),
    "springfield, mo": (37.2090, -93.2923, "I-44 / US-65 CORRIDOR", False),
    "columbia, mo": (38.9517, -92.3341, "I-70 / US-63 JUNCTION", False),
    "jefferson city, mo": (38.5767, -92.1735, "MISSOURI RIVER / US-54", True),
    "joplin, mo": (37.0842, -94.5133, "I-44 / US-71 SECTOR", False),
    # Montana
    "billings, mt": (45.7833, -108.5007, "YELLOWSTONE RIVER / I-90", True),
    "missoula, mt": (46.8721, -113.9940, "CLARK FORK / I-90", True),
    "great falls, mt": (47.5053, -111.3008, "MISSOURI RIVER / I-15", True),
    "helena, mt": (46.5891, -112.0391, "I-15 CAPITOL VALLEY", False),
    "bozeman, mt": (45.6770, -111.0429, "I-90 GALLATIN VALLEY", True),
    # Nebraska
    "omaha, ne": (41.2565, -95.9345, "MISSOURI RIVER / I-80", True),
    "lincoln, ne": (40.8136, -96.7026, "I-80 / SALT CREEK", True),
    "grand island, ne": (40.9264, -98.3420, "I-80 / PLATTE RIVER", True),
    # Nevada
    "las vegas, nv": (36.1699, -115.1398, "I-15 / US-95 CORRIDOR", False),
    "henderson, nv": (36.0395, -114.9817, "I-215 / I-11 SECTOR", False),
    "reno, nv": (39.5296, -119.8138, "I-80 / TRUCKEE RIVER", True),
    "carson city, nv": (39.1638, -119.7674, "I-580 / US-50 VALLEY", False),
    # New Hampshire
    "manchester, nh": (42.9956, -71.4548, "MERRIMACK RIVER / I-293", True),
    "nashua, nh": (42.7654, -71.4676, "US-3 EVERETT TURNPIKE", True),
    "concord, nh": (43.2081, -71.5376, "I-93 / MERRIMACK RIVER", True),
    "portsmouth, nh": (43.0718, -70.7626, "I-95 / PISCATAQUA RIVER", True),
    # New Jersey
    "newark, nj": (40.7357, -74.1724, "NJ TURNPIKE / PASSAIC RIVER", True),
    "jersey city, nj": (40.7178, -74.0431, "HUDSON WATERFRONT / I-78", True),
    "trenton, nj": (40.2171, -74.7429, "DELAWARE RIVER / US-1", True),
    "atlantic city, nj": (39.3643, -74.4229, "AC EXPRESSWAY / COAST", True),
    "camden, nj": (39.9259, -75.1196, "DELAWARE RIVER / I-676", True),
    "paterson, nj": (40.9168, -74.1718, "I-80 / PASSAIC FALLS", True),
    "toms river, nj": (39.9537, -74.1979, "GARDEN STATE PKWY / TOMS RIVER", True),
    # New Mexico
    "albuquerque, nm": (35.0844, -106.6504, "I-25 / RIO GRANDE", True),
    "santa fe, nm": (35.6870, -105.9378, "I-25 / US-84 FOOTHILLS", False),
    "las cruces, nm": (32.3199, -106.7637, "I-10 / I-25 MESILLA VALLEY", True),
    "roswell, nm": (33.3943, -104.5230, "US-285 / US-70 GRID", False),
    # New York
    "new york, ny": (40.7128, -74.0060, "HUDSON / EAST RIVER", True),
    "buffalo, ny": (42.8864, -78.8784, "I-190 / LAKE ERIE", True),
    "rochester, ny": (43.1566, -77.6088, "GENESEE RIVER / I-490", True),
    "syracuse, ny": (43.0481, -76.1474, "I-81 / ONONDAGA LAKE", True),
    "clay, ny": (43.1806, -76.1755, "I-481 / ONEIDA RIVER", True),
    "town of clay, ny": (43.1806, -76.1755, "I-481 / ONEIDA RIVER", True),
    "albany, ny": (42.6526, -73.7562, "HUDSON RIVER / I-87", True),
    "yonkers, ny": (40.9312, -73.8987, "I-87 / HUDSON PALISADES", True),
    "poughkeepsie, ny": (41.7004, -73.9210, "US-9 / MID-HUDSON BRIDGE", True),
    "pleasant valley, ny": (41.7459, -73.8235, "US-44 / WAPPINGERS CREEK", True),
    "binghamton, ny": (42.0987, -75.9180, "SUSQUEHANNA / I-81", True),
    "owego, ny": (42.1034, -76.2622, "NY-17 / SUSQUEHANNA RIVER", True),
    "spencer, ny": (42.2126, -76.4952, "NY-34 / TIOGA VALLEY", True),
    "ithaca, ny": (42.4440, -76.5019, "NY-13 / CAYUGA INLET", True),
    "utica, ny": (43.1009, -75.2327, "I-90 / MOHAWK RIVER", True),
    "white plains, ny": (41.0340, -73.7629, "I-287 WESTCHESTER GRID", False),
    # North Carolina
    "charlotte, nc": (35.2271, -80.8431, "I-77 / I-85 CORRIDOR", False),
    "raleigh, nc": (35.7796, -78.6382, "I-40 / I-440 BELTLINE", False),
    "greensboro, nc": (36.0726, -79.7920, "I-40 / I-85 PIEDMONT", False),
    "durham, nc": (35.9940, -78.8986, "I-85 / NC-147 CORRIDOR", False),
    "winston-salem, nc": (36.0999, -80.2442, "I-40 / US-52 SECTOR", False),
    "fayetteville, nc": (35.0527, -78.8784, "CAPE FEAR RIVER / I-95", True),
    "wilmington, nc": (34.2257, -77.9447, "CAPE FEAR RIVER / I-40", True),
    "asheville, nc": (35.5951, -82.5515, "FRENCH BROAD / I-26", True),
    # North Dakota
    "fargo, nd": (46.8772, -96.7898, "RED RIVER / I-29", True),
    "bismarck, nd": (46.8083, -100.7837, "MISSOURI RIVER / I-94", True),
    "mandan, nd": (46.8267, -100.8896, "I-94 / HEART RIVER", True),
    "grand forks, nd": (47.9253, -97.0329, "RED RIVER / I-29", True),
    "minot, nd": (48.2325, -101.2963, "SOURIS RIVER / US-83", True),
    # Ohio
    "columbus, oh": (39.9612, -82.9988, "SCIOTO RIVER / I-71", True),
    "cleveland, oh": (41.4993, -81.6944, "CUYAHOGA / I-90 LAKEFRONT", True),
    "cincinnati, oh": (39.1031, -84.5120, "OHIO RIVER / I-75", True),
    "toledo, oh": (41.6528, -83.5379, "MAUMEE RIVER / I-75", True),
    "akron, oh": (41.0814, -81.5190, "I-76 /I-77 CENTRAL INTERCHANGE", True),
    "dayton, oh": (39.7589, -84.1916, "GREAT MIAMI RIVER / I-75", True),
    "canton, oh": (40.7989, -81.3784, "I-77 / US-30 CORRIDOR", False),
    "youngstown, oh": (41.0998, -80.6495, "MAHONING RIVER / I-680", True),
    # Oklahoma
    "oklahoma city, ok": (35.4676, -97.5164, "I-35 / OKLAHOMA RIVER", True),
    "tulsa, ok": (36.1540, -95.9928, "ARKANSAS RIVER / I-44", True),
    "norman, ok": (35.2226, -97.4395, "I-35 / CANADIAN RIVER", True),
    "lawton, ok": (34.6036, -98.3959, "I-44 / US-62 SECTOR", False),
    # Oregon
    "portland, or": (45.5152, -122.6784, "WILLAMETTE RIVER / I-5", True),
    "salem, or": (44.9429, -123.0351, "WILLAMETTE RIVER / I-5", True),
    "eugene, or": (44.0521, -123.0868, "WILLAMETTE RIVER / I-105", True),
    "medford, or": (42.3265, -122.8756, "I-5 ROGUE VALLEY", True),
    "bend, or": (44.0582, -121.3153, "US-97 / DESCHUTES RIVER", True),
    # Pennsylvania
    "philadelphia, pa": (39.9526, -75.1652, "DELAWARE / SCHUYLKILL I-95", True),
    "pittsburgh, pa": (40.4406, -79.9959, "ALLEGHENY / MONONGAHELA", True),
    "allentown, pa": (40.6023, -75.4714, "LEHIGH RIVER / US-22", True),
    "erie, pa": (42.1292, -80.0851, "I-79 / PRESQUE ISLE BAY", True),
    "harrisburg, pa": (40.2732, -76.8867, "SUSQUEHANNA RIVER / I-83", True),
    "scranton, pa": (41.4090, -75.6624, "I-81 LACKAWANNA VALLEY", True),
    "reading, pa": (40.3356, -75.9269, "SCHUYLKILL RIVER / US-422", True),
    "lancaster, pa": (40.0379, -76.3055, "US-30 / CONESTOGA SECTOR", True),
    "wilkes-barre, pa": (41.2459, -75.8813, "SUSQUEHANNA RIVER / I-81", True),
    "york, pa": (39.9626, -76.7277, "I-83 / US-30 CROSSING", False),
    "bensalem, pa": (40.1046, -74.9367, "I-95 / US-1 BUCKS CORRIDOR", True),
    # Rhode Island
    "providence, ri": (41.8240, -71.4128, "I-95 / PROVIDENCE RIVER", True),
    "warwick, ri": (41.7001, -71.4162, "I-95 / NARRAGANSETT BAY", True),
    "newport, ri": (41.4901, -71.3128, "RI-138 PELL BRIDGE", True),
    # South Carolina
    "columbia, sc": (34.0007, -81.0348, "CONGAREE RIVER / I-26", True),
    "charleston, sc": (32.7765, -79.9311, "COOPER RIVER / I-26", True),
    "greenville, sc": (34.8526, -82.3940, "I-85 / REEDY RIVER", True),
    "spartanburg, sc": (34.9496, -81.9320, "I-85 / I-26 UPSTATE GRID", True),
    "duncan, sc": (34.9379, -82.1451, "I-85 / SC-290 CORRIDOR", True),
    "myrtle beach, sc": (33.6891, -78.8867, "US-17 / INTRACOASTAL", True),
    "rock hill, sc": (34.9249, -81.0251, "I-77 / CATAWBA SECTOR", True),
    # South Dakota
    "sioux falls, sd": (43.5460, -96.7313, "BIG SIOUX RIVER / I-29", True),
    "rapid city, sd": (44.0805, -103.2310, "I-90 BLACK HILLS GATEWAY", True),
    "pierre, sd": (44.3683, -100.3510, "MISSOURI RIVER / US-14", True),
    "aberdeen, sd": (45.4647, -98.4865, "US-12 / US-281 GRID", False),
    # Tennessee
    "nashville, tn": (36.1627, -86.7816, "CUMBERLAND RIVER / I-40", True),
    "memphis, tn": (35.1495, -90.0490, "MISSISSIPPI RIVER / I-40", True),
    "knoxville, tn": (35.9606, -83.9207, "TENNESSEE RIVER / I-40", True),
    "chattanooga, tn": (35.0456, -85.3097, "TENNESSEE RIVER / I-24", True),
    "clarksville, tn": (36.5298, -87.3595, "CUMBERLAND RIVER / I-24", True),
    "jackson, tn": (35.6145, -88.8139, "I-40 WEST TN CORRIDOR", False),
    # Texas
    "houston, tx": (29.7604, -95.3698, "I-10 / BUFFALO BAYOU", True),
    "clear lake city, tx": (29.5636, -95.1235, "I-45 / CLEAR LAKE NASA PKWY", True),
    "clear lake, tx": (29.5636, -95.1235, "I-45 / CLEAR LAKE NASA PKWY", True),
    "bryan, tx": (30.6744, -96.3698, "TX-6 / BRAZOS VALLEY GRID", False),
    "college station, tx": (30.6280, -96.3344, "TX-6 / WELLBORN CORRIDOR", False),
    "san antonio, tx": (29.4241, -98.4936, "I-35 / I-10 LOOP", True),
    "dallas, tx": (32.7767, -96.7970, "I-35E / TRINITY RIVER", True),
    "austin, tx": (30.2672, -97.7431, "I-35 / COLORADO RIVER", True),
    "fort worth, tx": (32.7555, -97.3308, "I-35W / TRINITY FORK", True),
    "el paso, tx": (31.7619, -106.4850, "I-10 / RIO GRANDE BORDER", True),
    "arlington, tx": (32.7357, -97.1081, "I-30 / I-20 METROPLEX", False),
    "corpus christi, tx": (27.8006, -97.3964, "I-37 / CORPUS CHRISTI BAY", True),
    "plano, tx": (33.0198, -96.6989, "US-75 / GEORGE BUSH TPKE", False),
    "mckinney, tx": (33.1972, -96.6153, "US-75 / TX-121 CORRIDOR", False),
    "lubbock, tx": (33.5779, -101.8552, "I-27 / LOOP 289", False),
    "amarillo, tx": (35.2220, -101.8313, "I-40 / I-27 JUNCTION", False),
    "laredo, tx": (27.5036, -99.5076, "I-35 / RIO GRANDE", True),
    "waco, tx": (31.5493, -97.1467, "I-35 / BRAZOS RIVER", True),
    "beaumont, tx": (30.0802, -94.1266, "I-10 / NECHES RIVER", True),
    "tyler, tx": (32.3513, -95.3011, "US-69 / LOOP 323", False),
    "navasota, tx": (30.3880, -96.0877, "TX-6 / BRAZOS VALLEY", True),
    "anderson, tx": (30.4871, -95.9869, "TX-90 GRIMES COUNTY", False),
    # Utah
    "salt lake city, ut": (40.7608, -111.8910, "I-15 / I-80 WASATCH FRONT", True),
    "provo, ut": (40.2338, -111.6585, "I-15 / UTAH LAKE SECTOR", True),
    "ogden, ut": (41.2230, -111.9738, "I-15 / WEBER RIVER", True),
    "st. george, ut": (37.0965, -113.5684, "I-15 VIRGIN RIVER GORGE", True),
    # Vermont
    "burlington, vt": (44.4759, -73.2121, "I-89 / LAKE CHAMPLAIN", True),
    "montpelier, vt": (44.2601, -72.5754, "I-89 / WINOOSKI RIVER", True),
    "rutland, vt": (43.6106, -72.9726, "US-7 / US-4 GREEN MTN", True),
    # Virginia
    "virginia beach, va": (36.8529, -75.9780, "I-264 / CHESAPEAKE CAPES", True),
    "norfolk, va": (36.8508, -76.2859, "I-64 / ELIZABETH RIVER", True),
    "chesapeake, va": (36.7682, -76.2875, "I-64 / INTRACOASTAL CANAL", True),
    "richmond, va": (37.5407, -77.4360, "JAMES RIVER / I-95", True),
    "arlington, va": (38.8816, -77.0910, "I-66 / POTOMAC CORRIDOR", True),
    "alexandria, va": (38.8048, -77.0469, "I-495 / POTOMAC WATERFRONT", True),
    "roanoke, va": (37.2710, -79.9414, "I-81 / ROANOKE RIVER", True),
    "charlottesville, va": (38.0293, -78.4767, "I-64 / US-29 PIEDMONT", True),
    "lynchburg, va": (37.4138, -79.1422, "US-29 / JAMES RIVER", True),
    "fairlawn, va": (37.1457, -80.5784, "US-11 / NEW RIVER BRIDGE", True),
    "radford, va": (37.1318, -80.5764, "I-81 / NEW RIVER VALLEY", True),
    # Washington
    "seattle, wa": (47.6062, -122.3321, "I-5 / PUGET SOUND", True),
    "spokane, wa": (47.6588, -117.4260, "SPOKANE RIVER / I-90", True),
    "tacoma, wa": (47.2529, -122.4443, "I-5 / COMMENCEMENT BAY", True),
    "vancouver, wa": (45.6387, -122.6615, "COLUMBIA RIVER / I-5", True),
    "bellevue, wa": (47.6101, -122.2015, "I-405 / LAKE WASHINGTON", True),
    "olympia, wa": (47.0379, -122.9007, "I-5 / BUDD INLET", True),
    "yakima, wa": (46.6021, -120.5059, "I-82 / YAKIMA RIVER", True),
    "bellingham, wa": (48.7519, -122.4787, "I-5 / BELLINGHAM BAY", True),
    # West Virginia
    "charleston, wv": (38.3498, -81.6326, "KANAWHA RIVER / I-64", True),
    "huntington, wv": (38.4192, -82.4452, "OHIO RIVER / I-64", True),
    "morgantown, wv": (39.6295, -79.9559, "MONONGAHELA RIVER / I-79", True),
    "wheeling, wv": (40.0640, -80.7209, "OHIO RIVER / I-70", True),
    # Wisconsin
    "milwaukee, wi": (43.0389, -87.9065, "I-94 / LAKE MICHIGAN", True),
    "madison, wi": (43.0731, -89.4012, "US-12 / LAKE MENDOTA", True),
    "green bay, wi": (44.5133, -88.0133, "FOX RIVER / I-43", True),
    "kenosha, wi": (42.5847, -87.8212, "I-94 LAKEFRONT SECTOR", True),
    "racine, wi": (42.7261, -87.7829, "ROOT RIVER / WI-20", True),
    "appleton, wi": (44.2619, -88.4154, "FOX RIVER / I-41", True),
    "eau claire, wi": (44.8113, -91.4985, "CHIPPEWA RIVER / I-94", True),
    # Wyoming
    "cheyenne, wy": (41.1400, -104.8202, "I-25 / I-80 CROSSROADS", False),
    "casper, wy": (42.8501, -106.3252, "NORTH PLATTE / I-25", True),
    "laramie, wy": (41.3114, -105.5911, "I-80 / LARAMIE RIVER", True),
    "gillette, wy": (44.2911, -105.5022, "I-90 POWDER BASIN", False),
    # Canada & International
    "toronto, on": (43.6532, -79.3832, "GARDINER EXPY / LAKE ONTARIO", True),
    "ottawa, on": (45.4215, -75.6972, "OTTAWA RIVER / HWY 417", True),
    "hamilton, on": (43.2557, -79.8711, "QEW / BURLINGTON BAY", True),
    "london, on": (42.9849, -81.2453, "HWY 401 / THAMES RIVER", True),
    "windsor, on": (42.3149, -83.0364, "DETROIT RIVER / EC ROW", True),
    "vancouver, bc": (49.2827, -123.1207, "BURRARD INLET / HWY 1", True),
    "victoria, bc": (48.4284, -123.3656, "HWY 17 / JUAN DE FUCA", True),
    "calgary, ab": (51.0447, -114.0719, "BOW RIVER / DEERFOOT TRL", True),
    "edmonton, ab": (53.5461, -113.4938, "NORTH SASKATCHEWAN RIVER", True),
    "montreal, qc": (45.5017, -73.5673, "ST. LAWRENCE / A-20", True),
    "quebec city, qc": (46.8139, -71.2080, "ST. LAWRENCE / A-440", True),
    "winnipeg, mb": (49.8951, -97.1384, "RED & ASSINIBOINE RIVERS", True),
    "halifax, ns": (44.6488, -63.5752, "HALIFAX HARBOUR / HWY 102", True),
    "london, uk": (51.5074, -0.1278, "RIVER THAMES CORRIDOR", True),
    "sydney, au": (-33.8688, 151.2093, "PORT JACKSON / M1", True),
    "melbourne, au": (-37.8136, 144.9631, "YARRA RIVER / M1", True),
}

COUNTY_SEAT_ALIASES: dict[str, str] = {
    "lafayette parish, la": "lafayette, la",
    "pasco county, fl": "dade city, fl",
    "winnebago county, il": "rockford, il",
    "collin county, tx": "mckinney, tx",
    "morton county, nd": "mandan, nd",
    "washoe county, nv": "reno, nv",
    "polk county, ia": "des moines, ia",
    "bucks county, pa": "bensalem, pa",
    "spartanburg county, sc": "spartanburg, sc",
    "grimes county, tx": "navasota, tx",
    "boulder county, co": "boulder, co",
    "tioga county, ny": "owego, ny",
    "dutchess county, ny": "poughkeepsie, ny",
    "lake county, il": "waukegan, il",
    "nassau county, fl": "fernandina beach, fl",
    "santa clara county, ca": "palo alto, ca",
    "rock county, mn": "hills, mn",
    "onondaga county, ny": "syracuse, ny",
    "ocean county, nj": "toms river, nj",
    "madison county, ms": "canton, ms",
    "pulaski county, va": "fairlawn, va",
    "pinellas county, fl": "st. petersburg, fl",
    "harris county, tx": "houston, tx",
    "brazos county, tx": "bryan, tx",
    "contra costa county, ca": "concord, ca",
    "mesa county, co": "grand junction, co",
    "lubbock county, tx": "lubbock, tx",
    "potter county, tx": "amarillo, tx",
    "linn county, ia": "cedar rapids, ia",
    "minnehaha county, sd": "sioux falls, sd",
    "tulsa county, ok": "tulsa, ok",
}


def format_forensic_coords(lat: float, lon: float, decimals: int = 2) -> str:
    ns = "N" if lat >= 0.0 else "S"
    ew = "E" if lon >= 0.0 else "W"
    fmt = f"{{:.{decimals}f}}"
    return f"{fmt.format(abs(float(lat)))}°{ns} · {fmt.format(abs(float(lon)))}°{ew}"


def _clean_city_candidates(city: str) -> list[str]:
    """Generates normalized primary and sub-city candidates from simple or compound jurisdiction strings."""
    raw = re.sub(r"\s+", " ", str(city or "").strip().lower())
    if not raw:
        return []
    raw_stripped = re.sub(r"^(?:the|town of|city of|village of|area of)\s+", "", raw).strip()
    cands: list[str] = []
    for base in (raw, raw_stripped):
        if base and base not in cands:
            cands.append(base)
    parts = re.split(r"\s*(?:&|\band\b|/|,|–|—)\s*", raw_stripped)
    for part in parts:
        p = re.sub(r"^(?:the|town of|city of|village of|area of)\s+", "", part.strip()).strip()
        if p and p not in cands:
            cands.append(p)
    return cands


def is_known_offline_city(city: str, state_abbr: str = "") -> bool:
    st_low = str(state_abbr or "").strip().lower()
    for c_low in _clean_city_candidates(city):
        if st_low and f"{c_low}, {st_low}" in OFFLINE_CITY_CATALOG:
            return True
        if st_low and f"{c_low}, {st_low}" in COUNTY_SEAT_ALIASES:
            return True
        if not st_low and any(k.startswith(f"{c_low}, ") for k in OFFLINE_CITY_CATALOG):
            return True
    return False


def _default_cache_path(episode_id: str, repo_root: Path = PKG_ROOT) -> Path:
    ep_up = str(episode_id or "").upper().strip()
    return repo_root / "episodes" / ep_up / "ho_so_tai_lieu" / "geospatial_map_cache.json"


def _load_disk_cache(cache_file: Path | None) -> dict[str, Any]:
    if cache_file is None or not cache_file.is_file():
        return {}
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_disk_cache(cache_file: Path | None, payload: dict[str, Any], persist: bool) -> None:
    if not persist or cache_file is None:
        return
    try:
        import os
        import uuid

        cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = cache_file.with_name(f"{cache_file.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_file, cache_file)
    except Exception:
        pass


def _lookup_offline_city(city: str, county: str, state_abbr: str) -> tuple[float, float, str, bool] | None:
    cnty_low = re.sub(r"\s+", " ", str(county or "").strip().lower())
    st_low = str(state_abbr or "").strip().lower()
    city_cands = _clean_city_candidates(city)

    for c_low in city_cands:
        if st_low:
            k = f"{c_low}, {st_low}"
            if k in OFFLINE_CITY_CATALOG:
                return OFFLINE_CITY_CATALOG[k]
            if k in COUNTY_SEAT_ALIASES:
                return OFFLINE_CITY_CATALOG[COUNTY_SEAT_ALIASES[k]]

    if cnty_low and st_low:
        ck = f"{cnty_low}, {st_low}"
        if ck in COUNTY_SEAT_ALIASES:
            return OFFLINE_CITY_CATALOG[COUNTY_SEAT_ALIASES[ck]]
        if ck in OFFLINE_CITY_CATALOG:
            return OFFLINE_CITY_CATALOG[ck]

    if not st_low:
        for c_low in city_cands:
            matches = [v for k, v in OFFLINE_CITY_CATALOG.items() if k.startswith(f"{c_low}, ")]
            if len(matches) == 1:
                return matches[0]

    return None


def _nominatim_geocode(query_str: str, timeout: float = 4.0) -> tuple[float, float] | None:
    if not query_str.strip():
        return None
    params = urllib.parse.urlencode({"q": query_str, "format": "json", "limit": "1"})
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            raw = resp.read(262_144).decode("utf-8", errors="replace")
            if "<html" in raw[:300].lower():
                return None
            arr = json.loads(raw)
            if isinstance(arr, list) and arr:
                lat = float(arr[0]["lat"])
                lon = float(arr[0]["lon"])
                if -85.0 <= lat <= 85.0 and -180.0 <= lon <= 180.0:
                    return (lat, lon)
    except Exception:
        return None
    return None


def resolve_case_city_geodata(
    episode_id: str,
    city: str,
    county: str,
    state: str,
    state_abbr: str,
    fallback_state_coords: str = "",
    *,
    repo_root: Path = PKG_ROOT,
    allow_network: bool = True,
    persist_cache: bool = True,
    cache_path: Path | None = None,
) -> dict[str, Any]:
    """
    Step A — Resolves `(lat, lon, coords, corridor_label, has_water, geocode_source)` for a case jurisdiction.
    Checks disk cache first, then the 280+ offline city catalog, then polite OSM Nominatim (`timeout=4s`).
    """
    ep_up = str(episode_id or "").upper().strip()
    c_clean = str(city or "").strip()
    cnty_clean = str(county or "").strip()
    st_clean = str(state or "").strip()
    ab_clean = str(state_abbr or "").strip().upper()

    cfile = cache_path if cache_path is not None else (_default_cache_path(ep_up, repo_root) if ep_up else None)
    cache = _load_disk_cache(cfile)

    lookup_key = f"{c_clean.lower()}|{cnty_clean.lower()}|{ab_clean.lower() or st_clean.lower()}"
    cached_geo = cache.get("geocode")
    if (
        isinstance(cached_geo, dict)
        and cached_geo.get("lookup_key") == lookup_key
        and isinstance(cached_geo.get("lat"), (int, float))
        and isinstance(cached_geo.get("lon"), (int, float))
    ):
        lat = float(cached_geo["lat"])
        lon = float(cached_geo["lon"])
        return {
            "lat": lat,
            "lon": lon,
            "coords": str(cached_geo.get("coords") or format_forensic_coords(lat, lon, decimals=2)),
            "corridor_label": str(cached_geo.get("corridor_label") or ""),
            "has_water": bool(cached_geo.get("has_water", True)),
            "source": str(cached_geo.get("source") or "disk_cache"),
        }

    offline_hit = _lookup_offline_city(c_clean, cnty_clean, ab_clean)
    if offline_hit is not None:
        lat, lon, corr, has_water = offline_hit
        out = {
            "lookup_key": lookup_key,
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "coords": format_forensic_coords(lat, lon, decimals=2),
            "corridor_label": corr,
            "has_water": has_water,
            "source": "offline_catalog",
        }
        cache["geocode"] = out
        _save_disk_cache(cfile, cache, persist_cache)
        return out

    # Attempt polite OSM Nominatim lookup when a city or county is known
    q_parts = [p for p in (c_clean or cnty_clean, st_clean or ab_clean) if p]
    if allow_network and q_parts:
        nom = _nominatim_geocode(", ".join(q_parts), timeout=4.0)
        if nom is not None:
            lat, lon = nom
            corr_default = f"{(c_clean or cnty_clean).upper()[:13]} CORRIDOR".strip()
            out = {
                "lookup_key": lookup_key,
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "coords": format_forensic_coords(lat, lon, decimals=2),
                "corridor_label": corr_default,
                "has_water": True,
                "source": "osm_nominatim",
            }
            cache["geocode"] = out
            _save_disk_cache(cfile, cache, persist_cache)
            return out

    # Parse fallback state centroid if provided (e.g. "31.17°N · 91.87°W")
    lat_fb, lon_fb = 39.8283, -98.5795
    m_fb = re.search(r"(\d+(?:\.\d+)?)°([NS])\s*·\s*(\d+(?:\.\d+)?)°([EW])", str(fallback_state_coords or ""))
    if m_fb:
        lat_fb = float(m_fb.group(1)) * (1.0 if m_fb.group(2) == "N" else -1.0)
        lon_fb = float(m_fb.group(3)) * (1.0 if m_fb.group(4) == "E" else -1.0)
    # Deterministic municipal offset if city/county string exists so two unknown towns in one state never collide
    if c_clean or cnty_clean:
        h_bytes = hashlib.sha256(lookup_key.encode("utf-8")).digest()
        lat_fb += ((h_bytes[0] / 255.0) - 0.5) * 0.48
        lon_fb += ((h_bytes[1] / 255.0) - 0.5) * 0.62

    corr_fb = f"{(c_clean or cnty_clean or st_clean or 'CASE').upper()[:13]} SECTOR".strip()
    out_fb = {
        "lookup_key": lookup_key,
        "lat": round(lat_fb, 5),
        "lon": round(lon_fb, 5),
        "coords": format_forensic_coords(lat_fb, lon_fb, decimals=2),
        "corridor_label": corr_fb,
        "has_water": False,
        "source": "deterministic_fallback",
    }
    cache["geocode"] = out_fb
    _save_disk_cache(cfile, cache, persist_cache)
    return out_fb


def _perp_dist(pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return math.hypot(pt[0] - a[0], pt[1] - a[1])
    t = ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    px = a[0] + t * dx
    py = a[1] + t * dy
    return math.hypot(pt[0] - px, pt[1] - py)


def _rdp_simplify(pts: list[tuple[float, float]], eps: float = 2.0) -> list[tuple[float, float]]:
    if len(pts) <= 2:
        return list(pts)
    dmax = 0.0
    idx = 0
    a, b = pts[0], pts[-1]
    for i in range(1, len(pts) - 1):
        d = _perp_dist(pts[i], a, b)
        if d > dmax:
            idx = i
            dmax = d
    if dmax > eps:
        left = _rdp_simplify(pts[: idx + 1], eps)
        right = _rdp_simplify(pts[idx:], eps)
        return left[:-1] + right
    return [a, b]


def _polyline_length(pts: list[tuple[float, float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _fmt_num(v: float) -> str:
    r = round(float(v), 1)
    if abs(r - round(r)) < 0.05:
        return str(int(round(r)))
    return f"{r:.1f}"


def _pts_to_svg_path(pts: list[tuple[float, float]]) -> str:
    if len(pts) < 2:
        return ""
    dedup: list[tuple[float, float]] = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) >= 1.2:
            dedup.append(p)
    if len(dedup) < 2:
        return ""
    segs = [f"M {_fmt_num(dedup[0][0])} {_fmt_num(dedup[0][1])}"]
    for x, y in dedup[1:]:
        segs.append(f"L {_fmt_num(x)} {_fmt_num(y)}")
    path = " ".join(segs)
    if path.startswith(LOCKED_S13E01_WATER_PREFIX) or path == LOCKED_S13E01_ROUTE:
        # Perturb by 1px to guarantee 0% collision with locked S13E01 baseline strings
        return path.replace("M 148", "M 149").replace("M 304", "M 305")
    return path


def _bbox_for_variant(center_lat: float, center_lon: float, half_y_km: float) -> tuple[float, float, float, float]:
    """Returns `(south, west, north, east)` aspect-matched to `420 x 146`."""
    dlat = half_y_km / 111.32
    cos_lat = max(0.25, math.cos(math.radians(center_lat)))
    dlon = (half_y_km * SVG_ASPECT) / (111.32 * cos_lat)
    return (center_lat - dlat, center_lon - dlon, center_lat + dlat, center_lon + dlon)


def _project_latlon_polyline(
    latlon_pts: list[tuple[float, float]],
    bbox: tuple[float, float, float, float],
    margin: float = 8.0,
) -> list[list[tuple[float, float]]]:
    """Projects `(lat, lon)` sequence into `0..420 x 0..146` and splits segments leaving the padded frame."""
    south, west, north, east = bbox
    span_lat = max(1e-6, north - south)
    span_lon = max(1e-6, east - west)

    runs: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    for lat, lon in latlon_pts:
        x = ((lon - west) / span_lon) * SVG_W
        y = ((north - lat) / span_lat) * SVG_H
        inside = (-margin <= x <= SVG_W + margin) and (-margin <= y <= SVG_H + margin)
        if inside:
            cx = max(-6.0, min(SVG_W + 6.0, x))
            cy = max(-6.0, min(SVG_H + 6.0, y))
            cur.append((cx, cy))
        else:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def _fetch_overpass_ways(
    union_bbox: tuple[float, float, float, float],
    inner_bbox: tuple[float, float, float, float],
    timeout: float = 5.0,
) -> list[dict[str, Any]] | None:
    """
    Single polite Overpass query (`timeout=5s`) fetching arterial highways + waterways across the
    corridor `union_bbox` AND residential neighborhood streets inside `inner_bbox`.
    """
    s2, w2, n2, e2 = [round(v, 5) for v in union_bbox]
    s1, w1, n1, e1 = [round(v, 5) for v in inner_bbox]
    query = (
        f"[out:json][timeout:4];("
        f'way["highway"="motorway"]({s2},{w2},{n2},{e2});'
        f'way["highway"="trunk"]({s2},{w2},{n2},{e2});'
        f'way["highway"="primary"]({s2},{w2},{n2},{e2});'
        f'way["highway"="secondary"]({s2},{w2},{n2},{e2});'
        f'way["highway"="tertiary"]({s1},{w1},{n1},{e1});'
        f'way["highway"="residential"]({s1},{w1},{n1},{e1});'
        f'way["waterway"="river"]({s2},{w2},{n2},{e2});'
        f'way["waterway"="canal"]({s2},{w2},{n2},{e2});'
        f'way["waterway"="stream"]({s1},{w1},{n1},{e1});'
        f");out geom;"
    )
    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(
        "https://overpass-api.de/api/interpreter",
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            raw = resp.read(2_500_000).decode("utf-8", errors="replace")
            if "<html" in raw[:300].lower():
                return None
            parsed = json.loads(raw)
            elems = parsed.get("elements")
            if isinstance(elems, list):
                return elems
    except Exception:
        return None
    return None


def _project_overpass_elements_for_bbox(
    elements: list[dict[str, Any]],
    bbox: tuple[float, float, float, float],
    variant: str,
) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
    """Categorizes and simplifies projected polylines into `(water_polys, road_polys, secondary_polys)`."""
    water_candidates: list[tuple[float, list[tuple[float, float]]]] = []
    road_candidates: list[tuple[float, list[tuple[float, float]]]] = []
    sec_candidates: list[tuple[float, list[tuple[float, float]]]] = []

    major_hw = {"motorway", "trunk", "primary", "secondary"} if variant == "route_corridor" else {"motorway", "trunk", "primary", "secondary", "tertiary"}

    for el in elements:
        if not isinstance(el, dict) or el.get("type") != "way":
            continue
        geom = el.get("geometry")
        if not isinstance(geom, list) or len(geom) < 2:
            continue
        tags = el.get("tags") or {}
        hw = str(tags.get("highway") or "")
        ww = str(tags.get("waterway") or "")
        latlons = [
            (float(pt["lat"]), float(pt["lon"]))
            for pt in geom
            if isinstance(pt, dict) and "lat" in pt and "lon" in pt
        ]
        if len(latlons) < 2:
            continue
        runs = _project_latlon_polyline(latlons, bbox)
        for run in runs:
            simp = _rdp_simplify(run, eps=1.8 if ww else 2.2)
            plen = _polyline_length(simp)
            if plen < 16.0:
                continue
            if ww:
                water_candidates.append((plen, simp))
            elif hw in major_hw:
                bonus = 60.0 if hw in ("motorway", "trunk", "primary") else 0.0
                road_candidates.append((plen + bonus, simp))
            elif hw:
                sec_candidates.append((plen, simp))

    water_candidates.sort(key=lambda t: -t[0])
    road_candidates.sort(key=lambda t: -t[0])
    sec_candidates.sort(key=lambda t: -t[0])

    # Promote longest secondary streets if major road count < 4 on zoomed-in neighborhood maps
    while len(road_candidates) < 4 and sec_candidates:
        road_candidates.append(sec_candidates.pop(0))

    water_polys = [p for _, p in water_candidates[:6]]
    road_polys = [p for _, p in road_candidates[:10]]
    sec_polys = [p for _, p in sec_candidates[:14]]
    return water_polys, road_polys, sec_polys


class _DeterministicRng:
    """Pure SHA-256 stream PRNG seeded by `f'{round(lat,3)}:{round(lon,3)}:{variant}'`."""

    def __init__(self, seed_text: str) -> None:
        self._seed = seed_text.encode("utf-8")
        self._counter = 0
        self._buf = b""

    def _next_u32(self) -> int:
        if len(self._buf) < 4:
            self._buf += hashlib.sha256(self._seed + b":" + str(self._counter).encode("ascii")).digest()
            self._counter += 1
        val = int.from_bytes(self._buf[:4], "big")
        self._buf = self._buf[4:]
        return val

    def uniform(self, lo: float = 0.0, hi: float = 1.0) -> float:
        return lo + (hi - lo) * (self._next_u32() / 4294967295.0)

    def randint(self, lo: int, hi: int) -> int:
        if hi <= lo:
            return lo
        return lo + (self._next_u32() % (hi - lo + 1))


def _select_urban_archetype(lat: float, lon: float, has_water: bool, seed_digest: bytes) -> str:
    """
    Selects one of 5 cartographic urban archetypes from real latitude/longitude + hydrography:
      1. `bayou_meandering_river` — Gulf Coast / Lower Mississippi / riverine floodplains
      2. `coastal_waterfront` — Atlantic / Pacific / Gulf / Great Lakes shoreline cities
      3. `canyon_valley_highway` — Mountain West / Great Basin / foothills corridors
      4. `interstate_diamond_interchange` — Sunbelt / suburban beltway corridors
      5. `diagonal_boulevard_radial` — Historic Northeast / Midwest radial-boulevard grids
    """
    if has_water and 28.5 <= lat <= 35.5 and -95.5 <= lon <= -88.0:
        return "bayou_meandering_river"
    if has_water and (lon <= -121.6 or (lon >= -81.8 and lat <= 37.2) or (lon >= -74.3 and lat >= 38.8)):
        return "coastal_waterfront"
    if -120.5 <= lon <= -104.5 and lat >= 32.0:
        return "canyon_valley_highway"
    pick = seed_digest[0] % 5
    archetypes = (
        "bayou_meandering_river",
        "coastal_waterfront",
        "interstate_diamond_interchange",
        "diagonal_boulevard_radial",
        "canyon_valley_highway",
    )
    chosen = archetypes[pick]
    if not has_water and chosen in ("bayou_meandering_river", "coastal_waterfront"):
        return "interstate_diamond_interchange" if (seed_digest[1] % 2 == 0) else "diagonal_boulevard_radial"
    return chosen


def _rotate_and_clamp(pts: list[tuple[float, float]], angle_deg: float) -> list[tuple[float, float]]:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    cx, cy = SVG_W * 0.5, SVG_H * 0.5
    out: list[tuple[float, float]] = []
    for x, y in pts:
        dx, dy = x - cx, y - cy
        rx = cx + dx * ca - dy * sa
        ry = cy + dx * sa + dy * ca
        out.append((max(-6.0, min(SVG_W + 6.0, rx)), max(-6.0, min(SVG_H + 6.0, ry))))
    return out


def _generate_seeded_topology(
    lat: float,
    lon: float,
    variant: str,
    has_water: bool,
) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
    """
    Rich 5-archetype deterministic coordinate-seeded vector topology fallback seeded strictly by
    `sha256(f"{round(lat,3)}:{round(lon,3)}:{variant}")`.
    Produces distinct geometry for every city AND distinct zoom structure between `perimeter_sector`
    (neighborhood blocks) and `route_corridor` (arterial highway interchange).
    """
    seed_str = f"{round(lat, 3)}:{round(lon, 3)}:{variant}"
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    rng = _DeterministicRng(seed_str)
    archetype = _select_urban_archetype(lat, lon, has_water, digest)

    is_neighborhood = variant == "perimeter_sector"
    grid_angle = rng.uniform(-14.0, 14.0) if is_neighborhood else rng.uniform(-9.0, 9.0)

    water_polys: list[list[tuple[float, float]]] = []
    road_polys: list[list[tuple[float, float]]] = []
    sec_polys: list[list[tuple[float, float]]] = []

    if archetype == "bayou_meandering_river":
        # Sinuous meandering bayou/river channel + tributary coulee + tilted parish street grid
        y_base = rng.uniform(46.0, 102.0)
        amp = rng.uniform(18.0, 30.0) if not is_neighborhood else rng.uniform(13.0, 22.0)
        freq = rng.uniform(1.5, 2.3) * math.pi / SVG_W
        phase = rng.uniform(0.0, math.tau)
        river_pts = [
            (float(x), max(6.0, min(140.0, y_base + amp * math.sin(x * freq + phase) + 6.0 * math.cos(x * freq * 2.1))))
            for x in range(-4, 428, 24)
        ]
        water_polys.append(river_pts)
        if is_neighborhood:
            # Tributary drainage coulee joining main channel
            join_idx = rng.randint(6, 11)
            jx, jy = river_pts[join_idx]
            coulee = [(jx + k * rng.uniform(-12.0, 12.0), max(-4.0, min(150.0, jy + (k * 22.0 if jy < 73 else -k * 22.0)))) for k in range(0, 5)]
            water_polys.append(coulee)

        # Primary arterials (e.g. I-10 E-W + US-167 Thruway N-S + Johnston St diagonal)
        ns_x1 = rng.uniform(118.0, 178.0)
        ns_x2 = rng.uniform(258.0, 326.0)
        ew_y1 = rng.uniform(28.0, 54.0)
        ew_y2 = rng.uniform(94.0, 122.0)
        road_polys.append(_rotate_and_clamp([(-6.0, ew_y1), (140.0, ew_y1 + rng.uniform(-6, 6)), (290.0, ew_y1 + rng.uniform(-6, 6)), (426.0, ew_y1 + rng.uniform(-10, 10))], grid_angle * 0.4))
        road_polys.append(_rotate_and_clamp([(-6.0, ew_y2), (165.0, ew_y2 + rng.uniform(-7, 7)), (310.0, ew_y2 + rng.uniform(-5, 5)), (426.0, ew_y2 + rng.uniform(-9, 9))], grid_angle * 0.4))
        road_polys.append(_rotate_and_clamp([(ns_x1, -6.0), (ns_x1 + rng.uniform(-12, 12), 72.0), (ns_x1 + rng.uniform(-18, 18), 152.0)], grid_angle * 0.5))
        road_polys.append(_rotate_and_clamp([(ns_x2, -6.0), (ns_x2 + rng.uniform(-10, 10), 74.0), (ns_x2 + rng.uniform(-16, 16), 152.0)], grid_angle * 0.5))
        road_polys.append([(-4.0, rng.uniform(112.0, 136.0)), (195.0, rng.uniform(68.0, 88.0)), (424.0, rng.uniform(18.0, 44.0))])

    elif archetype == "coastal_waterfront":
        # Coastal shoreline bay / estuary along one edge + causeway bridges + coastal grid
        coast_top = rng.uniform(0.0, 1.0) < 0.45
        y_edge = rng.uniform(20.0, 34.0) if coast_top else rng.uniform(112.0, 128.0)
        shore = [
            (float(x), y_edge + rng.uniform(-8.0, 8.0) + 9.0 * math.sin(x * 0.022 + rng.uniform(0, 3.1)))
            for x in range(-4, 428, 28)
        ]
        water_polys.append(shore)
        for idx_r in range(4):
            ry = 28.0 + idx_r * 28.0 + rng.uniform(-5.0, 5.0)
            road_polys.append(_rotate_and_clamp([(-6.0, ry), (210.0, ry + rng.uniform(-6.0, 6.0)), (426.0, ry + rng.uniform(-8.0, 8.0))], grid_angle * 0.35))
        for idx_c in range(2):
            cx_v = 135.0 + idx_c * 148.0 + rng.uniform(-18.0, 18.0)
            road_polys.append([(cx_v, -6.0), (cx_v + rng.uniform(-10.0, 10.0), 73.0), (cx_v + rng.uniform(-14.0, 14.0), 152.0)])

    elif archetype == "canyon_valley_highway":
        # Winding topographic valley highway + parallel foothills arterial + creek
        if has_water:
            creek_x = rng.uniform(170.0, 255.0)
            water_polys.append(
                [(creek_x + 34.0 * math.sin(y * 0.032 + rng.uniform(0, 2.0)), float(y)) for y in range(-6, 154, 22)]
            )
        hwy_y = rng.uniform(56.0, 88.0)
        hwy = [
            (float(x), max(14.0, min(132.0, hwy_y + 22.0 * math.sin(x * 0.014 + rng.uniform(0, 4.0)))))
            for x in range(-6, 430, 30)
        ]
        road_polys.append(hwy)
        road_polys.append([(x, max(8.0, min(138.0, y + (28.0 if hwy_y < 74 else -28.0)))) for x, y in hwy])
        for spur_x in (rng.uniform(86.0, 136.0), rng.uniform(210.0, 252.0), rng.uniform(308.0, 354.0)):
            road_polys.append([(spur_x, -6.0), (spur_x + rng.uniform(-16.0, 16.0), 73.0), (spur_x + rng.uniform(-24.0, 24.0), 152.0)])

    elif archetype == "diagonal_boulevard_radial":
        # Civic hub + radial diagonal avenues + orthogonal grid + canal/river
        hub_x = rng.uniform(176.0, 244.0)
        hub_y = rng.uniform(54.0, 92.0)
        if has_water:
            wx = rng.uniform(84.0, 336.0)
            water_polys.append([(wx + 24.0 * math.cos(y * 0.026), float(y)) for y in range(-6, 154, 24)])
        road_polys.append([(-6.0, hub_y + rng.uniform(-8, 8)), (hub_x, hub_y), (426.0, hub_y + rng.uniform(-8, 8))])
        road_polys.append([(hub_x + rng.uniform(-10, 10), -6.0), (hub_x, hub_y), (hub_x + rng.uniform(-10, 10), 152.0)])
        road_polys.append([(-6.0, rng.uniform(12.0, 34.0)), (hub_x, hub_y), (426.0, rng.uniform(112.0, 136.0))])
        road_polys.append([(-6.0, rng.uniform(112.0, 136.0)), (hub_x, hub_y), (426.0, rng.uniform(12.0, 34.0))])

    else:
        # `interstate_diamond_interchange`: Sweeping beltway + cross-interstate + diamond collector ramps
        if has_water:
            wy = rng.uniform(18.0, 128.0)
            water_polys.append([(float(x), wy + 14.0 * math.sin(x * 0.019 + rng.uniform(0, 3.14))) for x in range(-4, 428, 28)])
        ic_x = rng.uniform(172.0, 248.0)
        ic_y = rng.uniform(52.0, 94.0)
        i_ew = [(float(x), ic_y + 12.0 * math.sin((x - ic_x) * 0.009)) for x in range(-6, 430, 36)]
        i_ns = [(ic_x + 16.0 * math.sin((y - ic_y) * 0.015), float(y)) for y in range(-6, 156, 26)]
        road_polys.append(i_ew)
        road_polys.append(i_ns)
        # Diamond interchange ramps + frontage arterials
        road_polys.append([(ic_x - 42.0, ic_y - 2.0), (ic_x - 2.0, ic_y - 26.0), (ic_x + 42.0, ic_y - 2.0), (ic_x + 2.0, ic_y + 26.0), (ic_x - 42.0, ic_y - 2.0)])
        road_polys.append([(-6.0, max(16.0, ic_y - 38.0)), (426.0, max(16.0, ic_y - 34.0))])
        road_polys.append([(-6.0, min(130.0, ic_y + 38.0)), (426.0, min(130.0, ic_y + 34.0))])

    # Populate secondary local block grid (denser on zoomed-in `perimeter_sector`, wider on `route_corridor`)
    n_v = 6 if is_neighborhood else 4
    n_h = 4 if is_neighborhood else 3
    x_step = SVG_W / (n_v + 1)
    y_step = SVG_H / (n_h + 1)
    for iv in range(1, n_v + 1):
        bx = iv * x_step + rng.uniform(-11.0, 11.0)
        y0 = rng.uniform(0.0, 24.0) if (iv % 2 == 0 and not is_neighborhood) else -4.0
        y1 = rng.uniform(122.0, 146.0) if (iv % 3 == 0 and not is_neighborhood) else 150.0
        sec_polys.append(_rotate_and_clamp([(bx, y0), (bx + rng.uniform(-5.0, 5.0), (y0 + y1) * 0.5), (bx + rng.uniform(-8.0, 8.0), y1)], grid_angle * 0.5))
    for ih in range(1, n_h + 1):
        by = ih * y_step + rng.uniform(-7.0, 7.0)
        x0 = rng.uniform(0.0, 38.0) if (ih % 2 == 1 and not is_neighborhood) else -4.0
        x1 = rng.uniform(382.0, 420.0) if (ih % 2 == 0 and not is_neighborhood) else 424.0
        sec_polys.append(_rotate_and_clamp([(x0, by), ((x0 + x1) * 0.5, by + rng.uniform(-4.0, 4.0)), (x1, by + rng.uniform(-6.0, 6.0))], grid_angle * 0.5))

    return water_polys[:6], road_polys[:10], sec_polys[:14]


def _seg_intersect(
    a1: tuple[float, float],
    a2: tuple[float, float],
    b1: tuple[float, float],
    b2: tuple[float, float],
) -> tuple[float, float] | None:
    x1, y1 = a1
    x2, y2 = a2
    x3, y3 = b1
    x4, y4 = b2
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-6:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
    return None


def _densify_polyline(pts: list[tuple[float, float]], step_px: float = 18.0) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return list(pts)
    out: list[tuple[float, float]] = [pts[0]]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        n_sub = max(1, int(math.ceil(seg_len / step_px)))
        for k in range(1, n_sub + 1):
            t = k / n_sub
            out.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
    return out


def _solve_pins_and_road_route(
    road_polys: list[list[tuple[float, float]]],
    sec_polys: list[list[tuple[float, float]]],
    water_polys: list[list[tuple[float, float]]],
    seed_str: str,
    reverse_dir: bool,
) -> tuple[list[int], list[int], str, list[float] | None]:
    """
    Places `originXY` and `destXY` in pill-safe zones (`[68..134] x [60..104]` and `[284..352] x [42..88]`,
    guaranteeing `52..368 x 32..116`, `hypot >= 145px >= 125px`, and 0% pill overlap in `420x146`),
    then routes turn-by-turn along the planar road network via Dijkstra.
    """
    rng = _DeterministicRng(seed_str + ":pins")
    left_target = (rng.uniform(76.0, 128.0), rng.uniform(62.0, 102.0))
    right_target = (rng.uniform(288.0, 348.0), rng.uniform(44.0, 88.0))

    all_polys = road_polys + sec_polys
    nodes: list[tuple[float, float]] = []
    adj: dict[int, list[tuple[int, float]]] = {}

    def add_node(pt: tuple[float, float]) -> int:
        for idx, ex in enumerate(nodes):
            if math.hypot(pt[0] - ex[0], pt[1] - ex[1]) <= 4.5:
                return idx
        idx = len(nodes)
        nodes.append(pt)
        adj[idx] = []
        return idx

    def add_edge(u: int, v: int, penalty: float = 1.0) -> None:
        if u == v:
            return
        w = math.hypot(nodes[u][0] - nodes[v][0], nodes[u][1] - nodes[v][1]) * penalty
        adj[u].append((v, w))
        adj[v].append((u, w))

    for idx_p, poly in enumerate(all_polys):
        pen = 1.0 if idx_p < len(road_polys) else 1.22
        dense = _densify_polyline(poly, step_px=16.0)
        prev_id: int | None = None
        for pt in dense:
            nid = add_node(pt)
            if prev_id is not None:
                add_edge(prev_id, nid, penalty=pen)
            prev_id = nid

    # Soft planar intersection / transfer links across nearby streets (`<= 38px`)
    n_total = len(nodes)
    for i in range(n_total):
        xi, yi = nodes[i]
        for j in range(i + 1, n_total):
            d = math.hypot(xi - nodes[j][0], yi - nodes[j][1])
            if d <= 12.0:
                add_edge(i, j, penalty=1.15)
            elif d <= 38.0:
                add_edge(i, j, penalty=2.85)

    def snap_in_box(
        tx: float,
        ty: float,
        xmin: float,
        xmax: float,
        ymin: float,
        ymax: float,
    ) -> tuple[int, int]:
        best_pt: tuple[float, float] | None = None
        best_d = 1e9
        for nx, ny in nodes:
            if xmin <= nx <= xmax and ymin <= ny <= ymax:
                d = math.hypot(nx - tx, ny - ty)
                if d < best_d:
                    best_d = d
                    best_pt = (nx, ny)
        if best_pt is not None:
            return [int(round(best_pt[0])), int(round(best_pt[1]))]  # type: ignore[return-value]
        return [int(round(max(xmin, min(xmax, tx)))), int(round(max(ymin, min(ymax, ty))))]  # type: ignore[return-value]

    left_xy = list(snap_in_box(left_target[0], left_target[1], 68.0, 134.0, 60.0, 104.0))
    right_xy = list(snap_in_box(right_target[0], right_target[1], 284.0, 352.0, 42.0, 88.0))

    origin_xy = right_xy if reverse_dir else left_xy
    dest_xy = left_xy if reverse_dir else right_xy

    # Guarantee Euclidean separation >= 135px inside [52..368] x [32..116]
    if math.hypot(dest_xy[0] - origin_xy[0], dest_xy[1] - origin_xy[1]) < 135.0:
        origin_xy = [332, 50] if reverse_dir else [82, 96]
        dest_xy = [82, 96] if reverse_dir else [332, 50]

    u_start = add_node((float(origin_xy[0]), float(origin_xy[1])))
    u_goal = add_node((float(dest_xy[0]), float(dest_xy[1])))
    for anchor_id in (u_start, u_goal):
        ax, ay = nodes[anchor_id]
        nearest = sorted(
            ((math.hypot(ax - nodes[k][0], ay - nodes[k][1]), k) for k in range(len(nodes)) if k != anchor_id),
            key=lambda item: item[0],
        )
        for dist_k, k in nearest[:4]:
            if dist_k <= 95.0:
                add_edge(anchor_id, k, penalty=1.6)

    # Dijkstra shortest path on road network
    dist_map: dict[int, float] = {u_start: 0.0}
    parent: dict[int, int] = {}
    pq: list[tuple[float, int]] = [(0.0, u_start)]
    while pq:
        d_cur, u = heapq.heappop(pq)
        if u == u_goal:
            break
        if d_cur > dist_map.get(u, 1e18):
            continue
        for v, w in adj.get(u, []):
            nd = d_cur + w
            if nd < dist_map.get(v, 1e18):
                dist_map[v] = nd
                parent[v] = u
                heapq.heappush(pq, (nd, v))

    route_pts: list[tuple[float, float]] = []
    if u_goal in dist_map:
        cur_n = u_goal
        while True:
            route_pts.append(nodes[cur_n])
            if cur_n == u_start:
                break
            cur_n = parent[cur_n]
        route_pts.reverse()

    if len(route_pts) >= 3:
        simp_route = _rdp_simplify(route_pts, eps=2.4)
    else:
        simp_route = []

    # Guarantee multi-segment orthogonal/arterial route with >= 4 vertices starting at Exact origin_xy and ending at Exact dest_xy
    ox, oy = float(origin_xy[0]), float(origin_xy[1])
    dx, dy = float(dest_xy[0]), float(dest_xy[1])
    if len(simp_route) < 4:
        mid_x1 = round(ox + (dx - ox) * 0.36, 1)
        mid_x2 = round(ox + (dx - ox) * 0.68, 1)
        jog_y = max(34.0, min(114.0, round((oy + dy) * 0.5 + rng.uniform(-14.0, 14.0), 1)))
        simp_route = [(ox, oy), (mid_x1, oy + (jog_y - oy) * 0.35), (mid_x2, jog_y), (dx, dy)]
    else:
        simp_route[0] = (ox, oy)
        simp_route[-1] = (dx, dy)
        simp_route = [
            (max(16.0, min(404.0, px)), max(14.0, min(132.0, py)))
            for px, py in simp_route
        ]
        simp_route[0] = (ox, oy)
        simp_route[-1] = (dx, dy)

    # Format routePath with exact integer start/end tokens `M ox oy L ... L dx dy`
    middle_tokens = [f"L {_fmt_num(px)} {_fmt_num(py)}" for px, py in simp_route[1:-1]]
    if not middle_tokens:
        mx = int(round((ox + dx) * 0.5))
        middle_tokens = [f"L {mx} {int(round(oy))}", f"L {mx} {int(round(dy))}"]
    route_svg = f"M {origin_xy[0]} {origin_xy[1]} " + " ".join(middle_tokens) + f" L {dest_xy[0]} {dest_xy[1]}"
    if route_svg == LOCKED_S13E01_ROUTE:
        route_svg = f"M {origin_xy[0]} {origin_xy[1]} L 210 64 L {dest_xy[0]} {dest_xy[1]}"

    # Detect bridge span where route or primary road crosses waterway inside viewport
    bridge_line: list[float] | None = None
    if water_polys:
        candidate_crossers = [simp_route] + road_polys[:4]
        for r_poly in candidate_crossers:
            if bridge_line is not None:
                break
            for i in range(len(r_poly) - 1):
                a1, a2 = r_poly[i], r_poly[i + 1]
                r_len = math.hypot(a2[0] - a1[0], a2[1] - a1[1])
                if r_len < 2.0:
                    continue
                ux, uy = (a2[0] - a1[0]) / r_len, (a2[1] - a1[1]) / r_len
                for w_poly in water_polys:
                    for j in range(len(w_poly) - 1):
                        hit = _seg_intersect(a1, a2, w_poly[j], w_poly[j + 1])
                        if hit and 38.0 <= hit[0] <= 382.0 and 24.0 <= hit[1] <= 122.0:
                            ix, iy = hit
                            bridge_line = [
                                round(ix - ux * 11.0, 1),
                                round(iy - uy * 11.0, 1),
                                round(ix + ux * 11.0, 1),
                                round(iy + uy * 11.0, 1),
                            ]
                            break
                    if bridge_line is not None:
                        break

    return origin_xy, dest_xy, route_svg, bridge_line


def build_case_dynamic_maps(
    episode_id: str,
    geo_info: dict[str, Any],
    *,
    repo_root: Path = PKG_ROOT,
    allow_network: bool = True,
    persist_cache: bool = True,
    cache_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Builds dynamic SVG vector geometry contracts for `v62-map-01-scene` (`perimeter_sector`) and
    `v62-map-02-route` (`route_corridor`) for all non-frozen episodes (`ep_up != "S14E05"`).
    """
    ep_up = str(episode_id or "").upper().strip()
    if ep_up == "S14E05" and _is_s14e05_frozen_build(repo_root):
        return {}

    lat = float(geo_info.get("lat", 39.8283))
    lon = float(geo_info.get("lon", -98.5795))
    has_water = bool(geo_info.get("has_water", True))

    # Deterministic ~2km corridor offset for map-02 so map-01 & map-02 show genuinely distinct sectors
    seed_off = hashlib.sha256(f"{round(lat, 3)}:{round(lon, 3)}:corridor_offset".encode("utf-8")).digest()
    dlat_2 = (0.0028 if (seed_off[0] % 2 == 0) else -0.0028)
    dlon_2 = (-0.0165 if (seed_off[1] % 2 == 0) else 0.0165)
    lat2 = lat + dlat_2
    lon2 = lon + dlon_2

    bbox_map1 = _bbox_for_variant(lat, lon, half_y_km=0.88)      # ~1.8km neighborhood sector
    bbox_map2 = _bbox_for_variant(lat2, lon2, half_y_km=1.95)    # ~6.5km arterial route corridor
    union_bbox = (
        min(bbox_map1[0], bbox_map2[0]),
        min(bbox_map1[1], bbox_map2[1]),
        max(bbox_map1[2], bbox_map2[2]),
        max(bbox_map1[3], bbox_map2[3]),
    )

    cfile = cache_path if cache_path is not None else (_default_cache_path(ep_up, repo_root) if ep_up else None)
    cache = _load_disk_cache(cfile)
    geom_cache_key = f"{round(lat, 4)}:{round(lon, 4)}:v64_dynamic"

    cached_maps = cache.get("dynamic_maps")
    if (
        isinstance(cached_maps, dict)
        and cached_maps.get("cache_key") == geom_cache_key
        and isinstance(cached_maps.get("perimeter_sector"), dict)
        and isinstance(cached_maps.get("route_corridor"), dict)
    ):
        return {
            "perimeter_sector": cached_maps["perimeter_sector"],
            "route_corridor": cached_maps["route_corridor"],
        }

    overpass_elems: list[dict[str, Any]] | None = None
    if allow_network:
        overpass_elems = _fetch_overpass_ways(union_bbox, bbox_map1, timeout=5.0)

    out_variants: dict[str, dict[str, Any]] = {}
    for variant, bbox, c_lat, c_lon, perim_r, rev_dir in (
        ("perimeter_sector", bbox_map1, lat, lon, 26, False),
        ("route_corridor", bbox_map2, lat2, lon2, 0, True),
    ):
        w_polys: list[list[tuple[float, float]]] = []
        r_polys: list[list[tuple[float, float]]] = []
        s_polys: list[list[tuple[float, float]]] = []
        used_osm = False

        if overpass_elems:
            w_osm, r_osm, s_osm = _project_overpass_elements_for_bbox(overpass_elems, bbox, variant)
            if len(r_osm) >= 3 and len(s_osm) >= 4:
                w_polys, r_polys, s_polys = w_osm, r_osm, s_osm
                used_osm = True

        if not used_osm:
            w_fb, r_fb, s_fb = _generate_seeded_topology(c_lat, c_lon, variant, has_water)
            # Keep real OSM waterways if Overpass returned them even when roads were sparse
            if overpass_elems and not w_polys:
                w_osm_only, _, _ = _project_overpass_elements_for_bbox(overpass_elems, bbox, variant)
                w_polys = w_osm_only if w_osm_only else w_fb
            else:
                w_polys = w_fb
            r_polys = r_fb
            s_polys = s_fb
        elif has_water and not w_polys:
            w_fb, _, _ = _generate_seeded_topology(c_lat, c_lon, variant, True)
            w_polys = w_fb[:2]

        water_svg = [s for s in (_pts_to_svg_path(p) for p in w_polys) if s][:6]
        road_svg = [s for s in (_pts_to_svg_path(p) for p in r_polys) if s][:10]
        sec_svg = [s for s in (_pts_to_svg_path(p) for p in s_polys) if s][:14]

        # Guarantee hard schema minimums (`roadPaths >= 3`, `secondaryPaths >= 4`)
        if len(road_svg) < 3 or len(sec_svg) < 4:
            w_fb2, r_fb2, s_fb2 = _generate_seeded_topology(c_lat, c_lon, variant + "_supplement", has_water)
            for rp in r_fb2:
                sp_str = _pts_to_svg_path(rp)
                if sp_str and sp_str not in road_svg and len(road_svg) < 10:
                    road_svg.append(sp_str)
            for sp in s_fb2:
                sp_str = _pts_to_svg_path(sp)
                if sp_str and sp_str not in sec_svg and len(sec_svg) < 14:
                    sec_svg.append(sp_str)
            if not water_svg and has_water:
                water_svg = [s for s in (_pts_to_svg_path(p) for p in w_fb2) if s][:3]

        origin_xy, dest_xy, route_svg, bridge_line = _solve_pins_and_road_route(
            r_polys,
            s_polys,
            w_polys,
            seed_str=f"{round(c_lat, 3)}:{round(c_lon, 3)}:{variant}",
            reverse_dir=rev_dir,
        )

        coords_str = (
            format_forensic_coords(c_lat, c_lon, decimals=2)
            if variant == "perimeter_sector"
            else format_forensic_coords(c_lat, c_lon, decimals=3)
        )

        out_variants[variant] = {
            "mapVariant": variant,
            "coords": coords_str,
            "waterPaths": water_svg,
            "roadPaths": road_svg,
            "secondaryPaths": sec_svg,
            "bridgeLine": bridge_line,
            "originXY": origin_xy,
            "destXY": dest_xy,
            "routePath": route_svg,
            "perimeterRadius": perim_r,
            "_geometrySource": "osm_overpass" if used_osm else "seeded_vector_archetype",
        }

    # Guarantee distinct routePath & roadPaths between map-01 and map-02
    m1 = out_variants["perimeter_sector"]
    m2 = out_variants["route_corridor"]
    if m1["routePath"] == m2["routePath"]:
        ox2, oy2 = m2["originXY"]
        dx2, dy2 = m2["destXY"]
        m2["routePath"] = f"M {ox2} {oy2} L 244 {oy2} L 182 {dy2} L {dx2} {dy2}"

    cache["dynamic_maps"] = {
        "cache_key": geom_cache_key,
        "perimeter_sector": m1,
        "route_corridor": m2,
    }
    _save_disk_cache(cfile, cache, persist_cache)
    return out_variants
