"""Concurrency-safe sequential synthetic mobile identifier allocator for Store Excel export.

Business rules:
- Synthetic 10-digit identifiers must start ONLY with allowed digits: 1, 2, 3, 4, or 5.
- Never generate identifiers starting with 6, 7, 8, 9, or 0.
- Allocation is sequential within the configured [SYNTHETIC_MOBILE_START, SYNTHETIC_MOBILE_END] range.
- Configuration is disabled by default; missing configuration blocks export of suppliers
  lacking an actual mobile number with a clear configuration error.
- Never overwrites an OCR-extracted or manually entered mobile number.
- Persists assigned synthetic identifiers against Store and SyntheticMobileAllocation.
- Retired synthetic identifiers (e.g. replaced by manual entry) are permanently retired and never reused.
"""

import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Set

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models.store import Store, SyntheticMobileAllocation

logger = logging.getLogger("invoice_automation.synthetic_mobile")

ALLOWED_SYNTHETIC_FIRST_DIGITS: Set[str] = {"1", "2", "3", "4", "5"}
_ALLOCATION_LOCK = threading.Lock()


class SyntheticMobileConfigError(ValueError):
    """Raised when synthetic mobile configuration is missing or invalid."""


class SyntheticMobileExhaustedError(ValueError):
    """Raised when no unused synthetic mobile numbers remain in the configured range."""


@dataclass(frozen=True)
class SyntheticMobileRange:
    allowed_prefixes: Set[str]
    start: int
    end: int


def validate_synthetic_mobile_config(
    settings: Optional[Settings] = None,
) -> Optional[SyntheticMobileRange]:
    """Validate synthetic mobile settings.

    Returns:
        SyntheticMobileRange if configured and valid, or None if disabled/unconfigured.

    Raises:
        SyntheticMobileConfigError if partially configured or invalid.
    """
    cfg = settings or get_settings()

    raw_prefixes = (cfg.synthetic_mobile_prefixes or "").strip()
    if not raw_prefixes:
        raise SyntheticMobileConfigError(
            "SYNTHETIC_MOBILE_PREFIXES cannot be empty; allowed digits are 1, 2, 3, 4, 5."
        )

    prefixes = {p.strip() for p in raw_prefixes.split(",") if p.strip()}
    if not prefixes:
        raise SyntheticMobileConfigError(
            "SYNTHETIC_MOBILE_PREFIXES must specify at least one allowed starting digit (1-5)."
        )

    disallowed = prefixes - ALLOWED_SYNTHETIC_FIRST_DIGITS
    if disallowed:
        raise SyntheticMobileConfigError(
            f"Disallowed synthetic mobile prefix(es): {sorted(disallowed)}. "
            "Synthetic identifiers may only start with 1, 2, 3, 4, or 5."
        )

    start_raw = (cfg.synthetic_mobile_start or "").strip() if cfg.synthetic_mobile_start else ""
    end_raw = (cfg.synthetic_mobile_end or "").strip() if cfg.synthetic_mobile_end else ""

    # Disabled by default when neither start nor end is configured
    if not start_raw and not end_raw:
        return None

    if not start_raw or not end_raw:
        raise SyntheticMobileConfigError(
            "Both SYNTHETIC_MOBILE_START and SYNTHETIC_MOBILE_END must be configured together."
        )

    for label, val in [("SYNTHETIC_MOBILE_START", start_raw), ("SYNTHETIC_MOBILE_END", end_raw)]:
        if not re.fullmatch(r"[0-9]{10}", val):
            raise SyntheticMobileConfigError(
                f"{label} must be exactly 10 numeric digits (got '{val}')."
            )
        if val[0] not in prefixes:
            raise SyntheticMobileConfigError(
                f"{label} ('{val}') must start with an allowed prefix in {sorted(prefixes)}."
            )

    start_int = int(start_raw)
    end_int = int(end_raw)
    if start_int > end_int:
        raise SyntheticMobileConfigError(
            f"SYNTHETIC_MOBILE_START ({start_raw}) must be less than or equal to SYNTHETIC_MOBILE_END ({end_raw})."
        )

    # Ensure the contiguous numeric range does not cross into any disallowed first digit
    for d in range(int(start_raw[0]), int(end_raw[0]) + 1):
        if str(d) not in prefixes:
            raise SyntheticMobileConfigError(
                f"Configured range {start_raw}–{end_raw} overlaps disallowed starting digit '{d}'."
            )

    return SyntheticMobileRange(
        allowed_prefixes=prefixes,
        start=start_int,
        end=end_int,
    )


