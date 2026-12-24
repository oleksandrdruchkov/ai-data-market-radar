"""
collectors/aa_index.py
Artificial Analysis Intelligence Index (безкоштовний API) -> fct_aa_index.
Запасне джерело для головного графіка, якщо Epoch ECI перестане оновлюватись.

Вказуйте джерело: Artificial Analysis, https://artificialanalysis.ai/

Змінні: ARTIFICIAL_ANALYSIS_API_KEY (GitHub Secrets)
Запуск: python -m collectors.aa_index
"""

from __future__ import annotations

import os

import pandas as pd

from core import BaseCollector, RawItem, Skip
from core.http import get_with_retry

API_URL = "https://artificialanalysis.ai/api/v2/language/models/free"
SITE_URL = "https://artificialanalysis.ai/"
MAX_PAGES = 20   # запобіжник від нескінченної пагінації


class AaIndex(BaseCollector):
    source = "artificial_analysis"
    fact_source = "ARTIFICIAL_ANALYSIS"
    fact_table = "fct_aa_index"
    on_conflict = "source,external_id"
    tracks_presence = False

    def fetch(self):
        key = os.getenv("ARTIFICIAL_ANALYSIS_API_KEY", "").strip()
        if not key:
            raise RuntimeError("Немає ARTIFICIAL_ANALYSIS_API_KEY (GitHub Secrets)")
        page = 1
        while page <= MAX_PAGES:
            body = get_with_retry(API_URL, headers={"x-api-key": key}, params={"page": page}, timeout=60).json()
            version = body.get("intelligence_index_version")
            for m in body.get("data") or []:
                yield RawItem(external_id=str(m["id"]), payload={
                    "name": m.get("name"), "release_date": m.get("release_date"),
                    "creator": (m.get("model_creator") or {}).get("name"),
                    "intelligence": (m.get("evaluations") or {}).get("artificial_analysis_intelligence_index"),
                    "version": None if version is None else str(version)})
            if not (body.get("pagination") or {}).get("has_more"):
                break
            page += 1

    def parse(self, raw: RawItem) -> dict | None:
        p = raw.payload
        score = pd.to_numeric(p.get("intelligence"), errors="coerce")
        day = pd.to_datetime(p.get("release_date"), errors="coerce")
        if pd.isna(score) or pd.isna(day) or not p.get("name"):
            raise Skip(f"{p.get('name')}: немає балу або дати")
        return {
            "model_name": str(p["name"]).strip(),
            "organization": p.get("creator"),
            "release_date": day.date().isoformat(),
            "event_date": day.date().isoformat(),
            "intelligence": float(score),
            "index_version": p.get("version"),
            "source_url": SITE_URL,
            "extraction_method": "rule",
            "prompt_version": "aa_v1",
        }


if __name__ == "__main__":
    AaIndex().run()
