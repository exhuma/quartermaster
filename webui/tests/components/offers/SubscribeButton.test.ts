import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { put: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import SubscribeButton from '@/components/offers/SubscribeButton.vue'
import { useTeams } from '@/composables/useTeams'
import type { Offer } from '@/types/offer'
import type { OwnTeam } from '@/types/team'

const { teams } = useTeams()

function team(id: string, changes: Partial<OwnTeam> = {}): OwnTeam {
  return {
    id,
    title: id[0].toUpperCase() + id.slice(1),
    may_edit: true,
    editable_here: true,
    git: null,
    ...changes,
  }
}

function offer(...subscribed_by: Offer['subscribed_by']): Offer {
  return {
    address: 'design/ux',
    team: { id: 'design', title: 'Design' },
    description: '',
    since: '2026-12-01',
    latest_version: 'v2',
    subscribers: subscribed_by.length,
    subscribed_by,
  }
}

const follows = (id: string, version: string) => ({ id, title: id, version })

let wrapper: VueWrapper

function show(value: Offer): void {
  wrapper = mount(SubscribeButton, {
    props: { offer: value },
    attachTo: document.body,
  })
}

const dialog = () => document.querySelector('[role=dialog]')
const text = () => dialog()?.textContent?.replace(/\s+/g, ' ')

async function press(label: string): Promise<void> {
  const buttons = [...dialog()!.querySelectorAll('button')]
  buttons.find((b) => b.textContent?.trim() === label)!.click()
  await flushPromises()
}

beforeEach(() => vi.clearAllMocks())
afterEach(() => wrapper.unmount())

describe('SubscribeButton', () => {
  it.each([
    ['in no team', [], offer()],
    ['no editor', [team('events', { may_edit: false })], offer()],
    ['in the team that offers the kit', [team('design')], offer()],
    ['up to date', [team('events')], offer(follows('events', 'v2'))],
  ])('is not there for a user who is %s', (_who, own, value) => {
    teams.value = own
    show(value)
    expect(wrapper.find('button').exists()).toBe(false)
  })

  it('subscribes the only team to the latest version', async () => {
    teams.value = [team('events')]
    show(offer())
    await wrapper.find('button').trigger('click')
    expect(text()).toContain('All agents of Events get version v2')
    await press('Subscribe')
    expect(api.put).toHaveBeenCalledWith(
      '/api/teams/events/subscriptions/design/ux',
      { version: 'v2' }
    )
    expect(wrapper.emitted('subscribed')).toEqual([
      ['Events gets design/ux v2 now.'],
    ])
    expect(dialog()).toBeNull()
  })

  it('switches a team that follows an older version', async () => {
    teams.value = [team('events')]
    show(offer(follows('events', 'v1')))
    expect(wrapper.find('button').text()).toBe('Switch to v2')
    await wrapper.find('button').trigger('click')
    expect(text()).toContain('instead of v1')
  })

  it('says what to write for a team managed in git', async () => {
    const git = { source_url: null, rules_file: 'catalog.toml' }
    teams.value = [team('events', { editable_here: false, git })]
    show(offer())
    await wrapper.find('button').trigger('click')
    expect(dialog()!.querySelector('pre')!.textContent).toBe(
      '"design/ux" = "v2"'
    )
    expect(text()).not.toMatch(/Cancel|Subscribe$/)
  })

  it('stays open and says why when the server refuses', async () => {
    teams.value = [team('events')]
    vi.mocked(api.put).mockRejectedValue(new Error('No longer offered.'))
    show(offer())
    await wrapper.find('button').trigger('click')
    await press('Subscribe')
    expect(text()).toContain('No longer offered.')
    expect(wrapper.emitted('subscribed')).toBeUndefined()
  })
})
