"""Muğla Akıllı Göz configuration parameters."""

# Belediye saha tespit sistemi varsayılanları
CITY_ISSUE_CATEGORIES = {
    "road_surface": {
        "label": "Yol Yüzeyi",
        "color": "#a83a2f",
        "examples": ["pothole"],
    },
    "traffic_sign": {
        "label": "Trafik Levhası",
        "color": "#3a5a80",
        "examples": ["damaged_sign", "missing_sign", "obscured_sign"],
    },
    "road_marking": {
        "label": "Yol Çizgileri",
        "color": "#9a6b2f",
        "examples": ["faded_lane_marking", "missing_crosswalk", "faded_stop_line"],
    },
    "sidewalk_accessibility": {
        "label": "Kaldırım ve Erişilebilirlik",
        "color": "#6b3f7a",
        "examples": ["broken_sidewalk", "blocked_sidewalk", "missing_curb_ramp"],
    },
    "street_lighting": {
        "label": "Aydınlatma",
        "color": "#d4920b",
        "examples": ["damaged_light", "dark_segment", "missing_lighting"],
    },
    "drainage_environment": {
        "label": "Drenaj ve Çevre",
        "color": "#3d8b6e",
        "examples": ["blocked_drain", "illegal_dumping", "flooding_risk"],
    },
    "public_transport": {
        "label": "Toplu Ulaşım",
        "color": "#2a6496",
        "examples": ["damaged_stop", "unsafe_stop_access", "missing_shelter"],
    },
    "safety_hazard": {
        "label": "Güvenlik Riski",
        "color": "#c4652a",
        "examples": ["roadside_obstacle"],
    },
}

CITY_ISSUE_TYPE_LABELS = {
    "pothole": "Çukur",
    "cracking": "Yüzey çatlağı",
    "surface_cracking": "Yüzey çatlağı",
    "surface_water": "Yüzey su birikimi",
    "patching": "Yama bozulması",
    "damaged_sign": "Hasarlı trafik levhası",
    "missing_sign": "Eksik trafik levhası",
    "obscured_sign": "Görünürlüğü engellenmiş levha",
    "faded_lane_marking": "Silinmiş şerit çizgisi",
    "missing_crosswalk": "Eksik yaya geçidi",
    "faded_stop_line": "Silinmiş dur çizgisi",
    "broken_sidewalk": "Bozuk kaldırım",
    "blocked_sidewalk": "Engellenmiş kaldırım",
    "missing_curb_ramp": "Eksik kaldırım rampası",
    "damaged_light": "Hasarlı aydınlatma",
    "dark_segment": "Yetersiz aydınlatılmış kesim",
    "missing_lighting": "Eksik aydınlatma",
    "blocked_drain": "Tıkalı mazgal",
    "illegal_dumping": "Kaçak atık dökümü",
    "flooding_risk": "Su baskını riski",
    "damaged_stop": "Hasarlı durak",
    "unsafe_stop_access": "Güvensiz durak erişimi",
    "missing_shelter": "Eksik durak gölgeliği",
    "blocked_visibility": "Görüş engeli",
    "barrier_damage": "Bariyer hasarı",
    "roadside_obstacle": "Yol kenarı engeli",
    "visible_issue": "Görsel saha tespiti",
}


def city_issue_type_label(issue_type: str | None) -> str:
    """Return a Turkish display label for a city issue type code."""
    if not issue_type:
        return "Bilinmeyen tespit"
    return CITY_ISSUE_TYPE_LABELS.get(issue_type, issue_type.replace("_", " ").capitalize())

SEVERITY_LEVELS = {
    "low": {"label": "Düşük", "weight": 1, "color": "#6b8f71"},
    "medium": {"label": "Orta", "weight": 2, "color": "#9a6b2f"},
    "high": {"label": "Yüksek", "weight": 3, "color": "#c4652a"},
    "critical": {"label": "Kritik", "weight": 4, "color": "#a83a2f"},
}

DEFAULT_CITY_VEHICLE_TYPES = [
    "Temizlik Aracı",
    "Belediye Otobüsü",
    "Saha Denetim Aracı",
    "Zabıta / Denetim Aracı",
    "Fen İşleri Hizmet Aracı",
]

MUGLA_MAP_BOUNDS = [[36.35, 27.15], [37.60, 29.75]]

