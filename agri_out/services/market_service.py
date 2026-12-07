"""Agricultural Market Information Module (Report Section 18)."""

from __future__ import annotations

import datetime as dt
from typing import Any


class MarketService:
    """
    Retrieves reference crop prices (Paddy, Maize, Tomato, etc.) with explicit
    source, date, transport/fee net-return estimation, and decision-support disclaimer.
    """

    DISCLAIMER = (
        "Market prices are provided as decision support only and do not guarantee higher selling returns. "
        "Transport costs, mandi fees, grading quality, quantity, and local demand affect net profit."
    )

    REFERENCE_PRICES: dict[str, list[dict[str, Any]]] = {
        "Paddy": [
            {"market": "Mandya APMC", "price_per_quintal": 2340, "distance_km": 18, "transport_per_q": 95, "fee_pct": 1.5, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Mysuru Bandipalya", "price_per_quintal": 2410, "distance_km": 48, "transport_per_q": 210, "fee_pct": 2.0, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Local Village Procurement", "price_per_quintal": 2280, "distance_km": 4, "transport_per_q": 30, "fee_pct": 0.0, "source": "Local Cooperative Estimate"},
        ],
        "Maize": [
            {"market": "Davangere APMC", "price_per_quintal": 2180, "distance_km": 35, "transport_per_q": 140, "fee_pct": 1.5, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Hassan Mandi", "price_per_quintal": 2120, "distance_km": 22, "transport_per_q": 95, "fee_pct": 1.5, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Local Feed Mill Buyer", "price_per_quintal": 2090, "distance_km": 6, "transport_per_q": 40, "fee_pct": 0.0, "source": "Local Cooperative Estimate"},
        ],
        "Tomato": [
            {"market": "Kolar APMC", "price_per_quintal": 1850, "distance_km": 52, "transport_per_q": 240, "fee_pct": 2.0, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Bengaluru Yeshwanthpur", "price_per_quintal": 1980, "distance_km": 78, "transport_per_q": 340, "fee_pct": 2.5, "source": "Reference Mandi Feed (Offline Cache)"},
            {"market": "Taluk Rythu Bazaar", "price_per_quintal": 1720, "distance_km": 10, "transport_per_q": 65, "fee_pct": 0.5, "source": "Local Cooperative Estimate"},
        ],
    }

    def compare_markets(self, crop: str = "Paddy", quantity_quintals: float = 10.0) -> dict[str, Any]:
        crop_title = crop.strip().title()
        rows = self.REFERENCE_PRICES.get(crop_title, self.REFERENCE_PRICES["Paddy"])
        today_str = dt.date.today().isoformat()
        qty = max(0.5, float(quantity_quintals))

        evaluated = []
        for entry in rows:
            gross_per_q = float(entry["price_per_quintal"])
            fee_per_q = gross_per_q * (float(entry["fee_pct"]) / 100.0)
            transport_per_q = float(entry["transport_per_q"])
            net_per_q = gross_per_q - fee_per_q - transport_per_q
            evaluated.append(
                {
                    "crop": crop_title,
                    "market": entry["market"],
                    "date": today_str,
                    "source": entry["source"],
                    "distance_km": entry["distance_km"],
                    "gross_price_per_q": round(gross_per_q, 2),
                    "transport_per_q": round(transport_per_q, 2),
                    "market_fee_per_q": round(fee_per_q, 2),
                    "net_price_per_q": round(net_per_q, 2),
                    "estimated_net_total": round(net_per_q * qty, 2),
                }
            )

        evaluated.sort(key=lambda r: r["net_price_per_q"], reverse=True)
        return {
            "crop": crop_title,
            "quantity_quintals": qty,
            "best_net_market": evaluated[0]["market"] if evaluated else None,
            "markets": evaluated,
            "disclaimer": self.DISCLAIMER,
        }
