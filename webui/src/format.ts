// Formatting shared by the views.

import type { KitDetail, KitFacts, KitSource, MandatoryList } from '@/types/kit'
import type { Offer } from '@/types/offer'

/** Return an ISO date or timestamp as a short local date. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

/** Return an ISO timestamp as a short local date and time. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

/** Return names as one phrase, cut to *max*: "Legal, Events and 3 more". */
export function inShort(names: string[], max = 3): string {
  const shown = names.slice(0, max)
  const hidden = names.length - shown.length
  const last = hidden ? `${hidden} more` : shown.pop()
  return shown.length ? `${shown.join(', ')} and ${last}` : (last ?? '')
}

/** Return where a kit comes from, to put after its name. */
export function sourceText({ kind, title }: KitSource): string {
  return {
    'company-wide': 'company-wide',
    team: title ?? '',
    subscribed: `from ${title}`,
    offered: `offered by ${title}`,
    private: 'only you',
  }[kind]
}

/** Return the name of the repository a git address points to. */
export function repositoryName(url: string | null | undefined): string {
  const path = url?.replace(/[?#].*$|\/+$/g, '') ?? ''
  return (
    path
      .replace(/\.git$/, '')
      .split('/')
      .pop() ?? ''
  )
}

/** Return what holds for a kit in one line, but for where to change it. */
export function provenanceText(kit: KitDetail, isPrivate: boolean): string {
  const { kind, title, team } = kit.source
  const owner = title ?? team ?? ''
  if (isPrivate || kind === 'private') return 'Only you can see this kit.'
  if (kind === 'offered') {
    return `Offered by ${owner}. Your agents get it only when your team subscribes.`
  }
  const about = {
    'company-wide': 'From the company-wide catalog.',
    team: `From ${owner}. ${offerText(kit.offer)}`,
    subscribed: `From ${owner}. ${subscriptionText(kit.offer)}`,
  }[kind]
  return `${about} ${mandatoryText(kit)}`
}

function offerText(offer: Offer | null): string {
  if (!offer) return 'Not offered to other teams.'
  return `Offered to other teams: ${subscribersText(offer.subscribers)}.`
}

function subscriptionText(offer: Offer | null): string {
  const teams = offer?.subscribed_by.map((t) => `${t.title} (${t.version})`)
  return teams?.length ? `Subscribed by ${inShort(teams)}.` : 'Subscribed.'
}

/** Return how many teams subscribe to a kit: "2 teams subscribe". */
export function subscribersText(count: number): string {
  if (!count) return 'no team subscribes yet'
  return count === 1 ? '1 team subscribes' : `${count} teams subscribe`
}

/** Return who a kit is mandatory for: "Mandatory for Design." */
export function mandatoryFor(lists: MandatoryList[]): string {
  if (lists.some((list) => list.scope === 'company-wide')) {
    return 'Mandatory for everyone.'
  }
  const teams = lists.map((list) => list.title ?? list.team ?? '')
  return teams.length ? `Mandatory for ${inShort(teams)}.` : 'Mandatory.'
}

function mandatoryText(kit: KitFacts): string {
  return kit.mandatory ? mandatoryFor(kit.mandatory_by) : 'Not mandatory.'
}

/** Return where a kit comes from as a sentence: "From Events." */
export function sourceSentence({ kind, title }: KitSource): string {
  return {
    'company-wide': 'Company-wide.',
    team: `From ${title}.`,
    subscribed: `From ${title}, by subscription.`,
    offered: `Offered by ${title}.`,
    private: 'Only you.',
  }[kind]
}

/** Return a field id as words: "software-development" is "software development". */
export function inWords(id: string): string {
  return id.replace(/-/g, ' ')
}

/** Return the kind of work a kit is made for, given its field ids. */
export function fieldsText(ids: string[]): string {
  return ids.length
    ? `Made for ${inShort(ids.map(inWords))}. Agents get it unless their context is about other work.`
    : 'Fits every kind of work.'
}