MUGLA_DISTRICTS = {
    "bodrum": {"label": "Bodrum", "center": [37.0344, 27.4305], "bbox": [36.88, 37.22, 27.22, 27.72]},
    "datca": {"label": "Datça", "center": [36.7284, 27.6842], "bbox": [36.58, 36.95, 27.20, 28.08]},
    "marmaris": {"label": "Marmaris", "center": [36.8550, 28.2742], "bbox": [36.50, 37.08, 27.78, 28.55]},
    "ula": {"label": "Ula", "center": [37.1049, 28.4167], "bbox": [36.70, 37.20, 28.20, 28.62]},
    "mentese": {"label": "Menteşe", "center": [37.2153, 28.3636], "bbox": [36.92, 37.35, 28.08, 28.70]},
    "milas": {"label": "Milas", "center": [37.3122, 27.7804], "bbox": [37.02, 37.55, 27.52, 28.20]},
    "yatagan": {"label": "Yatağan", "center": [37.3403, 28.1403], "bbox": [37.15, 37.50, 27.95, 28.43]},
    "kavaklidere": {"label": "Kavaklıdere", "center": [37.4441, 28.3647], "bbox": [37.28, 37.62, 28.18, 28.72]},
    "koycegiz": {"label": "Köyceğiz", "center": [36.9779, 28.6892], "bbox": [36.78, 37.18, 28.48, 29.08]},
    "ortaca": {"label": "Ortaca", "center": [36.8391, 28.7646], "bbox": [36.62, 36.98, 28.58, 28.94]},
    "dalaman": {"label": "Dalaman", "center": [36.7667, 28.8000], "bbox": [36.58, 36.95, 28.66, 29.08]},
    "fethiye": {"label": "Fethiye", "center": [36.6590, 29.1263], "bbox": [36.45, 36.92, 28.88, 29.38]},
    "seydikemer": {"label": "Seydikemer", "center": [36.6436, 29.3494], "bbox": [36.38, 37.18, 29.05, 29.75]},
}

# Economic parameters
EOCK = 0.12  # Economic Opportunity Cost of Capital (discount rate)
FEP = 0.075  # Foreign Exchange Premium
NTP = 0.01   # Non-Tradable Premium
SCF = 1 / (1 + FEP)  # Standard Conversion Factor = 0.930

# Analysis parameters
ANALYSIS_PERIOD = 20  # years from first year of operation
BASE_YEAR = 2026
RESIDUAL_VALUE_FACTOR = 0.75  # % of EPC as residual value at end of analysis

# Vehicle classes
VEHICLE_CLASSES = ["Cars", "Buses_LGV", "HGV", "Semi_Trailers"]

VEHICLE_CLASS_LABELS = {
    "Cars": "Cars / Light Vehicles",
    "Buses_LGV": "Buses & Light Goods Vehicles",
    "HGV": "Heavy Goods Vehicles",
    "Semi_Trailers": "Semi-Trailers / Articulated",
}

# Vehicle Operating Costs (USD/vehicle-km) — from Highway-1 model
# These are representative values; actual values depend on IRI/roughness
VOC_RATES = {
    "without_project": {
        "Cars": 0.180,
        "Buses_LGV": 0.490,
        "HGV": 0.930,
        "Semi_Trailers": 1.600,
    },
    "with_project": {
        "Cars": 0.126,
        "Buses_LGV": 0.343,
        "HGV": 0.650,
        "Semi_Trailers": 1.120,
    },
}

# Value of Time (USD/vehicle-km) — from Highway-1 model
VOT_RATES = {
    "without_project": {
        "Cars": 0.040,
        "Buses_LGV": 0.110,
        "HGV": 0.210,
        "Semi_Trailers": 0.353,
    },
    "with_project": {
        "Cars": 0.028,
        "Buses_LGV": 0.078,
        "HGV": 0.148,
        "Semi_Trailers": 0.247,
    },
}

# Accident Costs (USD/vehicle-km) — from Highway-1 model
ACCIDENT_RATES = {
    "without_project": {
        "Cars": 0.013,
        "Buses_LGV": 0.035,
        "HGV": 0.070,
        "Semi_Trailers": 0.114,
    },
    "with_project": {
        "Cars": 0.009,
        "Buses_LGV": 0.025,
        "HGV": 0.050,
        "Semi_Trailers": 0.080,
    },
}

# Traffic growth defaults
DEFAULT_TRAFFIC_GROWTH_RATE = 0.035  # 3.5% (GDP-linked)
GDP_GROWTH_RATE = 0.035  # Turkey average
TRAFFIC_GDP_ELASTICITY = 1.0  # Conservative default

