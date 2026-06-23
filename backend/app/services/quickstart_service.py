import hashlib
import hmac
import logging
import random
import re
from typing import Any

from app.core.config import get_settings
from app.services.supabase_anon_client import get_supabase_anon_client
from app.services.supabase_client import get_supabase_client

logger = logging.getLogger("askmeinsurance.quickstart")

ADJECTIVES = [
    "Brave", "Calm", "Crazy", "Bold", "Bright", "Clear", "Deep", "Fair", "Fierce", "Firm",
    "Free", "Giant", "Grand", "Happy", "Keen", "Kind", "Lively", "Lone", "Loud", "Mighty",
    "Noble", "Pure", "Quick", "Rare", "Rich", "Safe", "Sharp", "Silent", "Sleek", "Slow",
    "Smart", "Soft", "Stark", "Still", "Strong", "Swift", "Tall", "True", "Warm", "Wise",
    "Agile", "Amber", "Ancient", "Arctic", "Ashen", "Azure", "Busy", "Coastal", "Cool", "Crisp",
]
VERBS = [
    "Acting", "Bending", "Blazing", "Breaking", "Building", "Calling", "Chasing", "Climbing",
    "Crossing", "Dancing", "Diving", "Drawing", "Drifting", "Falling", "Finding", "Flying",
    "Following", "Forming", "Growing", "Guiding", "Holding", "Hunting", "Joining", "Keeping",
    "Leaping", "Lifting", "Linking", "Marking", "Moving", "Opening", "Passing", "Racing",
    "Raising", "Reaching", "Rising", "Rolling", "Running", "Sailing", "Shaping", "Shifting",
    "Singing", "Soaring", "Spinning", "Striking", "Turning", "Wandering", "Watching", "Weaving", "Winning", "Working",
]
NOUNS = [
    "Anchor", "Arrow", "Beacon", "Bird", "Bridge", "Canyon", "Cloud", "Coast", "Compass",
    "Creek", "Dawn", "Deer", "Ember", "Field", "Forest", "Harbor", "Hill", "Island", "Lake",
    "Lantern", "Light", "Lion", "Meadow", "Moon", "Mountain", "Ocean", "Path", "Peak",
    "Pillar", "Pine", "Ridge", "River", "Rock", "Shield", "Shore", "Sky", "Star", "Stone",
    "Summit", "Valley", "Willow", "Wind", "Wolf", "Wood", "Brook", "Cliff", "Crest", "Dune", "Falcon", "Flame",
]

# Letters only, 6–60 chars — any case accepted (normalised to lowercase internally)
MNEMONIC_RE = re.compile(r"^[a-zA-Z]{6,60}$")
MAX_RETRIES = 20


def _generate_candidate() -> str:
    return random.choice(ADJECTIVES) + random.choice(VERBS) + random.choice(NOUNS)


def _to_email(mnemonic_id: str) -> str:
    return f"{mnemonic_id.strip().lower()}@guest.askmeinsurance.app"


def _derive_password(mnemonic_id: str) -> str:
    secret = get_settings().quickstart_secret
    return hmac.new(secret.encode(), mnemonic_id.strip().lower().encode(), hashlib.sha256).hexdigest()


def _get_user_by_email(email: str) -> Any | None:
    """Return the Supabase user object for the given email, or None if not found."""
    admin = get_supabase_client()
    users = admin.auth.admin.list_users()
    for user in users:
        if user.email == email:
            return user
    return None


class QuickstartService:
    def generate_unique_mnemonic(self) -> str:
        for _ in range(MAX_RETRIES):
            candidate = _generate_candidate()
            if _get_user_by_email(_to_email(candidate)) is None:
                return candidate
        raise RuntimeError("Could not generate a unique mnemonic ID. Please try again.")

    def validate_mnemonic(self, mnemonic_id: str) -> None:
        if not MNEMONIC_RE.match(mnemonic_id.strip()):
            raise ValueError(
                "Invalid ID format. Use letters only, no spaces or symbols (e.g. CrazyActingBird)."
            )

    def sign_in(self, mnemonic_id: str, company: str | None, is_new: bool) -> dict:
        self.validate_mnemonic(mnemonic_id)
        email = _to_email(mnemonic_id)
        password = _derive_password(mnemonic_id)
        admin = get_supabase_client()

        existing_user = _get_user_by_email(email)
        logger.info("sign_in: email=%s is_new=%s exists=%s", email, is_new, existing_user is not None)

        if not is_new and existing_user is None:
            raise LookupError("This ID doesn't exist. Please generate a new one.")

        if existing_user is None:
            result = admin.auth.admin.create_user({
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {
                    "mnemonic_id": mnemonic_id,
                    "company": company or "",
                    "source": "quickstart",
                },
            })
            user_id: str = result.user.id
            logger.info("Created new quickstart user: user_id=%s", user_id)
        else:
            user_id = existing_user.id

        # Always sync the derived password so sign-in is reliable regardless of
        # how the user was originally created.
        admin.auth.admin.update_user_by_id(user_id, {"password": password})

        anon = get_supabase_anon_client()
        resp = anon.auth.sign_in_with_password({"email": email, "password": password})
        if not resp.session:
            raise RuntimeError("Failed to create session.")

        return {
            "access_token": resp.session.access_token,
            "refresh_token": resp.session.refresh_token,
            "expires_at": resp.session.expires_at,
            "mnemonic_id": mnemonic_id,
            "user_id": user_id,
        }


quickstart_service = QuickstartService()
