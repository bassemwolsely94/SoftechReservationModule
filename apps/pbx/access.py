"""Who may manage the PBX credentials (role review fix round 1, C1 / I1).

One rule for: storing a SIP secret (ExtensionWebRTCView), remapping an extension that carries a
browser-phone credential, the supervisor listen/whisper endpoint, and the /auth/me flag
`can_set_webrtc` that hides the editor. Admin and supervisor, as before.
"""

PBX_MANAGER_ROLES = ('admin', 'supervisor')


def is_pbx_manager(profile) -> bool:
    return bool(profile and profile.is_active and profile.role in PBX_MANAGER_ROLES)


def can_configure_pbx(profile, action: str = 'edit') -> bool:
    """PBX settings (extension map, diagnostics, extension status, staff choices): the matrix
    `callcenter` grant (role review decision 5). While `callcenter` has no matrix rows (a database
    where seed_permissions never ran) the pre-review rule decides — the PBX managers — so an unseeded
    matrix never opens the settings to every role (role-review follow-up, 2026-12-13)."""
    if not (profile and profile.is_active):
        return False
    from core.middleware import module_access
    if 'callcenter' not in module_access.seeded_modules():
        return is_pbx_manager(profile)
    from core.permissions import matrix_allows
    return matrix_allows(profile, 'callcenter', action)
