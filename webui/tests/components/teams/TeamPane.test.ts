import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), put: vi.fn(), delete: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import TeamPane from '@/components/teams/TeamPane.vue'
import type { MandatoryKit, Subscription, TeamPage } from '@/types/team'

const design = { scope: 'team', team: 'design', title: 'Design' } as const
const company = { scope: 'company-wide', team: null, title: null } as const

function mandatory(
  address: string,
  lists: MandatoryKit['mandatory_by']
): MandatoryKit {
  return {
    address,
    description: '',
    broken: false,
    source: { kind: 'company-wide', team: null, title: null },
    mandatory_by: lists,
    removable: lists.includes(design),
  }
}

function subscription(
  address: string,
  version: string,
  latest: string | null
): Subscription {
  const id = address.split('/')[0]
  return {
    address,
    team: { id, title: id[0].toUpperCase() + id.slice(1) },
    description: '',
    version,
    latest_version: latest,
    available: latest !== null,
  }
}

const brand = mandatory('brand', [design])
const both = mandatory('privacy', [design, company])
const tone = mandatory('tone', [company])

function teamPage(changes: Partial<TeamPage> = {}): TeamPage {
  return {
    id: 'design',
    title: 'Design',
    may_edit: true,
    editable_here: true,
    git: null,
    agents_get: {
      mandatory: [brand, both, tone],
      unseen: [
        { address: 'legal/contracts', team: 'legal', team_title: 'Legal' },
        { address: 'old', team: null, team_title: null },
      ],
      other_kits: 283,
    },
    subscriptions: [
      subscription('programming/a11y', 'v1', 'v2'),
      subscription('legal/contracts', 'v1', null),
    ],
    offers: [
      {
        kit: 'ux',
        description: '',
        since: '2026-12-01',
        missing: false,
        subscribers: [
          { id: 'events', title: 'Events' },
          { id: 'legal', title: 'Legal' },
        ],
      },
      {
        kit: 'gone',
        description: '',
        since: '2026-12-01',
        missing: true,
        subscribers: [],
      },
    ],
    problems: ['Something is wrong.'],
    ...changes,
  }
}

function withMandatory(...kits: MandatoryKit[]): TeamPage {
  return teamPage({
    agents_get: { mandatory: kits, unseen: [], other_kits: 284 },
  })
}

let wrapper: VueWrapper

