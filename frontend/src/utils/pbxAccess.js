// Who may store a SIP secret / remap a credentialed extension: the server's PBX-manager rule,
// exposed on /auth/me as can_set_webrtc (apps/pbx/access.py). Hides the editor; the server decides.
export function canSetWebrtc(user) {
  return !!user && !!user.can_set_webrtc
}

// A yes/no the server computes on /auth/me (e.g. can_configure_pbx, can_create_call_list: the
// matrix, or the pre-review rule while the module has no matrix rows). An older server that does not
// send the flag falls back to the screen's own matrix check.
export function serverFlag(user, key, fallback) {
  const v = user ? user[key] : undefined
  return typeof v === 'boolean' ? v : !!fallback
}
