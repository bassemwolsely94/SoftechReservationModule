import { describe, it, expect } from 'vitest'
import { canSetWebrtc, serverFlag } from './pbxAccess'

describe('canSetWebrtc', () => {
  it('follows the server flag', () => {
    expect(canSetWebrtc({ can_set_webrtc: true })).toBe(true)
    expect(canSetWebrtc({ can_set_webrtc: false })).toBe(false)
    expect(canSetWebrtc({ role: 'call_center' })).toBe(false)
    expect(canSetWebrtc(null)).toBe(false)
  })
})

describe('serverFlag', () => {
  it('uses the server answer when it is sent', () => {
    expect(serverFlag({ can_configure_pbx: false }, 'can_configure_pbx', true)).toBe(false)
    expect(serverFlag({ can_configure_pbx: true }, 'can_configure_pbx', false)).toBe(true)
  })
  it('falls back to the matrix check when an older server leaves it out', () => {
    expect(serverFlag({ role: 'supervisor' }, 'can_configure_pbx', true)).toBe(true)
    expect(serverFlag({}, 'can_create_call_list', false)).toBe(false)
    expect(serverFlag(null, 'can_create_call_list', true)).toBe(true)
  })
})