async function open(page: TeamPage): Promise<void> {
  vi.mocked(api.get).mockImplementation(async (path: string) =>
    path === '/api/teams/design' || path === '/api/company-catalog' ? page : []
  )
  const stub = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/catalog', name: 'kits', component: stub },
      { path: '/kit/:name/:version?', name: 'kit', component: stub },
      { path: '/offers', name: 'offers', component: stub },
    ],
  })
  wrapper = mount(TeamPane, {
    props: { id: page.id },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  await flushPromises()
}

const nameOf = (button: Element) =>
  button.getAttribute('aria-label') ?? button.textContent!.trim()
/** The names of all buttons, those of open dialogs last. */
const buttons = () => [...document.querySelectorAll('button')].map(nameOf)

async function click(name: string): Promise<void> {
  const found = [...document.querySelectorAll('button')].filter(
    (button) => nameOf(button) === name
  )
  found[found.length - 1].click()
  await flushPromises()
}

const row = (id: string) => document.getElementById(id)
const text = (id: string) => row(id)?.textContent?.replace(/\s+/g, ' ')

beforeEach(() => vi.clearAllMocks())
afterEach(() => wrapper.unmount())

describe('TeamPane', () => {
  it('offers each change an editor can make, and no other', async () => {
    await open(teamPage())
    expect(buttons()).toEqual([
      'Add mandatory kit',
      'Remove brand',
      'Remove legal/contracts',
      'Remove old',
      'Remove privacy',
      'Unsubscribe from programming/a11y',
      'Unsubscribe from legal/contracts',
      'Offer a kit',
      'Withdraw ux',
      'Withdraw gone',
    ])
  })

  it('offers no change to a member who is no editor, nor the problems', async () => {
    await open(teamPage({ may_edit: false }))
    expect(buttons()).toEqual([])
    expect(wrapper.text()).toContain('Only editors of this team can change')
    expect(wrapper.text()).not.toContain('Something is wrong.')
  })

  it.each([
    ['https://git.example/acme/events-kits.git', 'events-kits'],
    [null, 'its git repository'],
  ])('says where to change a team managed in git (%s)', async (url, name) => {
    await open(
      teamPage({
        may_edit: false,
        editable_here: false,
        git: { source_url: url, rules_file: 'catalog.toml' },
      })
    )
    expect(buttons()).toEqual([])
    expect(wrapper.text()).toMatch(
      new RegExp(`edit catalog.toml in ${name}\\.\\s`)
    )
    expect(wrapper.find('a[target]').exists()).toBe(url !== null)
    expect(wrapper.text()).toContain('Something is wrong.')
  })

  it('says for whom a kit is mandatory and why agents miss one', async () => {
    await open(teamPage())
    expect(text('mandatory-tone')).toContain('mandatory for everyone ·')
    expect(text('mandatory-privacy')).toContain(
      'mandatory here and for everyone'
    )
    expect(text('mandatory-legal/contracts')).toContain(
      'no longer offered by Legal, so agents do not get it'
    )
    expect(text('mandatory-old')).toContain(
      'no longer available, so agents do not get it'
    )
  })

  it('counts the kits that are not mandatory as well', async () => {
    await open(teamPage())
    expect(wrapper.find('#agents-get').text()).toMatch(/286$/)
    expect(wrapper.text()).toContain('and 283 other kits')
  })

  it('takes a kit off the list at once and puts it back on request', async () => {
    await open(withMandatory(brand, tone))
    vi.mocked(api.delete).mockResolvedValue(withMandatory(tone))
    await click('Remove brand')
    expect(api.delete).toHaveBeenCalledWith('/api/teams/design/mandatory/brand')
    expect(text('mandatory-brand')).toContain('no longer mandatory')
    expect(document.activeElement).toBe(row('mandatory-brand'))

    vi.mocked(api.put).mockResolvedValue(withMandatory(tone, brand))
    await click('Undo: make brand mandatory again')
    expect(api.put).toHaveBeenCalledWith('/api/teams/design/mandatory/brand')
    expect(buttons()).toContain('Remove brand')
    expect(document.activeElement).toBe(row('mandatory-brand'))
  })

  it('says that a kit stays mandatory for everyone', async () => {
    await open(withMandatory(both))
    vi.mocked(api.delete).mockResolvedValue(
      withMandatory(mandatory('privacy', [company]))
    )
    await click('Remove privacy')
    expect(text('mandatory-privacy')).toContain('still mandatory for everyone')
  })

  it('asks before it removes an entry that cannot be put back', async () => {
    await open(teamPage())
    vi.mocked(api.delete).mockResolvedValue(withMandatory(brand))
    await click('Remove legal/contracts')
    expect(api.delete).not.toHaveBeenCalled()
    await click('Remove')
    expect(api.delete).toHaveBeenCalledWith(
      '/api/teams/design/mandatory/legal/contracts'
    )
    expect(row('mandatory-legal/contracts')).toBeNull()
    expect(document.activeElement?.id).toBe('agents-get')
  })

  it('keeps the row and says why when a change fails', async () => {
    await open(withMandatory(brand))
    vi.mocked(api.delete).mockRejectedValue(new Error('Not written.'))
    await click('Remove brand')
    expect(text('mandatory-brand')).toContain('Not written.')
    expect(buttons()).toContain('Remove brand')
  })

  it('adds the chosen kit and shows its row', async () => {
    await open(withMandatory(tone))
    vi.mocked(api.get).mockResolvedValue([
      { address: 'brand', description: 'Colours.', source: brand.source },
    ])
    vi.mocked(api.put).mockResolvedValue(withMandatory(tone, brand))
    await click('Add mandatory kit')
    await vi.waitFor(() =>
      expect(document.querySelector('.result')).not.toBeNull()
    )
    document.querySelector<HTMLElement>('.result')!.click()
    await flushPromises()
    expect(api.put).toHaveBeenCalledWith('/api/teams/design/mandatory/brand')
    expect(document.querySelector('[role=dialog]')).toBeNull()
    expect(document.activeElement).toBe(row('mandatory-brand'))
  })

  it('names the teams that lose a kit before the offer is withdrawn', async () => {
    await open(teamPage())
    vi.mocked(api.delete).mockResolvedValue(teamPage({ offers: [] }))
    await click('Withdraw ux')
    expect(api.delete).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain(
      'The agents of Events and Legal will no longer get it.'
    )
    await click('Stop offering')
    expect(api.delete).toHaveBeenCalledWith('/api/teams/design/offers/ux')
    expect(document.activeElement?.id).toBe('team-offers')
  })

  it('offers a kit of the team that is not on offer yet', async () => {
    await open(teamPage())
    vi.mocked(api.get).mockResolvedValue(
      ['ux', 'brand', 'odd'].map((name) => ({
        name,
        description: '',
        broken: name === 'odd',
      }))
    )
    vi.mocked(api.put).mockResolvedValue(teamPage())
    await click('Offer a kit')
    const field = document.querySelector<HTMLElement>('[role=dialog] input')!
    field.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    const choices = [
      ...document.querySelectorAll<HTMLElement>('.v-list-item'),
    ].filter((item) => item.textContent)
    expect(choices.map((item) => item.textContent)).toEqual(['brand'])
    choices[0].click()
    await flushPromises()
    await click('Offer')
    expect(api.put).toHaveBeenCalledWith('/api/teams/design/offers/brand')
  })

  it('tells of a newer version and of a kit no longer offered', async () => {
    await open(teamPage())
    const newer = row('subscription-programming/a11y')!
    expect(newer.querySelector('.about a')!.textContent).toBe('v2 is available')
    expect(newer.querySelector('.about a')!.getAttribute('href')).toBe(
      '/kit/programming%2Fa11y/v2'
    )
    expect(text('subscription-legal/contracts')).toContain(
      'no longer offered by Legal, so agents do not get it'
    )
  })

  it('says that a kit it unsubscribes from is mandatory', async () => {
    const a11y = {
      ...mandatory('a11y', [design]),
      source: {
        kind: 'subscribed',
        team: 'programming',
        title: 'Programming',
      } as const,
    }
    await open({ ...withMandatory(a11y) })
    vi.mocked(api.delete).mockResolvedValue(teamPage({ subscriptions: [] }))
    await click('Unsubscribe from programming/a11y')
    expect(document.body.textContent).toContain(
      'it is no longer mandatory for them.'
    )
    expect(api.delete).not.toHaveBeenCalled()
    await click('Unsubscribe')
    expect(api.delete).toHaveBeenCalledWith(
      '/api/teams/design/subscriptions/programming/a11y'
    )
    expect(document.activeElement?.id).toBe('team-subscriptions')
  })

  it('shows the company-wide catalog without offers or subscriptions', async () => {
    await open({ ...withMandatory(tone), id: null, title: 'Company-wide' })
    expect(wrapper.text()).toContain('What agents get')
    expect(wrapper.text()).not.toContain('Kits from other teams')
    expect(wrapper.text()).not.toContain('offers')
    expect(buttons()).toEqual(['Add mandatory kit'])
  })
})