def retire_synthetic_mobile(
    db: Session,
    mobile_no: Optional[str],
    reason: str = "replaced_by_manual",
) -> None:
    """Permanently retire a synthetic mobile identifier so it is never reused."""
    if not mobile_no:
        return
    alloc = (
        db.query(SyntheticMobileAllocation)
        .filter(SyntheticMobileAllocation.mobile_no == mobile_no)
        .first()
    )
    if alloc:
        if alloc.status != "retired":
            alloc.status = "retired"
            alloc.retired_at = datetime.now(timezone.utc)
            db.flush()
            logger.info("Retired synthetic mobile identifier %s (%s)", mobile_no, reason)
    else:
        # Record legacy/orphan synthetic mobile as permanently retired
        db.add(
            SyntheticMobileAllocation(
                mobile_no=mobile_no,
                store_id=None,
                status="retired",
                retired_at=datetime.now(timezone.utc),
            )
        )
        db.flush()


def allocate_synthetic_mobile_for_store(
    db: Session,
    store: Store,
    settings: Optional[Settings] = None,
) -> str:
    """Assign and persist a unique 10-digit synthetic mobile identifier for a Store.

    - If store already has a valid 10-digit mobile_no (real or persisted synthetic),
      returns it unchanged without regenerating.
    - Otherwise allocates the next sequential unused 10-digit number in the configured range.
    - Thread-safe and concurrency-safe via _ALLOCATION_LOCK + DB primary key constraint.
    """
    if store.mobile_no and re.fullmatch(r"[0-9]{10}", store.mobile_no):
        return store.mobile_no

    mobile_range = validate_synthetic_mobile_config(settings)
    if mobile_range is None:
        raise SyntheticMobileConfigError(
            "Cannot export supplier(s) missing Mobile No.: No approved synthetic mobile "
            "placeholder range is configured (set SYNTHETIC_MOBILE_START and SYNTHETIC_MOBILE_END)."
        )

    with _ALLOCATION_LOCK:
        # Re-check after acquiring lock in case another thread populated this store
        db.refresh(store)
        if store.mobile_no and re.fullmatch(r"[0-9]{10}", store.mobile_no):
            return store.mobile_no

        # Collect all existing real + synthetic mobile numbers across all stores
        existing_store_mobiles = {
            row[0]
            for row in db.query(Store.mobile_no)
            .filter(Store.mobile_no.isnot(None), Store.mobile_no != "")
            .all()
        }
        existing_allocs = {
            row[0] for row in db.query(SyntheticMobileAllocation.mobile_no).all()
        }
        used_numbers = existing_store_mobiles | existing_allocs

        # Start sequentially after the highest previously allocated synthetic number in range
        highest_in_range = None
        for num_str in existing_allocs:
            if num_str.isdigit():
                val = int(num_str)
                if mobile_range.start <= val <= mobile_range.end:
                    if highest_in_range is None or val > highest_in_range:
                        highest_in_range = val

        candidate = (highest_in_range + 1) if highest_in_range is not None else mobile_range.start

        while candidate <= mobile_range.end:
            candidate_str = f"{candidate:010d}"
            first_digit = candidate_str[0]

            if first_digit not in mobile_range.allowed_prefixes:
                # Jump to next prefix block
                next_digit = int(first_digit) + 1
                candidate = next_digit * 1_000_000_000
                continue

            if candidate_str in used_numbers:
                candidate += 1
                continue

            try:
                with db.begin_nested():
                    alloc = SyntheticMobileAllocation(
                        mobile_no=candidate_str,
                        store_id=store.id,
                        status="active",
                    )
                    db.add(alloc)
                    db.flush()
            except IntegrityError:
                used_numbers.add(candidate_str)
                candidate += 1
                continue

            store.mobile_no = candidate_str
            store.mobile_source = "synthetic_placeholder"
            store.updated_at = datetime.now(timezone.utc)
            db.flush()
            logger.info(
                "Allocated synthetic mobile %s for Store %s (%s)",
                candidate_str,
                store.id,
                store.full_name,
            )
            return candidate_str

        raise SyntheticMobileExhaustedError(
            "Configured synthetic mobile placeholder range is exhausted. "
            "Expand SYNTHETIC_MOBILE_END to continue exporting suppliers without mobile numbers."
        )
