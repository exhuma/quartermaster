// Words and names of spaces, shared by their pages.

import type { Permission } from '@/types/space'

/** Return what permissions mean, for one person: "gets the kits". */
export function permissionText(permissions: Permission[]): string {
  const texts = { read: 'gets the kits', manage: 'manages the space' }
  return (['read', 'manage'] as const)
    .filter((permission) => permissions.includes(permission))
    .map((permission) => texts[permission])
    .join(' and ')
}

/** Return whom a linked role means. The server gives `*` to every user. */
export function roleText(role: string): string {
  return role === '*' ? 'everybody who can sign in' : `the role ${role}`
}

/** Propose a short name: "Équipe Web (EU)" is "equipe-web-eu". */
export function shortNameOf(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/\p{Mark}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .slice(0, 63)
    .replace(/^-+|-+$/g, '')
}
