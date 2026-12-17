"""Shared constants. Owned by the lead; workers import from here and do not edit it."""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
UPLOADS_DIR = DATA_DIR / "uploads"
MODELS_DIR = BACKEND_DIR / "models"
DB_PATH = Path(os.environ.get("CARBONTRACE_DB", str(DATA_DIR / "carbontrace.db")))

# Official OpenAI-compatible GMI Cloud API and documented text model:
# https://docs.gmicloud.ai/model-quickstarts/text/deepseek-ai-deepseek-v3-1-terminus
# Keys are read at request time in copilot.py; never include them in API responses.
GMI_CLOUD_BASE_URL_DEFAULT = "https://api.gmi-serving.com/v1"
GMI_CLOUD_MODEL_DEFAULT = "deepseek-ai/DeepSeek-V3.1-Terminus"

UCI_RAW_CSV = RAW_DIR / "Steel_industry_data.csv"
DEMO_ARTIFACTS_PATH = MODELS_DIR / "demo_artifacts.joblib"

# --- Emission factors (every number shown in the UI must cite one of these) ---
GRID_EF_TCO2_PER_MWH = 0.675
GRID_EF_SOURCE = "CEA CO2 Baseline Database v22.0 (FY2025-26 weighted average)"
GRID_EF_PILL = "CEA v22.0"
GRID_EF_OPTIONS = [
    {"value": 0.675, "label": "FY2025-26 weighted average", "source": "CEA v22.0"},
    {"value": 0.710, "label": "FY2024-25 weighted average", "source": "CEA v22.0"},
    {"value": 0.727, "label": "FY2023-24 (CCTS baseline year)", "source": "CEA v22.0"},
]

# 74.1 kg CO2/GJ x 43 GJ/t x ~0.84 kg/L = 2.68 kg CO2 per litre
DIESEL_EF_KGCO2_PER_L = 2.68
DIESEL_EF_SOURCE = "IPCC 2006 Guidelines defaults for gas/diesel oil (74.1 kg CO2/GJ, NCV 43 GJ/t, density ~0.84 kg/L)"

# --- Operating assumptions (editable, always labelled as assumptions) ---
DG_KWH_PER_LITRE = 3.5          # typical DG set yield (0.20-0.30 L/kWh => 3.3-5.0 kWh/L), used to convert avoided diesel into grid kWh
DIESEL_PRICE_INR_PER_L = 98.55  # Pune retail, 9 Dec 2026 (goodreturns.in; steady ~98.55-98.68 through Dec 2026)
SOLAR_WINDOW_HOURS = (10, 16)   # 10:00 inclusive to 16:00 exclusive
DAYS_PER_MONTH = 30.4375

CANONICAL_COLUMNS = [
    "timestamp", "kwh", "kvarh_lag", "kvarh_lead", "power_factor",
    "diesel_litres", "tonnes_produced", "shift", "load_type",
]
UPLOAD_TEMPLATE_COLUMNS = [
    "timestamp", "kwh", "kvarh", "power_factor",
    "diesel_litres", "tonnes_produced", "shift", "load_type",
]
LOAD_TYPES = ["Light", "Medium", "Maximum"]
SHIFTS = {"A": (6, 14), "B": (14, 22), "C": (22, 6)}

# --- Demo preset ---
DEMO_PLANT = {
    "name": "Sample Forgings Pvt Ltd (demo)",
    "location": "Pune, Maharashtra",
    "product": "Forged steel components",
    "state": "MH",
}
DEMO_VALUE_ADDED_LAKH_PER_MONTH = 30.0
DEMO_DATA_NOTES = [
    "Load profile: UCI Steel Industry Energy Consumption dataset (id 851, CC BY 4.0), "
    "35,040 readings at 15-minute intervals from a steel plant in Gwangyang, South Korea.",
    "The Indian tariff and the CEA grid factor are an overlay: 'if this load profile ran in India'.",
    "The diesel log and production sheet are labelled synthetic samples, not measurements.",
    "The dataset's own CO2 column is ignored; emissions are computed as kWh x grid factor.",
]

# --- CBAM card: published values where verified, all user-editable (see research/real_data.md) ---
CBAM_MARKUPS = {2026: 10, 2027: 20, 2028: 30}
CBAM_ILLUSTRATIVE = {
    # EU default value for India, CN 7326 (other articles of iron or steel), direct emissions,
    # primary-verified in Implementing Regulation (EU) 2025/2621 as corrected by (EU) 2026/1740.
    # Still labelled illustrative: the user must substitute the value for their exact CN subheading.
    "default_tco2_per_t": 4.91,
    # Purchased-steel precursor: India default for qualifying rolled/continuous-cast CN 7207
    # semi-finished steel, same primary source. The demo assumes that product form; forged CN 7207
    # variants use 4.32 instead.
    "precursor_tco2_per_t": 4.27,
    # CBAM certificate price, Q3 2026, European Commission DG TAXUD "Price of CBAM certificates" page.
    "ets_price_eur": 82.32,
    # ECB euro reference rate, 16 Dec 2026.
    "eur_inr": 98.58,
}