# Generated traffic
PRICE_ELASTICITY_DEMAND = -0.5  # From Highway-1 model

# Maintenance costs (USD/km) — representative values
MAINTENANCE_COSTS = {
    "without_project": {
        "routine_annual": 2560,       # USD/km/year
        "major_periodic": 600000,     # USD/km
        "major_frequency_years": 10,
    },
    "with_project": {
        "routine_annual": 4500,       # USD/km/year
        "periodic": 91100,            # USD/km
        "periodic_frequency_years": 10,
        "major": 214795,              # USD/km (end of life)
    },
}

# Construction cost benchmarks (USD/km) — for validation
CONSTRUCTION_COST_BENCHMARKS = {
    "gravel_to_paved_rural": {"low": 250000, "typical": 400000, "high": 600000},
    "gravel_to_paved_urban": {"low": 500000, "typical": 800000, "high": 1500000},
    "rehabilitation_paved": {"low": 100000, "typical": 200000, "high": 400000},
    "new_dual_carriageway": {"low": 1000000, "typical": 2000000, "high": 4000000},
}

# Construction phasing defaults
DEFAULT_CONSTRUCTION_YEARS = 3
DEFAULT_CONSTRUCTION_PHASING = {1: 0.40, 2: 0.30, 3: 0.30}

# Economic conversion factors
ECONOMIC_CONVERSION = {
    "imported_materials_share": 0.40,
    "local_materials_share": 0.20,
    "skilled_labour_share": 0.15,
    "unskilled_labour_share": 0.15,
    "tax_share": 0.10,
    "shadow_wage_unskilled": 0.70,  # Factor applied to market wage
    "skilled_labour_factor": 1.00,
}

# Road capacity defaults (vehicles/day)
ROAD_CAPACITY = {
    "single_lane_gravel": 1000,
    "two_lane_gravel": 3000,
    "two_lane_paved": 8000,
    "dual_carriageway": 25000,
}

# IRI benchmarks by surface type (m/km)
IRI_BENCHMARKS = {
    "paved_good": {"min": 2, "max": 4},
    "paved_fair": {"min": 4, "max": 6},
    "paved_poor": {"min": 6, "max": 10},
    "gravel_good": {"min": 6, "max": 10},
    "gravel_fair": {"min": 10, "max": 14},
    "gravel_poor": {"min": 14, "max": 20},
    "earth": {"min": 12, "max": 25},
}

# Sensitivity analysis defaults
SENSITIVITY_VARIABLES = {
    "construction_cost": {"test_range": [-0.20, -0.10, 0.10, 0.20, 0.30]},
    "traffic_volume": {"test_range": [-0.30, -0.20, -0.10, 0.10, 0.20]},
    "traffic_growth": {"test_range": [-0.02, -0.01, 0.01, 0.02]},  # Absolute change
    "voc_savings": {"test_range": [-0.30, -0.20, -0.10, 0.10]},
    "discount_rate": {"test_values": [0.06, 0.08, 0.10, 0.12, 0.15, 0.18]},
    "construction_delay": {"test_values": [1, 2, 3]},  # Additional years
}

# WorldPop parameters
WORLDPOP_API_URL = "https://api.worldpop.org/v1/services/stats"
WORLDPOP_DATASET = "wpgppop"
WORLDPOP_YEAR = 2020
WORLDPOP_RASTER_URL = "https://data.worldpop.org/GIS/Population/Global_2000_2020/{year}/TUR/tur_ppp_{year}.tif"
WORLDPOP_RASTER_DIR = "data/worldpop"
POPULATION_BUFFERS_KM = [2.0, 5.0, 10.0]
TURKEY_POPULATION_GROWTH_RATE = 0.012  # ~1.2% per year for Turkey

# Density classification thresholds (people/km²)
DENSITY_THRESHOLDS = {
    "rural": 150,       # < 150/km²
    "peri-urban": 1500,  # 150–1500/km²
    "urban": float("inf"),  # > 1500/km²
}

# Turkey poverty estimates (TUIK 2023)
POVERTY_HEADCOUNT_RATIO = {
    "rural": 0.18,
    "peri-urban": 0.12,
    "urban": 0.08,
    "national": 0.14,
}

# Equity parameters
POVERTY_LINE_USD_DAY = 2.15  # World Bank international poverty line
WALKING_SPEED_KMH = 4.5
CYCLING_SPEED_KMH = 15
VEHICLE_SPEED_GRAVEL_KMH = 40
VEHICLE_SPEED_PAVED_KMH = 70
