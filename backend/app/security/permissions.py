"""Katalog permission & role bawaan (RBAC).

Sumber kebenaran untuk seed database (migrasi 0002) dan pemeriksaan di kode.
`approval:decide` hanya boleh dimiliki role Manager, dan hanya akun manusia.
"""

from __future__ import annotations

from typing import Final

PERMISSIONS: Final[dict[str, tuple[str, bool]]] = {
    # code: (deskripsi, sensitif)
    "dashboard:read": ("Melihat Executive Dashboard", False),
    "system:read": ("Melihat status sistem & health check detail", False),
    "audit:read": ("Melihat audit log", True),
    "users:read": ("Melihat daftar user & role", False),
    "users:manage": ("Membuat/mengubah user, role, dan menonaktifkan akun", True),
    "settings:read": ("Melihat pengaturan (tanpa rahasia)", False),
    "settings:manage": ("Mengubah pengaturan sensitif & kredensial provider", True),
    "brain:read": ("Membaca Brain", False),
    "brain:write": ("Mengubah Brain (catatan terkunci, policy, playbook)", True),
    "missions:read": ("Melihat misi, template, KPI, dan antrean keputusan", False),
    "missions:manage": ("Membuat & mengelola misi", True),
    "approval:decide": ("Approve / Reject / Request Revision konten sebelum upload", True),
    "publishing:manage": ("Mengelola akun platform & jadwal upload", True),
    "kill_switch:toggle": ("Mengaktifkan / mematikan Kill Switch", True),
    "budget:manage": ("Mengubah batas anggaran", True),
}

MANAGER_ONLY_PERMISSIONS: Final[frozenset[str]] = frozenset(
    {"approval:decide", "settings:manage", "users:manage"}
)

ROLES: Final[dict[str, tuple[str, frozenset[str]]]] = {
    "manager": (
        "Human Manager: kendali penuh, satu-satunya yang boleh menyetujui upload.",
        frozenset(PERMISSIONS),
    ),
    "operator": (
        "Membantu operasional harian tanpa hak approval maupun pengaturan sensitif.",
        frozenset(
            {"dashboard:read", "system:read", "users:read", "settings:read", "brain:read", "missions:read"}
        ),
    ),
    "viewer": ("Hanya melihat dashboard.", frozenset({"dashboard:read", "missions:read"})),
}

for _role, (_desc, _perms) in ROLES.items():
    if _role != "manager":
        assert not (_perms & MANAGER_ONLY_PERMISSIONS), f"Role {_role} tidak boleh punya permission Manager"
    assert _perms <= set(PERMISSIONS), f"Role {_role} memakai permission tidak dikenal"
