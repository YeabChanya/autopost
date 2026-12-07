import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import SocialAccountsView from './SocialAccountsView.vue'

const socialApi = vi.hoisted(() => ({
  connectSocialAccount: vi.fn(),
  disconnectSocialAccount: vi.fn(),
  listSocialAccountCandidates: vi.fn(),
  listSocialAccounts: vi.fn(),
  reauthorizeSocialAccount: vi.fn(),
  selectSocialAccountCandidate: vi.fn(),
  validateSocialAccount: vi.fn(),
}))
const routeState = vi.hoisted(() => ({ query: {} }))

vi.mock('@/services/socialAccounts', () => socialApi)
vi.mock('vue-router', () => ({ useRoute: () => routeState }))

describe('SocialAccountsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeState.query = { transaction: 'oauth-transaction' }
    socialApi.listSocialAccounts.mockResolvedValue([])
    socialApi.listSocialAccountCandidates.mockResolvedValue([{
      id: 'candidate-1',
      platform: 'FACEBOOK',
      external_account_id: 'page-1',
      account_name: 'Selected Page',
      username: null,
      account_type: 'PAGE',
      profile_image_url: null,
      scopes: ['pages_show_list'],
      token_expires_at: null,
      metadata_json: {},
    }])
    socialApi.selectSocialAccountCandidate.mockResolvedValue({})
  })

  it('lets the user select an account discovered by OAuth', async () => {
    const wrapper = mount(SocialAccountsView)
    await flushPromises()

    expect(wrapper.text()).toContain('Choose accounts to connect')
    expect(wrapper.text()).toContain('Selected Page')
    await wrapper.get('.candidate-list button').trigger('click')

    expect(socialApi.selectSocialAccountCandidate).toHaveBeenCalledWith(
      'oauth-transaction',
      'candidate-1',
    )
  })

  it('does not expose provider tokens in account details', async () => {
    socialApi.listSocialAccountCandidates.mockResolvedValue([])
    socialApi.listSocialAccounts.mockResolvedValue([{
      id: 'account-1',
      platform: 'YOUTUBE',
      external_account_id: 'channel-1',
      account_name: 'Channel',
      username: '@channel',
      account_type: 'CHANNEL',
      profile_image_url: null,
      is_active: true,
      connection_status: 'CONNECTED',
      connection_error: null,
      scopes: ['youtube.readonly'],
      token_expires_at: null,
      last_synced_at: null,
      connected_at: null,
      last_validated_at: null,
      last_refreshed_at: null,
      metadata_json: {},
      created_at: '2026-01-01T00:00:00Z',
      access_token: undefined,
    }])
    const wrapper = mount(SocialAccountsView)
    await flushPromises()

    expect(wrapper.text()).toContain('Channel')
    expect(wrapper.text()).not.toContain('access_token')
  })
})
