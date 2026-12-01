"""Repository protocol layer — domain must not know SQLite vs PostgreSQL.

Philosophy: interfaces now → SQLite today → PostgreSQL when DATABASE_URL is set.
Inventory/ledger stay on the shop book, never Redis.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class UserRecord:
    id: str
    name: str
    phone: str | None = None
    email: str | None = None
    pin_hash: str | None = None


@dataclass
class BusinessRecord:
    id: str
    slug: str
    legal_name: str
    owner_user_id: str
    trade_type: str = ""
    settings_json: str = "{}"


@dataclass
class BranchRecord:
    id: str
    business_id: str
    name: str
    is_default: bool = True


@dataclass
class MembershipRecord:
    user_id: str
    business_id: str
    role: str = "OWNER"


@dataclass
class DeviceSessionRecord:
    id: str
    user_id: str
    token_hash: str
    device_label: str = ""
    active_business_id: str | None = None
    active_branch_id: str | None = None


class UserRepository(Protocol):
    def get_by_id(self, user_id: str) -> UserRecord | None: ...
    def get_by_phone(self, phone: str) -> UserRecord | None: ...
    def get_by_email(self, email: str) -> UserRecord | None: ...
    def create(self, user: UserRecord) -> UserRecord: ...
    def set_pin_hash(self, user_id: str, pin_hash: str) -> None: ...


class BusinessRepository(Protocol):
    def get(self, business_id: str) -> BusinessRecord | None: ...
    def get_by_slug(self, slug: str) -> BusinessRecord | None: ...
    def list_for_user(self, user_id: str) -> list[tuple[BusinessRecord, str]]: ...
    def create(self, business: BusinessRecord) -> BusinessRecord: ...


class BranchRepository(Protocol):
    def list_for_business(self, business_id: str) -> list[BranchRecord]: ...
    def create(self, branch: BranchRecord) -> BranchRecord: ...
    def get_default(self, business_id: str) -> BranchRecord | None: ...


class MembershipRepository(Protocol):
    def add(self, member: MembershipRecord) -> None: ...
    def role_of(self, user_id: str, business_id: str) -> str | None: ...


class SessionRepository(Protocol):
    def create(self, session: DeviceSessionRecord) -> DeviceSessionRecord: ...
    def get_by_token_hash(self, token_hash: str) -> DeviceSessionRecord | None: ...
    def get_by_id(self, session_id: str) -> DeviceSessionRecord | None: ...
    def revoke(self, session_id: str) -> None: ...
    def set_active(
        self, session_id: str, business_id: str, branch_id: str | None
    ) -> None: ...


@dataclass
class Repositories:
    """Bundle for DI. Swap implementations without touching domain services."""
    users: UserRepository
    businesses: BusinessRepository
    branches: BranchRepository
    memberships: MembershipRepository
    sessions: SessionRepository
    extras: dict = field(default_factory=dict)
